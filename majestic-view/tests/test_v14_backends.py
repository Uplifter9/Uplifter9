"""v14: switchable browser backends (local / Steel / Browserbase / Hyperbrowser / Anchor / Browserless / custom CDP).

The hosted providers are emulated by a local mock of their REST APIs (shapes from the official SDK typings),
and the "hosted browser" is a real Chromium reached over the Chrome DevTools Protocol, so the whole path —
create session -> connect_over_cdp -> live frame -> switch -> release — really runs."""
import json, os, re, shutil, subprocess, sys, tempfile, threading, time, unittest, urllib.request, urllib.error
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT))
from studio import browser_backends as BB, connections, browser_agent
HTML = (ROOT / 'android/app/src/main/assets/agent.html').read_text(encoding='utf-8')
JAVA = (ROOT / 'android/app/src/main/java/com/majesticview/studio/MainActivity.java').read_text(encoding='utf-8')
CALLS = []


def chromium():
    return browser_agent.chromium_path() or shutil.which('chromium') or shutil.which('google-chrome')


class Mock(BaseHTTPRequestHandler):
    ws = ''
    def log_message(self, *a): pass
    def _send(self, obj, code=200):
        b = json.dumps(obj).encode(); self.send_response(code); self.send_header('Content-Type', 'application/json'); self.send_header('Content-Length', str(len(b))); self.end_headers(); self.wfile.write(b)
    def _rec(self):
        n = int(self.headers.get('Content-Length') or 0); body = json.loads(self.rfile.read(n) or b'{}') if n else {}
        CALLS.append((self.command, self.path, {k.lower(): v for k, v in self.headers.items()}, body)); return body
    def do_POST(self):
        body = self._rec(); p = self.path
        if p.endswith('/steel/v1/sessions'): return self._send({'id': 'st1', 'websocketUrl': Mock.ws, 'debugUrl': 'https://app.steel.dev/viewer/st1', 'profileId': 'prof-steel'})
        if p.endswith('/release'): return self._send({'success': True})
        if p.endswith('/bb/v1/contexts'): return self._send({'id': 'ctx-bb'})
        if p.endswith('/bb/v1/sessions'): return self._send({'id': 'bb1', 'connectUrl': Mock.ws})
        if p.endswith('/bb/v1/sessions/bb1'): return self._send({'id': 'bb1', 'status': 'COMPLETED'})
        if p.endswith('/hb/profile'): return self._send({'id': 'prof-hb', 'name': 'majestic-view'})
        if p.endswith('/hb/session'): return self._send({'id': 'hb1', 'wsEndpoint': Mock.ws, 'liveUrl': 'https://app.hyperbrowser.ai/live/hb1'})
        if p.endswith('/anchor/v1/sessions'): return self._send({'data': {'id': 'an1', 'cdp_url': Mock.ws, 'live_view_url': 'https://live.anchorbrowser.io/an1'}})
        if p.endswith('/bad/v1/sessions'): return self._send({'message': 'nope'}, 401)
        self._send({'error': 'nf'}, 404)
    def do_GET(self):
        self._rec()
        if self.path.endswith('/bb/v1/sessions/bb1/debug'): return self._send({'debuggerFullscreenUrl': 'https://www.browserbase.com/devtools-fullscreen/bb1', 'pages': []})
        self._send({'error': 'nf'}, 404)
    def do_PUT(self): self._rec(); self._send({'success': True})
    def do_DELETE(self): self._rec(); self._send({'data': {'status': 'ok'}})


@unittest.skipUnless(chromium() and __import__('importlib').util.find_spec('playwright'), 'needs Chromium + Playwright')
class HostedBackends(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp()
        cls._paths = (connections.SECRETS, connections.CONN, dict(BB.API))
        connections.SECRETS = Path(cls.tmp) / 'secrets.json'; connections.CONN = Path(cls.tmp) / 'conn.json'
        cls.chrome = subprocess.Popen([chromium(), '--headless=new', '--no-sandbox', '--remote-debugging-port=9339', f'--user-data-dir={cls.tmp}/prof', '--no-first-run', 'about:blank'],
                                      stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(100):
            try:
                op = urllib.request.build_opener(urllib.request.ProxyHandler({}))
                Mock.ws = json.loads(op.open('http://127.0.0.1:9339/json/version', timeout=2).read())['webSocketDebuggerUrl']; break
            except Exception: time.sleep(0.1)
        cls.srv = ThreadingHTTPServer(('127.0.0.1', 0), Mock); threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        base = f'http://127.0.0.1:{cls.srv.server_port}'
        BB.API.update(steel=base + '/steel', browserbase=base + '/bb', hyperbrowser=base + '/hb', anchor=base + '/anchor')
        cls.saved_env = {e: os.environ.pop(e, None) for e in BB.SECRET_ENVS}
        os.environ['NO_PROXY'] = os.environ.get('NO_PROXY', '') + ',127.0.0.1'; os.environ['no_proxy'] = os.environ['NO_PROXY']
        cls.agent = browser_agent.BrowserAgent()

    @classmethod
    def tearDownClass(cls):
        try: cls.agent.close()
        except Exception: pass
        cls.chrome.kill(); cls.srv.shutdown()
        connections.SECRETS, connections.CONN, api = cls._paths; BB.API.clear(); BB.API.update(api)
        for e, v in cls.saved_env.items():
            os.environ.pop(e, None)
            if v is not None: os.environ[e] = v
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def frame_ok(self):
        self.agent.call(self.agent._live_open, 'data:text/html,<h1 style="font-size:90px">MV</h1>', 500, 700, timeout=60)
        f = self.agent.live_frame(60); self.assertTrue(f and f[:2] == b'\xff\xd8', 'jpeg frame from the remote browser')

    def test_1_listing_has_all_and_no_secrets(self):
        BB.set_keys('steel', {'STEEL_API_KEY': 'sk-steel-SECRET123'})
        out = json.dumps(BB.listing())
        for b in BB.ORDER: self.assertIn(f'"{b}"', out)
        self.assertNotIn('SECRET123', out)
        self.assertTrue(next(x for x in BB.listing()['backends'] if x['id'] == 'steel')['configured'])
        self.assertEqual(os.stat(connections.SECRETS).st_mode & 0o777, 0o600)
        with self.assertRaises(ValueError): BB.select('hyperbrowser')   # no key yet
        with self.assertRaises(ValueError): BB.set_keys('cdp', {'MV_CDP_URL': 'http://x'})

    def test_2_each_hosted_backend_end_to_end(self):
        BB.set_keys('steel', {'STEEL_API_KEY': 'sk-steel-SECRET123'})
        BB.set_keys('browserbase', {'BROWSERBASE_API_KEY': 'bb_live_SECRET', 'BROWSERBASE_PROJECT_ID': 'proj-1'})
        BB.set_keys('hyperbrowser', {'HYPERBROWSER_API_KEY': 'hb_SECRET'})
        BB.set_keys('anchor', {'ANCHOR_API_KEY': 'sk-anchor-SECRET'})
        BB.set_keys('cdp', {'MV_CDP_URL': Mock.ws})
        for bid, hdr, val, live in [('steel', 'steel-api-key', 'sk-steel-SECRET123', 'app.steel.dev'), ('browserbase', 'x-bb-api-key', 'bb_live_SECRET', 'browserbase.com'),
                                    ('hyperbrowser', 'x-api-key', 'hb_SECRET', 'hyperbrowser.ai'), ('anchor', 'anchor-api-key', 'sk-anchor-SECRET', 'anchorbrowser.io'), ('cdp', None, None, None)]:
            with self.subTest(bid):
                CALLS.clear(); st = self.agent.switch_backend(bid)
                self.assertEqual(st['backend'], bid); self.assertTrue(st['running']); self.assertEqual(BB.active(), bid)
                if hdr:
                    create = CALLS[-1] if bid != 'browserbase' else next(c for c in CALLS if c[1].endswith('/v1/sessions'))
                    self.assertEqual(create[2].get(hdr), val)
                    self.assertNotIn(val, create[1])   # the key is a header, never in our URL
                    if live: self.assertIn(live, self.agent.native_live_url())
                self.frame_ok()
        bodies = {c[1].rsplit('/', 1)[-1]: c[3] for c in CALLS}
        # switching away released the previous hosted sessions; profiles/contexts are persistent
        CALLS.clear(); self.agent.switch_backend('local' if False else 'none')
        cfg = connections.get()['browser_backend']['profiles']
        self.assertEqual(cfg.get('steel'), 'prof-steel'); self.assertEqual(cfg.get('browserbase'), 'ctx-bb'); self.assertEqual(cfg.get('hyperbrowser'), 'prof-hb')

    def test_3_release_and_request_shapes(self):
        BB.set_keys('steel', {'STEEL_API_KEY': 'sk-steel-SECRET123'}); BB.set_keys('browserbase', {'BROWSERBASE_API_KEY': 'bb_live_SECRET', 'BROWSERBASE_PROJECT_ID': 'proj-1'})
        CALLS.clear(); self.agent.switch_backend('steel'); self.agent.switch_backend('browserbase'); self.agent.switch_backend('none')
        paths = [(c[0], c[1].split('/', 2)[-1] if False else c[1]) for c in CALLS]
        self.assertTrue(any(m == 'POST' and p.endswith('/steel/v1/sessions/st1/release') for m, p in paths), paths)
        rel = next(c for c in CALLS if c[1].endswith('/bb/v1/sessions/bb1'))
        self.assertEqual(rel[3]['status'], 'REQUEST_RELEASE')
        steel = next(c for c in CALLS if c[1].endswith('/steel/v1/sessions'))[3]
        self.assertTrue(steel['persistProfile']); self.assertEqual(steel['profileId'], 'prof-steel'); self.assertEqual(steel['timeout'], BB.TIMEOUT_MIN * 60000)
        bb = next(c for c in CALLS if c[1].endswith('/bb/v1/sessions'))[3]
        self.assertEqual(bb['browserSettings']['context'], {'id': 'ctx-bb', 'persist': True}); self.assertEqual(bb['projectId'], 'proj-1')

    def test_4_bad_key_is_reported_without_leaking(self):
        BB.API['anchor_saved'] = BB.API['anchor']; BB.API['anchor'] = BB.API['anchor'].rsplit('/', 1)[0] + '/bad'
        try:
            BB.set_keys('anchor', {'ANCHOR_API_KEY': 'sk-anchor-SECRET'})
            with self.assertRaises(RuntimeError) as cm: self.agent.switch_backend('anchor')
            self.assertIn('401', str(cm.exception)); self.assertNotIn('SECRET', str(cm.exception))
            self.assertIn('401', self.agent.backend_state()['error'])
        finally: BB.API['anchor'] = BB.API.pop('anchor_saved')

    def test_5_redact(self):
        os.environ['BROWSERLESS_TOKEN'] = 'bl-token-abcdef'
        self.assertNotIn('abcdef', BB.redact('wss://x.io?token=bl-token-abcdef&timeout=1'))
        self.assertNotIn('abcdef', BB.redact('failed bl-token-abcdef'))
        s = BB.start('browserless'); self.assertIn('token=bl-token-abcdef', s['ws']); self.assertIn('timeout=', s['ws'])
        os.environ.pop('BROWSERLESS_TOKEN')

    def test_6_server_endpoints(self):
        sys.path.insert(0, str(ROOT / 'app')); import server
        httpd = ThreadingHTTPServer(('127.0.0.1', 0), server.Handler); port = httpd.server_address[1]
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        op = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        def req(path, body, host='127.0.0.1', extra=None):
            r = urllib.request.Request(f'http://127.0.0.1:{port}{path}', data=json.dumps(body).encode(), headers={'Host': host, 'Content-Type': 'application/json', **(extra or {})})
            try:
                with op.open(r, timeout=90) as resp: return resp.status, json.loads(resp.read())
            except urllib.error.HTTPError as e: return e.code, json.loads(e.read() or b'{}')
        try:
            code, r = req('/api/live/backends', {}); self.assertEqual(code, 200); self.assertEqual(len(r['backends']), 7)
            code, r = req('/api/live/backend', {'id': 'steel', 'keys': {'STEEL_API_KEY': 'sk-steel-SECRET123'}, 'select': True})
            self.assertEqual(code, 200, r); self.assertEqual(r['state']['backend'], 'steel'); self.assertTrue(r['state']['running'])
            self.assertNotIn('SECRET123', json.dumps(r))
            code, r = req('/api/live/native', {}); self.assertEqual(code, 200); self.assertIn('app.steel.dev', r['url'])
            self.assertEqual(req('/api/live/backends', {}, extra={'X-Forwarded-For': '1.2.3.4'})[0], 403)   # remote without pairing
            code, r = req('/api/live/backend', {'id': 'steel', 'remove': True}); self.assertEqual(code, 200)
            self.assertEqual(r['active'], 'local'); self.assertFalse(r['state']['running']); self.assertIsNone(os.environ.get('STEEL_API_KEY'))
            self.assertTrue(any(c[1].endswith('/release') for c in CALLS))
        finally: httpd.shutdown(); httpd.server_close()


class Wiring(unittest.TestCase):
    def test_server_routes_and_phone_allowlist(self):
        src = (ROOT / 'app/server.py').read_text(encoding='utf-8')
        for r in ('/api/live/backends', '/api/live/backend', '/api/live/native'): self.assertIn(r, src)
        allow = re.search(r'path\.matches\("([^"]+)"\)', JAVA[JAVA.index('engineCall'):]).group(1)
        for r in ('backends', 'backend', 'native'): self.assertRegex('/api/live/' + r, allow)

    def test_phone_ui_switcher(self):
        self.assertIn('id="lvEngines"', HTML); self.assertIn('BACKENDS_UI', HTML)
        for b in ('local', 'steel', 'browserbase', 'hyperbrowser', 'anchor', 'browserless', 'cdp', 'phone'): self.assertIn(f"'{b}'", HTML)

    def test_no_ssh_hosts(self):
        d = (ROOT / 'cloud/huggingface/Dockerfile').read_text(encoding='utf-8')
        self.assertIn(json.dumps(d, ensure_ascii=False), HTML)   # the phone copies exactly this file
        self.assertIn('MV_PORT=7860', d); self.assertIn('SPACE_HOST', d); self.assertIn('USER user', d)
        self.assertIn('app_port: 7860', (ROOT / 'cloud/huggingface/README.md').read_text(encoding='utf-8'))
        dc = json.loads((ROOT.parent / '.devcontainer/majestic-view/devcontainer.json').read_text(encoding='utf-8'))
        self.assertIn(8790, dc['forwardPorts']); self.assertTrue((ROOT / 'cloud/codespaces/start.sh').exists())
        self.assertNotIn('MV_REMOTE_TOKEN=', d)   # the token is a Space secret, never in the file

    def test_phone_agent(self):
        for k in ('const PHONE_AGENT', 'PHONE_AGENT.run(', "'inAppEval'", "'hostedEval'"): self.assertIn(k, HTML)
        self.assertIn('public void inAppEval(String cb, String code)', JAVA); self.assertIn('public void hostedEval(String cb, String code)', JAVA)
        hd = (ROOT / 'android/app/src/main/java/com/majesticview/studio/HostedDirect.java').read_text(encoding='utf-8')
        self.assertIn('"Runtime.evaluate"', hd)
        body = HTML[HTML.index('function submit()'):HTML.index('const sleep = ms')]
        self.assertIn('FORBID', body); self.assertIn('upgrade', body)   # never clicks pay / upgrade

    def test_no_key_literals_in_apk_code(self):
        for k in ('sk-', 'bb_live_', 'hb_'): self.assertNotRegex(JAVA, re.escape(k) + r'[A-Za-z0-9]{8,}')


if __name__ == '__main__': unittest.main()
