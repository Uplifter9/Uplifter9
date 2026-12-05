"""v17: the user's own MCP server ("custom MCP") on the engine: add, connect with a key, list tools, remove."""
import os, sys, tempfile, unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / 'tests'))
from studio import mcp_hub, connections  # noqa: E402
from test_v16_mcp_credits import free_port, start_fake_service  # noqa: E402


class CustomMcp(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.p = [mock.patch.object(mcp_hub, 'CUSTOM', self.tmp / 'mcp_custom.json'), mock.patch.object(mcp_hub, 'TOKENS', self.tmp / 'tok'),
                  mock.patch.object(connections, 'SECRETS', self.tmp / 'secrets.json')]
        for x in self.p: x.start()

    def tearDown(self):
        for sid in [k for k in mcp_hub.PRESETS if k.startswith('custom_')]: mcp_hub.PRESETS.pop(sid, None); connections.SERVICES.pop(sid, None)
        for x in self.p: x.stop()

    def test_validation(self):
        with self.assertRaises(ValueError): mcp_hub.add_custom('', 'https://x.example.com/mcp')
        with self.assertRaises(ValueError): mcp_hub.add_custom('a', 'http://example.com/mcp')                      # plain http, not local
        with self.assertRaises(ValueError): mcp_hub.add_custom('a', 'http://127.0.0.1:9/mcp')                      # local only from this computer
        with self.assertRaises(PermissionError): mcp_hub.add_custom('a', transport='stdio', command='npx')        # stdio only from this computer
        with self.assertRaises(ValueError): mcp_hub.add_custom('a', transport='stdio', command='rm -rf /', local_ok=True)

    def test_add_connect_with_key_generate_remove(self):
        port = free_port(); seen = []; srv = start_fake_service(port, seen)
        try:
            sid = mcp_hub.add_custom('המחולל שלי', f'http://127.0.0.1:{port}/mcp', 'http', 'key', 'video', key='sk-test-12345678', local_ok=True)
            self.assertTrue(sid.startswith('custom_')); self.assertIn(sid, connections.SERVICES)
            self.assertNotIn('sk-test', (self.tmp / 'mcp_custom.json').read_text())             # the key is not in the server list
            self.assertEqual(oct((self.tmp / 'secrets.json').stat().st_mode & 0o777), '0o600')
            row = next(x for x in mcp_hub.listing() if x['id'] == sid); self.assertTrue(row['custom']); self.assertEqual(row['auth'], 'key')
            r = mcp_hub.connect(sid, 'http://127.0.0.1:8765/api/mcp/callback', wait=30)
            self.assertEqual(r['state'], 'connected', r); self.assertEqual(r['tool'], 'generate_video')
            self.assertIn({'auth': 'Bearer sk-test-12345678'}, seen)
            spec = connections.get_service(sid)['mcp'] if hasattr(connections, 'get_service') else mcp_hub.spec_for(sid)
            out = self.tmp / 'clip.mp4'
            with mock.patch('studio.mcp_hub.download', create=True), mock.patch('studio.media.download', side_effect=lambda u, d, *a, **k: Path(d).write_bytes(b'x') or Path(d), create=True):
                try: mcp_hub.generate(sid, spec, {'prompt': 'sea', 'seconds': 5, 'ratio': '9:16'}, out, 'video', timeout=60)
                except Exception: pass
            self.assertTrue(any(x.get('prompt') == 'sea' for x in seen))
            # loaded again after a restart
            mcp_hub.PRESETS.pop(sid); mcp_hub._load_custom(); self.assertIn(sid, mcp_hub.PRESETS)
            mcp_hub.remove_custom(sid); self.assertNotIn(sid, mcp_hub.PRESETS); self.assertNotIn(sid, connections.SERVICES)
        finally:
            srv.should_exit = True


class OpenRouterSignIn(unittest.TestCase):
    def test_pkce_flow_stores_key(self):
        from studio import openrouter_auth
        from urllib.parse import urlsplit, parse_qs
        import base64, hashlib
        tmp = Path(tempfile.mkdtemp())
        with mock.patch.object(connections, 'SECRETS', tmp / 's.json'):
            url = openrouter_auth.begin('http://localhost:8765'); q = parse_qs(urlsplit(url).query)
            self.assertTrue(url.startswith('https://openrouter.ai/auth?')); self.assertEqual(q['code_challenge_method'], ['S256'])
            nonce = q['callback_url'][0].rsplit('/', 1)[1]
            with self.assertRaises(ValueError): openrouter_auth.callback('wrong', 'c')
            seen = {}
            def post(u, json=None, timeout=0):
                seen.update(json); seen['url'] = u; return mock.Mock(status_code=200, json=lambda: {'key': 'sk-or-v1-test'})
            with mock.patch('studio.openrouter_auth.requests.post', post): openrouter_auth.callback(nonce, 'the-code')
            self.assertEqual(seen['url'], 'https://openrouter.ai/api/v1/auth/keys'); self.assertEqual(seen['code'], 'the-code')
            ch = base64.urlsafe_b64encode(hashlib.sha256(seen['code_verifier'].encode()).digest()).rstrip(b'=').decode(); self.assertEqual(ch, q['code_challenge'][0])
            self.assertEqual(os.environ.get('OPENROUTER_API_KEY'), 'sk-or-v1-test'); self.assertEqual(openrouter_auth.STATE['state'], 'done')
            with self.assertRaises(ValueError): openrouter_auth.callback(nonce, 'again')   # one use only
            os.environ.pop('OPENROUTER_API_KEY', None)


if __name__ == '__main__':
    unittest.main()
