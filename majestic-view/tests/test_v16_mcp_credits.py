"""v16: MCP hub (official presets, real MCP server over streamable HTTP, key header, job polling),
credits ledger + traffic lights, budget, autonomous picker, pause / resume / stop."""
import json, os, socket, sys, tempfile, threading, time, unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT))
from studio import mcp_hub, credits, autopilot, jobctl, orchestra, media


def free_port():
    s = socket.socket(); s.bind(('127.0.0.1', 0)); p = s.getsockname()[1]; s.close(); return p


def start_fake_service(port, seen):
    """A real MCP server: generate_video returns a task id, get_task_status returns the URL on the 2nd poll."""
    from mcp.server import MCPServer
    import uvicorn
    srv = MCPServer('fake-video'); polls = {'n': 0}

    @srv.tool()
    def list_models() -> str:
        return 'kling, veo'

    @srv.tool()
    def generate_video(prompt: str, duration: int = 5, aspect_ratio: str = '16:9') -> str:
        """Generate a video from a text prompt."""
        seen.append({'prompt': prompt, 'duration': duration, 'aspect_ratio': aspect_ratio})
        return json.dumps({'task_id': 'task_abc123', 'status': 'queued'})

    @srv.tool()
    def get_task_status(task_id: str) -> str:
        polls['n'] += 1
        if polls['n'] < 2: return json.dumps({'task_id': task_id, 'status': 'running'})
        return json.dumps({'status': 'succeeded', 'video_url': 'https://cdn.example-media.com/out/abc123.mp4'})

    app = srv.streamable_http_app()
    from starlette.middleware.base import BaseHTTPMiddleware
    class KeyCheck(BaseHTTPMiddleware):
        async def dispatch(self, request, call_next):
            seen.append({'auth': request.headers.get('authorization')})
            return await call_next(request)
    app.add_middleware(KeyCheck)
    server = uvicorn.Server(uvicorn.Config(app, host='127.0.0.1', port=port, log_level='error'))
    threading.Thread(target=server.run, daemon=True).start()
    for _ in range(100):
        try: socket.create_connection(('127.0.0.1', port), timeout=.2).close(); break
        except OSError: time.sleep(.1)
    return server


class Presets(unittest.TestCase):
    def test_official_only_and_honest(self):
        P = mcp_hub.PRESETS
        for sid in ('runway', 'elevenlabs', 'cartesia', 'heygen', 'replicate', 'fal', 'ideogram', 'leonardo', 'suno'):
            self.assertTrue(P[sid]['url'].startswith('https://'), sid); self.assertTrue(P[sid]['source'])
        for sid in ('sora', 'meta', 'midjourney'):
            self.assertIsNone(P[sid]['url']); self.assertTrue(P[sid]['reason'])
        for sid in ('kling', 'luma'):   # v18: no official MCP, so our own server over their official API
            self.assertTrue(P[sid]['own']); self.assertIn('mcp_servers.majestic_gen', P[sid]['stdio']['args'])
        self.assertEqual(P['minimax']['stdio']['command'], 'uvx')
        rows = {r['id']: r for r in mcp_hub.listing({})}
        self.assertFalse(rows['runway']['connected']); self.assertTrue(rows['kling']['own']); self.assertTrue(rows['sora']['reason'])
        with self.assertRaises(ValueError): mcp_hub.spec_for('sora')
        self.assertEqual(mcp_hub.spec_for('runway')['auth'], 'oauth')
        self.assertEqual(mcp_hub.spec_for('fal', 'key')['url'], 'https://mcp.fal.ai/mcp')

    def test_tool_choice_and_args(self):
        tools = [{'name': 'list_models', 'description': ''}, {'name': 'get_task_status', 'description': ''}, {'name': 'generate_video', 'description': 'text to video'}, {'name': 'text_to_image', 'description': ''}]
        self.assertEqual(mcp_hub.choose_tool(tools, 'video'), 'generate_video'); self.assertEqual(mcp_hub.choose_tool(tools, 'image'), 'text_to_image')
        a = mcp_hub.fill_args({'properties': {'prompt': {'type': 'string'}, 'duration': {'type': 'string', 'enum': ['5', '10']}, 'aspect_ratio': {'enum': ['16:9', '9:16']}}, 'required': ['prompt']}, {'prompt': 'sea', 'seconds': 9, 'ratio': '9:16'})
        self.assertEqual(a, {'prompt': 'sea', 'duration': '10', 'aspect_ratio': '9:16'})
        with self.assertRaises(ValueError): mcp_hub.fill_args({'properties': {'image_url': {}}, 'required': ['image_url']}, {'prompt': 'x'})


class RealServer(unittest.TestCase):
    def test_generate_via_key_and_polling(self):
        port = free_port(); seen = []; srv = start_fake_service(port, seen)
        os.environ['FAKE_MCP_KEY'] = 'k' * 20
        orig_pub, orig_dl = media.public_url, media.download
        got = {}
        media.public_url = lambda url, hosts: url
        def fake_download(url, target, hosts, *a, **k):
            got['url'] = url; got['hosts'] = hosts; Path(target).write_bytes(b'\0' * 100); return target
        media.download = fake_download
        try:
            spec = {'enabled': True, 'hub': True, 'transport': 'http', 'url': f'http://127.0.0.1:{port}/mcp', 'auth': 'key', 'headers_env': {'Authorization': 'FAKE_MCP_KEY'}, 'key_prefix': 'Bearer '}
            import asyncio
            tools = asyncio.run(mcp_hub._tools(spec, 'fal', None, False))
            self.assertEqual(mcp_hub.choose_tool(tools, 'video'), 'generate_video')
            out = Path(tempfile.mkdtemp()) / 's1.mp4'
            p = mcp_hub.generate('fal', spec, {'prompt': 'waves at sunset', 'seconds': 5, 'ratio': '9:16'}, out, 'video', timeout=60)
            self.assertTrue(p.exists()); self.assertEqual(got['url'], 'https://cdn.example-media.com/out/abc123.mp4'); self.assertEqual(got['hosts'], ['cdn.example-media.com'])
            call = next(x for x in seen if 'prompt' in x); self.assertEqual(call, {'prompt': 'waves at sunset', 'duration': 5, 'aspect_ratio': '9:16'})
            self.assertTrue(any(x.get('auth') == 'Bearer ' + 'k' * 20 for x in seen))
            self.assertEqual(mcp_hub.ready('fal', spec), (True, 'MCP מחובר'))
            self.assertFalse(mcp_hub.ready('runway', {'enabled': True, 'hub': True, 'auth': 'oauth'})[0])
        finally:
            media.public_url, media.download = orig_pub, orig_dl; srv.should_exit = True; os.environ.pop('FAKE_MCP_KEY')

    def test_callback_rejects_unknown_state(self):
        with self.assertRaises(PermissionError): mcp_hub.callback('code', 'not-issued')


class Credits(unittest.TestCase):
    def test_lights_spend_budget(self):
        credits.set_balance('kling', 100, full=200, cost_per_clip=20)
        r = credits.row('kling'); self.assertEqual((r['light'], r['clips_left'], r['source']), ('green', 5, 'manual'))
        credits.spend('kling', 60, 's1'); r = credits.row('kling'); self.assertEqual((r['balance'], r['light'], r['source']), (40, 'yellow', 'estimated'))
        credits.spend('kling', 30); self.assertEqual(credits.row('kling')['light'], 'red'); self.assertFalse(credits.affordable('kling'))
        self.assertEqual(credits.row('meta')['light'], 'green')            # free service
        self.assertEqual(credits.row('pika')['light'], 'unknown')          # nothing known -> no fake number
        b = credits.Budget(50); self.assertTrue(b.take(30)); self.assertFalse(b.take(30)); b.give_back(30); self.assertTrue(b.take(30))

    def test_autopilot_balances_fit_credits_and_budget(self):
        credits.set_balance('veo', 1000, cost_per_clip=20); credits.set_balance('runway', 0, cost_per_clip=25); credits.set_balance('kling', 1000, cost_per_clip=20)
        choose = lambda cfg, p, route: 'api' if p in ('veo', 'runway', 'kling') else (_ for _ in ()).throw(ValueError('no'))
        shots = [{'id': f's{i}', 'prompt': 'אנשים רוקדים בים' if i % 2 else 'גלקסיה מופשטת', 'seconds': 5} for i in range(6)]
        m, routes, notes = autopilot.pick(shots, ['veo', 'kling', 'runway', 'sora'], {}, 'auto', choose)
        self.assertNotIn('runway', m.values(), 'empty credits -> skipped'); self.assertEqual(set(m.values()), {'veo', 'kling'}, 'work is spread')
        m2, _, notes2 = autopilot.pick(shots, ['veo', 'kling'], {}, 'auto', choose, credits.Budget(45))
        self.assertEqual(len(m2), 2); self.assertTrue(any('התקציב' in n for n in notes2))
        m3, _, n3 = autopilot.pick(shots, ['sora'], {}, 'auto', choose); self.assertEqual(m3, {}); self.assertIn('בקוד', n3[0])


class PauseResume(unittest.TestCase):
    def test_pause_blocks_and_stop_falls_back(self):
        ctl = jobctl.Control(); ctl.pause(); started = []
        project = {'title': 't', 'ratio': '9:16', 'audio': {}, 'voice': {'provider': 'none'},
                   'scenes': [{'id': f's{i}', 'duration_seconds': 3, 'generate': {'provider': 'veo', 'prompt': 'x', 'route': 'api'}} for i in range(3)]}
        s = {'authorized': True}; out = tempfile.mkdtemp()
        def gen(sc, g, route):
            started.append(sc['id']); p = Path(out) / f"{sc['id']}.mp4"; p.write_bytes(b'x'); return p
        board = orchestra.Board(orchestra.steps_for(project, s)); box = {}
        t = threading.Thread(target=lambda: box.setdefault('rep', orchestra.run(project, out, {}, s, gen, board, log=lambda m: None, browser=object(), ctl=ctl))); t.start()
        time.sleep(1.2); self.assertEqual(started, [], 'paused: nothing is sent to the service')
        ctl.resume(); time.sleep(.5); ctl.stop(); t.join(10)
        self.assertTrue(started); self.assertTrue(all(r['state'] in ('generated', 'fallback_code') for r in box['rep']))


if __name__ == '__main__': unittest.main()


class OAuthEndToEnd(unittest.TestCase):
    """A real MCP server protected by OAuth (SDK auth server, dynamic client registration, PKCE).
    The test plays the user's browser: it opens the sign-in URL, follows the redirect and hands the
    code back through mcp_hub.callback, exactly like /api/mcp/callback does."""
    def test_signin_then_tools_and_token_reuse(self):
        import secrets as sec, time as _t, urllib.request, urllib.parse
        from mcp.server import MCPServer
        from mcp.server.auth.settings import AuthSettings, ClientRegistrationOptions
        from mcp.server.auth.provider import AuthorizationCode, AccessToken, RefreshToken, construct_redirect_uri
        from mcp.shared.auth import OAuthToken
        import uvicorn
        port = free_port(); base = f'http://127.0.0.1:{port}'

        class Provider:
            def __init__(self): self.clients, self.codes, self.tokens = {}, {}, {}
            async def get_client(self, cid): return self.clients.get(cid)
            async def register_client(self, info): self.clients[info.client_id] = info
            async def authorize(self, client, params):
                code = sec.token_hex(16)
                self.codes[code] = AuthorizationCode(code=code, scopes=params.scopes or [], expires_at=_t.time() + 300, client_id=client.client_id, code_challenge=params.code_challenge,
                                                     redirect_uri=params.redirect_uri, redirect_uri_provided_explicitly=params.redirect_uri_provided_explicitly, resource=params.resource)
                return construct_redirect_uri(str(params.redirect_uri), code=code, state=params.state)
            async def load_authorization_code(self, client, code): return self.codes.get(code)
            async def exchange_authorization_code(self, client, ac):
                self.codes.pop(ac.code, None); tok = sec.token_hex(16)
                self.tokens[tok] = AccessToken(token=tok, client_id=client.client_id, scopes=ac.scopes, expires_at=int(_t.time()) + 3600, resource=ac.resource)
                return OAuthToken(access_token=tok, token_type='Bearer', expires_in=3600, scope=' '.join(ac.scopes) or None)
            async def load_access_token(self, token): return self.tokens.get(token)
            async def load_refresh_token(self, client, rt): return None
            async def exchange_refresh_token(self, client, rt, scopes): raise NotImplementedError
            async def revoke_token(self, token): self.tokens.pop(getattr(token, 'token', None), None)

        prov = Provider()
        srv = MCPServer('oauth-video', auth_server_provider=prov, auth=AuthSettings(issuer_url=base, resource_server_url=f'{base}/mcp', client_registration_options=ClientRegistrationOptions(enabled=True)))

        @srv.tool()
        def generate_video(prompt: str) -> str:
            return 'https://cdn.example-media.com/v.mp4'

        server = uvicorn.Server(uvicorn.Config(srv.streamable_http_app(), host='127.0.0.1', port=port, log_level='error'))
        threading.Thread(target=server.run, daemon=True).start()
        for _ in range(100):
            try: socket.create_connection(('127.0.0.1', port), timeout=.2).close(); break
            except OSError: _t.sleep(.1)
        orig = dict(mcp_hub.PRESETS); orig_pub = media.public_url
        media.public_url = lambda url, hosts: url
        mcp_hub.PRESETS['runway'] = {**orig['runway'], 'url': f'{base}/mcp'}
        from studio import connections
        orig_conn = connections.CONN; connections.CONN = Path(tempfile.mkdtemp()) / 'c.json'
        try:
            r = mcp_hub.connect('runway', 'http://127.0.0.1:9/api/mcp/callback', wait=20)
            self.assertEqual(r['state'], 'waiting_signin', r); self.assertIn('/authorize', r['auth_url']); self.assertIn('code_challenge', r['auth_url'])
            # the user's browser: open the provider page, which redirects to our callback with code + state
            class NoRedirect(urllib.request.HTTPRedirectHandler):
                def redirect_request(self, *a, **k): return None
            op = urllib.request.build_opener(NoRedirect, urllib.request.ProxyHandler({}))
            try: op.open(r['auth_url'], timeout=10); loc = None
            except urllib.error.HTTPError as e: loc = e.headers['Location']
            q = urllib.parse.parse_qs(urllib.parse.urlsplit(loc).query)
            self.assertEqual(mcp_hub.callback(q['code'][0], q['state'][0]), 'runway')
            for _ in range(100):
                if mcp_hub.FLOWS['runway']['state'] in ('connected', 'error'): break
                _t.sleep(.1)
            self.assertEqual(mcp_hub.FLOWS['runway']['state'], 'connected', mcp_hub.FLOWS['runway'])
            spec = connections.service_state('runway')['mcp']; self.assertEqual(spec['tool'], 'generate_video'); self.assertTrue(mcp_hub.FileStore('runway').has_tokens())
            st = os.stat(mcp_hub.FileStore('runway').path).st_mode & 0o777; self.assertEqual(st, 0o600)
            self.assertNotIn('access_token', json.dumps(mcp_hub.listing(connections.get().get('services', {}))))
            # second use: the saved token is reused, no sign-in page (interactive=False would refuse one)
            import asyncio
            tools = asyncio.run(mcp_hub._tools(spec, 'runway', spec['redirect_uri'], False)); self.assertEqual(tools[0]['name'], 'generate_video')
            mcp_hub.disconnect('runway'); self.assertFalse(mcp_hub.FileStore('runway').has_tokens())
        finally:
            mcp_hub.PRESETS.clear(); mcp_hub.PRESETS.update(orig); media.public_url = orig_pub; server.should_exit = True; connections.CONN = orig_conn
