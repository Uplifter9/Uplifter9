"""v18: our MCP server for services with an official API but no official MCP (Kling, Luma, Grok Imagine, MiniMax, Veo)."""
import asyncio, json, os, socket, sys, tempfile, threading, time, unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / 'tests'))
from mcp_servers import majestic_gen as mg  # noqa: E402
from studio import mcp_hub  # noqa: E402


def resp(code=200, data=None):
    m = mock.Mock(status_code=code, text=json.dumps(data or {})); m.json.return_value = data or {}; return m


class Adapters(unittest.TestCase):
    def test_kling_jwt_and_flow(self):
        seen = []
        def post(url, json=None, headers=None, timeout=0): seen.append((url, json, headers)); return resp(200, {'code': 0, 'data': {'task_id': 'T1'}})
        def get(url, headers=None, timeout=0, params=None): return resp(200, {'data': {'task_status': 'succeed', 'task_result': {'videos': [{'url': 'https://cdn.kling.example/v.mp4'}]}}})
        with mock.patch.dict(os.environ, {'KLING_ACCESS_KEY': 'ak', 'KLING_SECRET_KEY': 'sk'}, clear=False), mock.patch.object(mg.requests, 'post', post), mock.patch.object(mg.requests, 'get', get):
            os.environ.pop('KLING_API_KEY', None)
            tid = mg.Kling().create('sea', 9, '9:16', None)
            self.assertEqual(tid, 'text2video:T1'); url, body, h = seen[0]
            self.assertTrue(url.endswith('/v1/videos/text2video')); self.assertEqual(body['duration'], '10'); self.assertEqual(body['aspect_ratio'], '9:16')
            self.assertEqual(h['Authorization'].count('.'), 2)   # a JWT
            self.assertEqual(mg.Kling().status(tid), {'status': 'succeeded', 'video_url': 'https://cdn.kling.example/v.mp4'})

    def test_luma_grok_minimax(self):
        with mock.patch.dict(os.environ, {'LUMA_API_KEY': 'l', 'XAI_API_KEY': 'x', 'MINIMAX_API_KEY': 'm'}):
            with mock.patch.object(mg.requests, 'post', return_value=resp(200, {'id': 'L1'})) as p:
                self.assertEqual(mg.Luma().create('a', 5, '16:9', 'https://x/img.png'), 'L1'); self.assertEqual(p.call_args.kwargs['json']['keyframes']['frame0']['url'], 'https://x/img.png')
            with mock.patch.object(mg.requests, 'get', return_value=resp(200, {'state': 'completed', 'assets': {'video': 'https://luma.example/o.mp4'}})):
                self.assertEqual(mg.Luma().status('L1')['video_url'], 'https://luma.example/o.mp4')
            with mock.patch.object(mg.requests, 'get', return_value=resp(200, {'status': 'expired'})): self.assertEqual(mg.Grok().status('R')['status'], 'failed')
            calls = iter([resp(200, {'status': 'Success', 'file_id': 'F9'}), resp(200, {'file': {'download_url': 'https://mm.example/f.mp4'}})])
            with mock.patch.object(mg.requests, 'get', side_effect=lambda *a, **k: next(calls)): self.assertEqual(mg.Minimax().status('T')['video_url'], 'https://mm.example/f.mp4')

    def test_errors_are_clear_and_keys_required(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(RuntimeError) as c: mg.Luma().create('a', 5, '16:9', None)
            self.assertIn('LUMA_API_KEY', str(c.exception))
        with mock.patch.dict(os.environ, {'XAI_API_KEY': 'x'}), mock.patch.object(mg.requests, 'post', return_value=resp(402)), self.assertRaises(RuntimeError) as c:
            mg.Grok().create('a', 5, '16:9', None)
        self.assertIn('קרדיטים', str(c.exception))


FAKE_SERVER = r"""
import sys, uvicorn
sys.path.insert(0, sys.argv[1])
from pathlib import Path
from mcp_servers import majestic_gen as mg
out = Path(sys.argv[3])
class FakeVeo:
    name = 'fake veo'; keys = (); n = 0          # class-level: the server makes a new provider object per call
    def create(self, prompt, duration, ratio, image): return 'operations/abc'
    def status(self, tid):
        FakeVeo.n += 1
        return {'status': 'running'} if FakeVeo.n < 2 else {'status': 'succeeded', 'download': 'https://files.example/veo.mp4', 'download_headers': {}}
def fake_fetch(url, headers):
    tok = 'tok123'; p = out / f'{tok}.mp4'; p.write_bytes(b'\x00\x00\x00\x18ftypmp42'); mg.FILES[tok] = p; return tok, p
mg.PROVIDERS['veo'] = FakeVeo; mg._fetch = fake_fetch
port = int(sys.argv[2])
uvicorn.run(mg.http_app('veo', 'x' * 32, 'https://gen.example.org'),   # the public https address (MV_PUBLIC_URL)
            host='127.0.0.1', port=port, log_level='error')
"""


def free_port():
    s = socket.socket(); s.bind(('127.0.0.1', 0)); p = s.getsockname()[1]; s.close(); return p


class ServerEndToEnd(unittest.TestCase):
    def test_http_mode_with_token_and_hub_generation(self):
        import subprocess, requests
        tmp = Path(tempfile.mkdtemp()); script = tmp / 'fake_server.py'; script.write_text(FAKE_SERVER)
        port = free_port(); token = 'x' * 32
        proc = subprocess.Popen([sys.executable, str(script), str(ROOT), str(port), str(tmp)], stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        try:
            for _ in range(100):
                try: socket.create_connection(('127.0.0.1', port), timeout=.2).close(); break
                except OSError: time.sleep(.1)
            self.assertEqual(requests.post(f'http://127.0.0.1:{port}/mcp', json={}, timeout=5).status_code, 401)   # no token, no access
            with mock.patch.dict(os.environ, {'GEN_TOKEN': token}):
                spec = {'enabled': True, 'hub': True, 'transport': 'http', 'url': f'http://127.0.0.1:{port}/mcp', 'local': True, 'auth': 'key', 'headers_env': {'Authorization': 'GEN_TOKEN'}, 'key_prefix': 'Bearer '}
                tools = asyncio.run(mcp_hub._tools(spec, 'veo', None, False))
                self.assertEqual(mcp_hub.choose_tool(tools, 'video'), 'generate_video')
                real_sleep = asyncio.sleep
                with mock.patch('asyncio.sleep', new=lambda s: real_sleep(0.05)):
                    url, tool = asyncio.run(mcp_hub._generate(spec, 'veo', {'prompt': 'waves', 'seconds': 8, 'ratio': '9:16'}, 'video', 20))
                self.assertEqual(url, 'https://gen.example.org/files/tok123.mp4')
                self.assertEqual(requests.get(f'http://127.0.0.1:{port}/files/tok123.mp4', timeout=5).content[:8], b'\x00\x00\x00\x18ftyp')
        finally:
            proc.terminate(); proc.wait(5)

    def test_stdio_from_engine_lists_tools(self):
        spec = mcp_hub.spec_for('kling')
        tools = asyncio.run(mcp_hub._tools(spec, 'kling', None, False))
        self.assertEqual(sorted(t['name'] for t in tools), ['generate_video', 'get_task_status', 'provider_info'])

    def test_local_file_only_inside_output_folder(self):
        out = Path(tempfile.mkdtemp()); f = out / 'a.mp4'; f.write_bytes(b'x')
        with mock.patch.dict(os.environ, {'MV_GEN_OUT': str(out)}):
            self.assertEqual(mcp_hub._local_file({'content': [{'text': json.dumps({'local_file': str(f)})}]}), 'file://' + str(f.resolve()))
            self.assertIsNone(mcp_hub._local_file({'local_file': '/etc/passwd'}))

    def test_presets_are_honest(self):
        P = mcp_hub.PRESETS
        for k in ('kling', 'luma', 'grok_imagine', 'veo'): self.assertTrue(P[k]['own']); self.assertIn('בנינו', P[k]['source'])
        self.assertIn('סגרה', P['sora']['reason']); self.assertIsNone(P['midjourney']['url']); self.assertIn('לא אומת', P['pika']['source'])
        self.assertEqual(P['minimax']['stdio']['command'], 'uvx')   # the official MiniMax server stays


if __name__ == '__main__':
    unittest.main()
