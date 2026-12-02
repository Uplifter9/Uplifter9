"""v11: Sign in with ChatGPT (fake OpenAI auth server with real RSA/JWKS), CLI agent adapters (fake binaries),
manual storyboard bridge, Ollama env."""
import json, os, stat, sys, tempfile, threading, time, unittest, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlsplit, parse_qs

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from studio import siwc, cli_agents, prompt_agent as pa, llm, connections

KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
JWK = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(KEY.public_key())); JWK.update(kid='test-kid', use='sig', alg='RS256')

class JWKS(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self):
        b = json.dumps({'keys': [JWK]}).encode(); self.send_response(200); self.send_header('Content-Type', 'application/json'); self.end_headers(); self.wfile.write(b)

class Resp:
    def __init__(self, status=200, data=None, lines=None): self.status_code = status; self._d = data; self._l = lines or []; self.text = json.dumps(data or {})
    def json(self): return self._d
    def raise_for_status(self):
        if self.status_code >= 400: raise RuntimeError(self.status_code)
    def iter_lines(self, decode_unicode=True): return iter(self._l)

class SignInWithChatGPT(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.dir = Path(self.tmp.name)
        self.p = patch.object(siwc, 'DIR', self.dir); self.p.start()
        self.jw = ThreadingHTTPServer(('127.0.0.1', 0), JWKS); threading.Thread(target=self.jw.serve_forever, daemon=True).start()
        self.jwks_uri = f'http://127.0.0.1:{self.jw.server_address[1]}/jwks'
        self.calls = []; self.nonce = None; self.bad = {}

    def tearDown(self): self.p.stop(); self.jw.shutdown(); self.tmp.cleanup()

    def id_token(self, client_id, nonce, sub='user-123'):
        now = int(time.time()); aud = self.bad.get('aud', client_id)
        return jwt.encode({'iss': 'https://auth.openai.com', 'aud': aud, 'sub': sub, 'email': 'me@example.com', 'nonce': self.bad.get('nonce', nonce), 'iat': now, 'exp': now + 3600},
                          self.bad.get('key', KEY), algorithm='RS256', headers={'kid': 'test-kid'})

    def fake_get(self, url, **kw):
        self.calls.append(('GET', url, kw.get('headers')))
        if url == siwc.DISCOVERY_URL: return Resp(200, {'jwks_uri': self.jwks_uri, 'revocation_endpoint': 'https://auth.openai.com/oauth/revoke'})
        if url == siwc.MODELS_URL: return Resp(200, {'models': [{'slug': 'gpt-6.2-sol', 'display_name': 'GPT-6.2', 'visibility': 'list'}, {'slug': 'hidden', 'visibility': 'hide'}]})
        raise AssertionError(url)

    def fake_post(self, url, data=None, json=None, headers=None, **kw):
        self.calls.append(('POST', url, data or json, headers))
        if url == siwc.TOKEN_URL and data['grant_type'] == 'authorization_code':
            return Resp(200, {'access_token': 'AT1', 'refresh_token': 'RT1', 'id_token': self.id_token(data['client_id'], self.nonce), 'token_type': 'Bearer', 'expires_in': 3600,
                              'scope': self.bad.get('scope', siwc.SCOPES)})
        if url == siwc.TOKEN_URL and data['grant_type'] == 'refresh_token': return Resp(200, {'access_token': 'AT2', 'refresh_token': 'RT2', 'expires_in': 3600})
        if url == siwc.RESPONSES_URL:
            ev = [{'type': 'response.created'}, {'type': 'response.output_text.delta', 'delta': '{"ok": '}, {'type': 'response.output_text.delta', 'delta': 'true}'}, {'type': 'response.completed'}]
            if self.bad.get('limit'): ev = [{'type': 'response.failed', 'response': {'error': {'code': 'subscription_sharing_usage_limit_exceeded'}}}]
            return Resp(200, lines=['data: ' + __import__('json').dumps(e) for e in ev])
        if url.endswith('/oauth/revoke'): return Resp(200, {})
        raise AssertionError(url)

    def sign_in(self, account_index=None):
        with patch('studio.siwc.requests.get', self.fake_get), patch('studio.siwc.requests.post', self.fake_post):
            acct = siwc.accounts()[account_index]['client_id'] if account_index is not None else None
            r = siwc.start(acct, open_browser=False); q = {k: v[0] for k, v in parse_qs(urlsplit(r['authorize_url']).query).items()}
            self.nonce = q['nonce']
            cb = f"{q['redirect_uri']}?code=CODE&state={q['state']}&scope={q['scope'].replace(' ', '+')}" + ('' if acct else '&client_id=oaiapp_TEST123')
            html = urllib.request.urlopen(cb, timeout=10).read().decode()   # the browser redirect hitting our loopback listener
            return q, html

    def test_full_flow(self):
        q, html = self.sign_in()
        # authorize request per spec
        self.assertEqual(q['client_id'], 'dynamic_agent_client'); self.assertEqual(q['agent_name_hint'], 'Majestic View')
        self.assertTrue(q['ext_agent_host_id'].startswith('urn:uuid:')); self.assertEqual(q['resource'], 'https://api.openai.com/v1')
        self.assertEqual(q['scope'], 'openid profile email offline_access resource.invoke chatgpt.tokens.use.direct'); self.assertEqual(q['code_challenge_method'], 'S256')
        self.assertRegex(q['redirect_uri'], r'^http://127\.0\.0\.1:\d+/auth/callback$')
        self.assertIn('התחברתם', html)
        tok_call = next(c for c in self.calls if c[0] == 'POST' and c[1] == siwc.TOKEN_URL)
        self.assertEqual(tok_call[2]['client_id'], 'oaiapp_TEST123'); self.assertEqual(tok_call[2]['redirect_uri'], q['redirect_uri']); self.assertIn('code_verifier', tok_call[2])
        st = siwc.public_status(); self.assertTrue(st['signed_in']); self.assertTrue(st['plan_enabled']); self.assertNotIn('AT1', json.dumps(st))
        f = next((self.dir / 'accounts').glob('*.json')); self.assertEqual(oct(f.stat().st_mode & 0o777), '0o600')
        with patch('studio.siwc.requests.get', self.fake_get), patch('studio.siwc.requests.post', self.fake_post):
            self.assertEqual(siwc.models(), [{'slug': 'gpt-6.2-sol', 'display_name': 'GPT-6.2'}])
            siwc.set_model('gpt-6.2-sol'); self.assertEqual(siwc.respond('Return JSON', 'test'), '{"ok": true}')
            body = next(c for c in self.calls if c[1] == siwc.RESPONSES_URL)[2]
            self.assertEqual((body['store'], body['stream']), (False, True)); self.assertIsInstance(body['input'], list); self.assertIn('instructions', body)
            for forbidden in ('temperature', 'max_output_tokens', 'previous_response_id', 'metadata', 'user'): self.assertNotIn(forbidden, body)
            # through the generic model layer
            with patch.object(connections, 'CONN', self.dir / 'c.json'):
                connections.update(llm={'provider': 'chatgpt', 'model': 'gpt-6.2-sol'})
                self.assertEqual(llm.active(), ('chatgpt', 'gpt-6.2-sol')); self.assertEqual(llm.complete_json('s', 'u'), {'ok': True})
            # refresh near expiry rotates both tokens
            rec = siwc.active(); rec['saved_at'] -= 3590; siwc._write(siwc._acct_path(rec['client_id']), rec)
            siwc.respond('x', 'y'); rec = siwc.active(); self.assertEqual((rec['access_token'], rec['refresh_token']), ('AT2', 'RT2'))
            # usage limit -> clear Hebrew error, no retry
            self.bad['limit'] = True; n = len([c for c in self.calls if c[1] == siwc.RESPONSES_URL])
            with self.assertRaisesRegex(siwc.SIWCError, 'subscription_sharing_usage_limit_exceeded'): siwc.respond('x', 'y')
            self.assertEqual(len([c for c in self.calls if c[1] == siwc.RESPONSES_URL]), n + 1)
            # sign out revokes refresh token, keeps mapping
            self.assertTrue(siwc.sign_out()['revoked']); self.assertFalse(siwc.public_status()['signed_in']); self.assertEqual(len(siwc.accounts()), 1)
            rv = next(c for c in self.calls if str(c[1]).endswith('/oauth/revoke'))[2]; self.assertEqual(rv['token_type_hint'], 'refresh_token')

    def test_reauth_uses_issued_client_and_hints(self):
        self.sign_in(); q, _ = self.sign_in(account_index=0)
        self.assertEqual(q['client_id'], 'oaiapp_TEST123'); self.assertIn('id_token_hint', q); self.assertEqual(q['login_hint'], 'me@example.com'); self.assertNotIn('agent_name_hint', q)

    def test_rejects_bad_tokens_and_state(self):
        for bad in ({'nonce': 'evil'}, {'aud': 'someone-else'}, {'key': rsa.generate_private_key(public_exponent=65537, key_size=2048)}):
            self.bad = bad; _, html = self.sign_in(); self.assertIn('לא הושלמה', html); self.assertFalse(siwc.public_status()['signed_in'])
        self.bad = {}
        with self.assertRaises(siwc.SIWCError): siwc.complete({'state': 'unknown', 'code': 'x'})

    def test_plan_scope_missing(self):
        self.bad = {'scope': 'openid profile email offline_access'}; _, html = self.sign_in()
        self.assertIn('לא אושר', html); self.assertTrue(siwc.public_status()['signed_in']); self.assertFalse(siwc.public_status()['plan_enabled'])
        with self.assertRaises(siwc.SIWCError): siwc._token()

class CLIAgents(unittest.TestCase):
    def test_fake_binaries_and_env_stripping(self):
        with tempfile.TemporaryDirectory() as d:
            for name, script in {'codex': "import sys,os,json; a=sys.argv; o=a[a.index('-o')+1]; open(o,'w').write(json.dumps({'ok': True, 'key': os.getenv('OPENAI_API_KEY'), 'ro': a[a.index('--sandbox')+1]}))",
                                 'qwen': "import json,sys,os; print(json.dumps([{'type':'x'},{'result': json.dumps({'ok': True, 'key': os.getenv('DASHSCOPE_API_KEY')})}]))",
                                 'claude': "import json,os; print(json.dumps({'result': json.dumps({'ok': True, 'key': os.getenv('ANTHROPIC_API_KEY')})}))"}.items():
                p = Path(d) / name; p.write_text(f'#!{sys.executable}\n{script}\n'); p.chmod(0o755)
            env = {'PATH': d + os.pathsep + os.environ['PATH'], 'MV_ENABLE_CODEX': '1', 'MV_ENABLE_QWEN': '1', 'MV_ENABLE_CLAUDE_CODE': '1',
                   'OPENAI_API_KEY': 'sk-should-not-leak', 'DASHSCOPE_API_KEY': 'x', 'ANTHROPIC_API_KEY': 'y'}
            with patch.dict(os.environ, env):
                for name in ('codex', 'qwen', 'claude_code'):
                    out = json.loads(cli_agents.run(name, 'hi')); self.assertTrue(out['ok']); self.assertIsNone(out['key'])
                self.assertEqual(json.loads(cli_agents.run('codex', 'hi'))['ro'], 'read-only')
        with patch.dict(os.environ, {'MV_ENABLE_GROK': ''}):
            self.assertFalse(cli_agents.available('grok'))
            with self.assertRaises(RuntimeError): cli_agents.run('grok', 'x')

class ManualBridge(unittest.TestCase):
    def test_prompt_and_import(self):
        s, _ = pa.parse('סרטון הסבר על מחזור המים, 30 שניות')
        prompt = pa.manual_prompt(s); self.assertIn('JSON Schema', prompt); self.assertIn('scene_count', prompt)
        pasted = 'הנה הסטוריבורד:\n```json\n{"title":"מחזור המים","mood":"calm","scenes":[{"style":"title","title":"מחזור המים","narration":"מחזור המים."},{"style":"weird","title":"אידוי","narration":"המים מתאדים."},{"style":"infographic","title":"מים","values":[97,3],"labels":["מלוחים","מתוקים"],"unit":"%"}]}\n```'
        board = pa.parse_manual_board(pasted); self.assertEqual(board['scenes'][1]['style'], 'aurora')
        proj, plan = pa.build(s, board_override=board)
        self.assertEqual(plan['script_source'], 'manual'); self.assertEqual(proj['audio']['mood'], 'calm'); self.assertEqual(plan['voice'], 'edge'); self.assertEqual(proj['scenes'][2]['values'], [97, 3])
        with self.assertRaises(Exception): pa.parse_manual_board('אין כאן JSON')

if __name__ == '__main__':
    unittest.main()
