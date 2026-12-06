"""v12: private phone pairing, engine health, web-video safety, optional watermark, server auth."""
import json, os, sys, tempfile, threading, time, unittest, urllib.request, urllib.error
from http.server import ThreadingHTTPServer
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT))
from studio import private_pairing, web_video, engine_health, longform, prompt_agent
from studio.core import probe

TOKEN = 'a' * 40


class Pairing(unittest.TestCase):
    def test_cookie_roundtrip_and_expiry(self):
        c = private_pairing.cookie(TOKEN); v = c.split(';')[0]
        self.assertIn('HttpOnly', c); self.assertIn('Secure', c); self.assertIn('SameSite=Strict', c)
        self.assertTrue(private_pairing.verify(v, TOKEN))
        self.assertFalse(private_pairing.verify(v, 'b' * 40))
        self.assertFalse(private_pairing.verify(v, TOKEN, now=time.time() + private_pairing.TTL + 10))
        self.assertFalse(private_pairing.verify(v, 'short'))
        self.assertFalse(private_pairing.verify(v[:-2] + '00', TOKEN))


class WebVideo(unittest.TestCase):
    def test_identify_normalizes_and_rejects(self):
        self.assertEqual(web_video.identify('https://youtu.be/dQw4w9WgXcQ?t=3')['url'], 'https://www.youtube.com/watch?v=dQw4w9WgXcQ')
        self.assertEqual(web_video.identify('https://vimeo.com/123456')['provider'], 'vimeo')
        for bad in ('http://youtube.com/watch?v=dQw4w9WgXcQ', 'https://10.0.0.7/v.mp4', 'https://user:pw@youtube.com/watch?v=dQw4w9WgXcQ',
                    'https://www.youtube.com/playlist?list=x', 'https://www.instagram.com/accounts/login/', 'https://127.0.0.1/x'):
            with self.assertRaises(ValueError): web_video.identify(bad)

    def test_download_requires_rights(self):
        with self.assertRaises(PermissionError): web_video.download('https://youtu.be/dQw4w9WgXcQ', '/tmp/x.mp4', authorized=False)


class Health(unittest.TestCase):
    def test_shape(self):
        h = engine_health.health()
        self.assertTrue(h['engine']); self.assertIn('ffmpeg', h['checks']); self.assertTrue(h['render_ready'])
        self.assertNotIn('MV_REMOTE_TOKEN', json.dumps(h))


class Watermark(unittest.TestCase):
    def test_prompt_detection(self):
        self.assertTrue(prompt_agent.parse('סרטון קצר על ירושלים עם סימן מים')[0]['watermark'])
        self.assertFalse(prompt_agent.parse('סרטון קצר על ירושלים בלי סימן מים')[0]['watermark'])
        self.assertFalse(prompt_agent.parse('סרטון קצר על ירושלים')[0]['watermark'])

    def test_render_with_watermark(self):
        with tempfile.TemporaryDirectory() as tmp:
            proj = {'title': 'wm', 'ratio': '16:9', 'resolution': 360, 'fps': 24, 'voice': {'provider': 'none'}, 'captions': False, 'watermark': True,
                    'scenes': [{'id': 'a', 'style': 'aurora', 'title': 'בדיקה', 'duration_seconds': 1.5}]}
            rep = longform.render_project(proj, tmp, workers=1)
            self.assertTrue(rep['qa']['duration_ok']); self.assertTrue(rep['qa']['audio'])
            self.assertFalse((Path(tmp) / 'final_wm.mp4').exists())


class ServerAuth(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ['MV_TRUSTED_PROXY_HOST'] = 'studio.tail1234.ts.net'; os.environ['MV_REMOTE_TOKEN'] = TOKEN
        sys.path.insert(0, str(ROOT / 'app')); import server
        cls.httpd = ThreadingHTTPServer(('127.0.0.1', 0), server.Handler); cls.port = cls.httpd.server_address[1]
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown(); cls.httpd.server_close()
        os.environ.pop('MV_TRUSTED_PROXY_HOST'); os.environ.pop('MV_REMOTE_TOKEN')

    def req(self, path, host, method='GET', data=None, headers=None):
        r = urllib.request.Request(f'http://127.0.0.1:{self.port}{path}', data=data, method=method, headers={'Host': host, **(headers or {})})
        class NoRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, *a, **k): return None
        try:
            with urllib.request.build_opener(NoRedirect).open(r, timeout=10) as resp: return resp.status, dict(resp.headers), resp.read()
        except urllib.error.HTTPError as e: return e.code, dict(e.headers), e.read()

    def test_local_ok(self):
        self.assertEqual(self.req('/api/engine/health', f'127.0.0.1:{self.port}')[0], 200)

    def test_remote_needs_pairing(self):
        host = 'studio.tail1234.ts.net'
        self.assertEqual(self.req('/api/formats', host)[0], 403)
        code, _, body = self.req('/', host); self.assertEqual(code, 200); self.assertIn('אסימון צימוד', body.decode())
        self.assertEqual(self.req('/api/formats', 'other.example')[0], 403)
        self.assertEqual(self.req('/api/formats', host, headers={'Authorization': 'Bearer ' + TOKEN})[0], 200)
        self.assertEqual(self.req('/pair', host, 'POST', b'token=wrong', {'Content-Type': 'application/x-www-form-urlencoded'})[0], 403)
        code, hdr, _ = self.req('/pair', host, 'POST', ('token=' + TOKEN).encode(), {'Content-Type': 'application/x-www-form-urlencoded', 'Origin': 'https://' + host})
        self.assertEqual(code, 303); cookie = hdr['Set-Cookie'].split(';')[0]
        self.assertEqual(self.req('/api/formats', host, headers={'Cookie': cookie})[0], 200)
        self.assertEqual(self.req('/api/formats', host, headers={'Cookie': cookie, 'Origin': 'https://evil.example'})[0], 403)

    def test_proxy_headers_never_count_as_local(self):
        h = f'127.0.0.1:{self.port}'
        self.assertEqual(self.req('/api/formats', h)[0], 200)
        for hdr in ({'X-Forwarded-For': '8.8.8.8'}, {'Tailscale-User-Login': 'x@y'}, {'Forwarded': 'for=1.2.3.4'}):
            self.assertEqual(self.req('/api/formats', h, headers=hdr)[0], 403, hdr)

    def test_live_endpoints_auth(self):
        import server
        host = 'studio.tail1234.ts.net'
        self.assertEqual(self.req('/api/live/frame', host)[0], 403)
        self.assertEqual(self.req('/api/live/stream?t=' + 'f' * 48, host)[0], 403)
        self.assertEqual(self.req('/api/live/ticket', host, 'POST', b'{}')[0], 403)
        code, _, body = self.req('/api/live/ticket', host, 'POST', b'{}', {'Authorization': 'Bearer ' + TOKEN})
        self.assertEqual(code, 200); t = json.loads(body)['ticket']; self.assertTrue(server.live_ticket_ok(t))
        # a ticket allows input + frames only, never other APIs
        self.assertEqual(self.req('/api/formats?t=' + t, host)[0], 403)
        self.assertEqual(self.req('/api/live/open?t=' + t, host, 'POST', b'{"url":"https://example.com"}')[0], 403)
        code, _, body = self.req('/api/live/input?t=' + t, host, 'POST', b'{"type":"key","key":"Enter"}')
        self.assertEqual(code, 400); self.assertIn('לא פתוח', json.loads(body)['error'])
        self.assertEqual(self.req('/api/live/frame?t=' + t, host)[0], 404)   # authorized, but no live page yet

    def test_live_open_rejects_private_urls(self):
        h = f'127.0.0.1:{self.port}'
        for u in ('http://example.com', 'https://127.0.0.1/', 'https://192.168.1.5/', 'file:///etc/passwd', 'https://user:p@example.com/', 'https://studio.tail1234.ts.net/'):
            code, _, body = self.req('/api/live/open', h, 'POST', json.dumps({'url': u}).encode())
            self.assertEqual(code, 400, u)

    def test_web_video_inspect_validation(self):
        h = f'127.0.0.1:{self.port}'
        code, _, body = self.req('/api/web-video/inspect', h, 'POST', json.dumps({'url': 'https://192.168.1.4/a.mp4'}).encode(), {'Content-Type': 'application/json'})
        self.assertEqual(code, 400)
        code, _, body = self.req('/api/web-video/download', h, 'POST', json.dumps({'url': 'https://youtu.be/dQw4w9WgXcQ'}).encode(), {'Content-Type': 'application/json'})
        self.assertEqual(code, 400); self.assertIn('זכויות', json.loads(body)['error'])


class MobileApp(unittest.TestCase):
    def test_provider_buttons_allowed_by_native_bridge(self):
        import re
        from urllib.parse import urlsplit
        html = (ROOT / 'android/app/src/main/assets/agent.html').read_text(encoding='utf-8')
        java = (ROOT / 'android/app/src/main/java/com/majesticview/studio/MainActivity.java').read_text(encoding='utf-8')
        block = html[html.index('const PROVIDERS'):html.index('const LIVE')]
        hosts = {urlsplit(u).hostname for u in re.findall(r"[\"'](https://[^\"']+)[\"']", block)}
        self.assertGreaterEqual(len(hosts), 20)
        sites = set(re.findall(r'"([a-z0-9.-]+\.[a-z]+)"', java[java.index('SITES'):java.index(');', java.index('SITES'))]))
        self.assertEqual(hosts - sites, set())

    def test_pairing_ui_and_bridge(self):
        html = (ROOT / 'android/app/src/main/assets/agent.html').read_text(encoding='utf-8')
        java = (ROOT / 'android/app/src/main/java/com/majesticview/studio/MainActivity.java').read_text(encoding='utf-8')
        for k in ('serverTok', 'testSrv', "call('testServer'"): self.assertIn(k, html)
        self.assertIn('public void testServer(String cb, String url, String token)', java)
        self.assertIn('web.postUrl(', java); self.assertNotIn('?token=', java)
        self.assertNotIn('last-of-type', html)

    def test_live_browser_ui_and_native_rules(self):
        import re
        html = (ROOT / 'android/app/src/main/assets/agent.html').read_text(encoding='utf-8')
        java = (ROOT / 'android/app/src/main/java/com/majesticview/studio/MainActivity.java').read_text(encoding='utf-8')
        for k in ('id="v-browser"', 'id="lvScreen"', 'id="lvTop"', 'id="lvBot"', "call('engineCall'", '/api/live/stream?t='): self.assertIn(k, html)
        rx = re.search(r'path\.matches\("([^"]+)"\)', java).group(1).replace('\\\\', '\\')
        for ok in ('/api/live/open', '/api/live/input', '/api/live/ticket', '/api/engine/health'): self.assertTrue(re.fullmatch(rx, ok), ok)
        for bad in ('/api/connections', '/api/live/../connections', '/api/jobs/x', '/api/agent/chatx'): self.assertFalse(re.fullmatch(rx, bad), bad)
        self.assertIn('void openInBrowser(Uri u)', java); self.assertNotIn('startActivity(new Intent(Intent.ACTION_VIEW, u))', java)


if __name__ == '__main__':
    unittest.main()
