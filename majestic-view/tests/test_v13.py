"""v13: provider registry + real connection states, live browser (agent view / takeover / upload), Oracle installer, central window."""
import json, os, re, subprocess, sys, threading, unittest, urllib.request, urllib.error
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT))
from studio import provider_registry as reg
HTML = (ROOT / 'android/app/src/main/assets/agent.html').read_text(encoding='utf-8')
JAVA = (ROOT / 'android/app/src/main/java/com/majesticview/studio/MainActivity.java').read_text(encoding='utf-8')
TOKEN = 'z' * 44


class Registry(unittest.TestCase):
    def test_registry_valid(self):
        ids = [p['id'] for p in reg.DATA['providers']]
        self.assertEqual(len(ids), len(set(ids))); self.assertGreaterEqual(len(ids), 30)
        cats = {g[0] for g in reg.DATA['groups']}
        for p in reg.DATA['providers']:
            self.assertTrue(p['url'].startswith('https://'), p['id']); self.assertIn(p['cat'], cats)
            self.assertIsInstance(p['google'], bool)
            if p['login_cookie']: self.assertEqual(len(p['login_cookie']), 2)
        for need in ('chatgpt', 'claude', 'gemini', 'grok', 'deepseek', 'qwen', 'midjourney', 'kling', 'runway', 'veo', 'sora', 'suno',
                     'elevenlabs', 'cartesia', 'ideogram', 'flux', 'comfyui', 'kits', 'vercel', 'oracle', 'supabase', 'github', 'lovable'):
            self.assertIn(need, ids)
        self.assertNotIn('login_cookie', json.dumps(reg.public()))

    def test_phone_copy_in_sync_and_allowed(self):
        self.assertEqual(subprocess.run([sys.executable, str(ROOT / 'scripts/sync_providers.py'), '--check']).returncode, 0, 'run scripts/sync_providers.py')
        hosts = {urlsplit(p['url']).hostname for p in reg.DATA['providers']}
        sites = set(re.findall(r'"([a-z0-9.-]+\.[a-z]+)"', JAVA[JAVA.index('SITES'):JAVA.index(');', JAVA.index('SITES'))]))
        self.assertEqual(hosts - sites, set())

    def test_states_from_cookies(self):
        cookies = [{'name': 'sessionKey', 'domain': '.claude.ai', 'value': 'v', 'expires': -1},
                   {'name': 'SID', 'domain': '.google.com', 'value': 'v', 'expires': 100},
                   {'name': 'user_session', 'domain': 'evilgithub.com', 'value': 'v', 'expires': -1}]
        st = reg.states(cookies, now=200)
        self.assertEqual(st['claude'], 'connected'); self.assertEqual(st['google'], 'expired'); self.assertEqual(st['gemini'], 'expired')
        self.assertEqual(st['github'], 'not_connected')   # a look-alike domain is not GitHub
        self.assertEqual(st['chatgpt'], 'not_connected'); self.assertEqual(st['suno'], 'unknown')


class BrowserCode(unittest.TestCase):
    def test_network_guard_not_shadowed(self):
        src = (ROOT / 'studio/browser_agent.py').read_text(encoding='utf-8')
        names = [n for n in re.findall(r'\n    def (\w+)\(', re.sub(r'@\w+\.setter\n    def \w+\(', '', src)) if n != '__init__']   # one per class; a property setter shares its getter's name
        self.assertEqual(len(names), len(set(names)), 'duplicate method names silently replace each other')
        self.assertIn('self._route_guard(page)', src)

    def test_agent_waits_serve_live_view(self):
        src = (ROOT / 'studio/browser_agent.py').read_text(encoding='utf-8')
        body = src[src.index('    def _generate('):src.index('    def _close(')]
        self.assertNotIn('page.wait_for_timeout(', body.replace('page.wait_for_timeout(min(250', ''))
        self.assertIn('task.page = page', src); self.assertIn("raise NeedUser('לקחתם שליטה", src)   # v16: each sub-agent has its own tab


class ServerLive(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ['MV_TRUSTED_PROXY_HOST'] = 'mv.example.sslip.io'; os.environ['MV_REMOTE_TOKEN'] = TOKEN
        sys.path.insert(0, str(ROOT / 'app')); import server; cls.server = server
        cls.httpd = ThreadingHTTPServer(('127.0.0.1', 0), server.Handler); cls.port = cls.httpd.server_address[1]
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown(); cls.httpd.server_close(); os.environ.pop('MV_TRUSTED_PROXY_HOST'); os.environ.pop('MV_REMOTE_TOKEN')

    def req(self, path, host, body=None, headers=None):
        r = urllib.request.Request(f'http://127.0.0.1:{self.port}{path}', data=None if body is None else json.dumps(body).encode(),
                                   headers={'Host': host, 'Content-Type': 'application/json', **(headers or {})})
        try:
            with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(r, timeout=10) as resp: return resp.status, resp.read()
        except urllib.error.HTTPError as e: return e.code, e.read()

    def test_new_endpoints_need_pairing(self):
        host = 'mv.example.sslip.io'; fwd = {'X-Forwarded-For': '1.2.3.4'}
        for p in ('/api/live/task', '/api/live/tasks', '/api/live/control', '/api/live/accounts', '/api/live/upload'):
            self.assertEqual(self.req(p, host, {}, fwd)[0], 403, p)
            self.assertEqual(self.req(p, '127.0.0.1', {}, fwd)[0], 403, p + ' (spoofed Host behind a proxy)')
        self.assertEqual(self.req('/api/live/result?id=x&t=' + 'a' * 48, host, None, fwd)[0], 403)
        self.assertEqual(self.req('/api/providers', host, None, fwd)[0], 403)
        code, body = self.req('/api/providers', host, None, {**fwd, 'Authorization': 'Bearer ' + TOKEN})
        self.assertEqual(code, 200); self.assertGreaterEqual(len(json.loads(body)['providers']), 30)

    def test_task_validation(self):
        with self.assertRaises(ValueError): self.server.live_task('chatgpt', 'x')      # no autonomous browser recipe
        with self.assertRaises(ValueError): self.server.live_task('suno', '   ')
        self.assertEqual(self.server.LIVE_SITES['suno'], reg.PROVIDERS['suno']['url'])

    def test_upload_size_cap(self):
        from studio.browser_agent import BrowserAgent
        with self.assertRaises(ValueError): BrowserAgent().live_upload('a', b'0' * 50_000_001)


class Oracle(unittest.TestCase):
    SH = (ROOT / 'cloud/oracle/install.sh').read_text(encoding='utf-8')

    def test_installer(self):
        self.assertEqual(subprocess.run(['bash', '-n', str(ROOT / 'cloud/oracle/install.sh')]).returncode, 0)
        for k in ('sslip.io', 'flush_interval -1', 'chmod 600 $ENVF', 'MV_TRUSTED_PROXY_HOST=$HOST', 'User=mv', 'playwright install --with-deps chromium', 'codeload.github.com'):
            self.assertIn(k, self.SH)
        self.assertIn('[ -z "${MV_TOKEN:-}" ] && log " token:', self.SH)   # a token made by the app is never printed to the console
        self.assertIn('MV_HOST=127.0.0.1', self.SH)                          # the engine only listens behind Caddy

    def test_app_wizard(self):
        for k in ('newEngineToken', 'adoptServer', 'oracleScript', 'sslipUrl', 'cloud/oracle/install.sh'): self.assertIn(k, HTML)
        self.assertIn('new java.security.SecureRandom()', JAVA); self.assertIn('store.put("pending_token", t)', JAVA)
        self.assertIn('"signup.cloud.oracle.com"', JAVA)
        js = HTML[HTML.index('function sslipUrl'):HTML.index("$('orSignup')")]
        out = subprocess.run(['node', '-e', js + "\nconsole.log(JSON.stringify(['129.153.10.20','10.0.0.5','192.168.1.2','999.1.1.1','100.64.1.1','8.8.8.8'].map(sslipUrl)))"], capture_output=True, text=True).stdout
        self.assertEqual(json.loads(out), ['https://129-153-10-20.sslip.io', None, None, None, None, 'https://8-8-8-8.sslip.io'])


class PhoneUI(unittest.TestCase):
    def test_central_window_and_feed(self):
        for k in ('id="work"', 'id="acts"', 'const WORK =', 'const ACT =', 'WORK.live(', 'WORK.result(', "'/api/live/task'", "'/api/live/accounts'", "'/api/live/control'", "'/api/live/upload'", 'id="lvFull"'):
            self.assertIn(k, HTML)
        self.assertIn('live/(open|input|state|ticket|control|accounts|upload|task|tasks', JAVA)

    def test_hebrew_intent_regex(self):
        js = HTML[HTML.index('const HEB_NAMES'):HTML.index('async function send(e)')]
        self.assertNotIn(')\\b/', js)   # \b does not work after Hebrew letters
        prov = HTML[HTML.index('const PROVIDERS = '):HTML.index('\n', HTML.index('const PROVIDERS = '))]
        out = subprocess.run(['node', '-e', prov + '\n' + js + "\nconsole.log(JSON.stringify(['תפתח את Google','תיצור שיר ב-Suno על הים','סרטון על מחזור המים','open claude'].map(t => { const r = intent(t); return r && [r.kind, r.p[0], r.prompt || ''] })))"], capture_output=True, text=True)
        self.assertEqual(json.loads(out.stdout), [['open', 'google', ''], ['create', 'suno', 'שיר על הים'], None, ['open', 'claude', '']], out.stderr)


if __name__ == '__main__': unittest.main()
