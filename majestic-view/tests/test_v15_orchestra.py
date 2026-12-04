"""v15: orchestra — several services in one video, one sub-agent per service, in parallel, then one render."""
import json, shutil, subprocess, sys, tempfile, threading, time, unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT))
from studio import prompt_agent, orchestra, longform, agent
from studio.browser_agent import NeedUser

REQ = 'סרטון הסבר משולב על מחזור המים, 40 שניות, עם Kling ו-Veo ו-Runway, ומוזיקה מ-Suno'


def fake_clip(path, color):
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-f', 'lavfi', '-i', f'color=c={color}:s=320x568:d=2', '-pix_fmt', 'yuv420p', str(path)], check=True)
    return path


class Orchestra(unittest.TestCase):
    def test_parse_names_every_service(self):
        s, notes = prompt_agent.parse(REQ)
        self.assertEqual(s['video_providers'], ['kling', 'veo', 'runway'])
        self.assertEqual(s['mode'], 'hybrid'); self.assertEqual(s['music_source'], 'suno')
        self.assertTrue(any('אורקסטרה' in n for n in notes))
        s2, _ = prompt_agent.parse('סרטון קוד בלבד על חלל, 20 שניות'); self.assertEqual(s2['mode'], 'code'); self.assertEqual(s2['video_providers'], [])
        s3, _ = prompt_agent.parse('סרטון גנרטיבי בלבד על חלל עם Sora, 20 שניות'); self.assertEqual(s3['mode'], 'generative')

    def test_assign_skips_unready_and_round_robins(self):
        def choose(cfg, p, route):
            if p == 'runway': raise ValueError('not connected')
            return 'browser' if p == 'kling' else 'api'
        m, routes, warn = orchestra.assign(['a', 'b', 'c', 'd'], ['kling', 'veo', 'runway'], {}, 'auto', choose)
        self.assertEqual(m, {'a': 'kling', 'b': 'veo', 'c': 'kling', 'd': 'veo'}); self.assertEqual(routes, {'kling': 'browser', 'veo': 'api'})
        self.assertTrue(any('Runway' in w for w in warn))

    def test_full_orchestra_then_real_render(self):
        orig = agent.choose
        agent.choose = lambda cfg, p, route='auto': {'kling': 'browser', 'veo': 'api', 'runway': 'mcp'}[p]
        try:
            s, _ = prompt_agent.parse(REQ, {'authorized': True, 'resolution': 360, 'voice': 'none'})
            s['use_llm'] = False
            project, plan = prompt_agent.build(s, {})
        finally: agent.choose = orig
        gen = [sc for sc in project['scenes'] if sc.get('generate')]
        self.assertGreaterEqual(len(gen), 2)
        self.assertEqual({sc['generate']['provider'] for sc in gen} - {'kling', 'veo', 'runway'}, set())
        self.assertEqual(plan['routes']['ready'], True); self.assertGreaterEqual(len(plan['routes']['providers']), 2)
        out = Path(tempfile.mkdtemp())
        steps = orchestra.steps_for(project, s); ids = [x['id'] for x in steps]
        self.assertIn('render', ids); self.assertIn('music', ids)
        snaps = []; board = orchestra.Board(steps, snaps.append)
        running, peak, lock = set(), [0], threading.Lock()

        def gen_one(sc, g, route):
            with lock: running.add(g['provider']); peak[0] = max(peak[0], len(running))
            try:
                time.sleep(0.6)
                if g['provider'] == 'runway': raise NeedUser('צריך להתחבר ל-Runway')
                return fake_clip(out / f"{sc['id']}.mp4", {'kling': 'red', 'veo': 'blue'}[g['provider']])
            finally:
                with lock: running.discard(g['provider'])

        class FakeBrowser:
            def generate(self, service, prompt, target, kind):
                subprocess.run(['ffmpeg', '-v', 'error', '-y', '-f', 'lavfi', '-i', 'sine=f=440:d=45', str(target)], check=True)
                return {'path': str(target)}

        rep = orchestra.run(project, out, {}, s, gen_one, board, log=lambda m: None, browser=FakeBrowser())
        self.assertGreaterEqual(peak[0], 2, 'service sub-agents ran side by side')
        states = {r['scene']: r for r in rep}
        self.assertEqual(states['music']['state'], 'generated'); self.assertTrue(project['audio']['music_file'].endswith('suno.mp3'))
        rw = [r for r in rep if r.get('provider') == 'runway']
        if rw:
            self.assertTrue(all(r['state'] == 'fallback_code' for r in rw))
            self.assertEqual(board.get('gen_runway')['state'], 'fallback')
        ok = [r for r in rep if r['state'] == 'generated' and r['scene'] != 'music']; self.assertTrue(ok)
        self.assertFalse(any(sc.get('generate') for sc in project['scenes']))
        self.assertTrue(snaps and all('state' in x for x in snaps[-1]))
        res = longform.render_project(project, out, allow_paid=True)
        final = out / 'final.mp4'; self.assertTrue(final.exists() and final.stat().st_size > 10000)
        info = json.loads(subprocess.run(['ffprobe', '-v', 'error', '-show_streams', '-of', 'json', str(final)], capture_output=True, text=True).stdout)
        self.assertEqual({x['codec_type'] for x in info['streams']}, {'video', 'audio'})
        shutil.rmtree(out, ignore_errors=True)

    def test_unauthorized_never_calls_services(self):
        s, _ = prompt_agent.parse(REQ); s['use_llm'] = False
        project = {'title': 't', 'ratio': '9:16', 'audio': {'music': True}, 'voice': {'provider': 'none'},
                   'scenes': [{'id': 's1', 'duration_seconds': 3, 'generate': {'provider': 'kling', 'prompt': 'x', 'route': 'api'}}]}
        called = []
        rep = orchestra.run(project, tempfile.mkdtemp(), {}, s, lambda *a: called.append(a), orchestra.Board(orchestra.steps_for(project, s)), log=lambda m: None, browser=object())
        self.assertEqual(called, []); self.assertTrue(all(r['state'].startswith('fallback') for r in rep))


class ServerFlow(unittest.TestCase):
    def test_chat_job_steps_and_ticket_video(self):
        import os, urllib.request, urllib.error
        from http.server import ThreadingHTTPServer
        os.environ['MV_TRUSTED_PROXY_HOST'] = 'mv.example.sslip.io'; os.environ['MV_REMOTE_TOKEN'] = 't' * 44
        sys.path.insert(0, str(ROOT / 'app')); import server
        httpd = ThreadingHTTPServer(('127.0.0.1', 0), server.Handler); port = httpd.server_address[1]
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        op = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        H = {'Host': 'mv.example.sslip.io', 'X-Forwarded-For': '1.2.3.4', 'Authorization': 'Bearer ' + 't' * 44, 'Content-Type': 'application/json'}
        def req(path, body=None, headers=H):
            r = urllib.request.Request(f'http://127.0.0.1:{port}{path}', data=None if body is None else json.dumps(body).encode(), headers=headers)
            try:
                with op.open(r, timeout=60) as x: return x.status, x.read()
            except urllib.error.HTTPError as e: return e.code, e.read()
        try:
            code, b = req('/api/agent/chat', {'message': 'סרטון קוד בלבד על כוכבים, 8 שניות, 360p, בלי קריינות'}); self.assertEqual(code, 202, b)
            jid = json.loads(b)['id']
            for _ in range(240):
                time.sleep(1); st = json.loads(req('/api/jobs/' + jid)[1])
                if st['state'] in ('done', 'error'): break
            self.assertEqual(st['state'], 'done', st.get('error'))
            self.assertEqual(st['steps'][-1]['id'], 'render'); self.assertEqual(st['steps'][-1]['state'], 'done')
            nh = {k: v for k, v in H.items() if k != 'Authorization'}
            code, data = req(f'/files/{jid}/final.mp4', headers=nh); self.assertNotIn(b'ftyp', data[:16]); self.assertIn(b'<html', data[:200])   # no token, no ticket -> pairing page
            t = json.loads(req('/api/live/ticket', {})[1])['ticket']
            code, data = req(f'/files/{jid}/final.mp4?t={t}', headers=nh); self.assertEqual(code, 200); self.assertGreater(len(data), 5000)
            code, data = req(f'/files/{jid}/project.json?t={t}', headers=nh); self.assertNotIn(b'"scenes"', data)   # a ticket only opens the video / thumbnail
        finally:
            httpd.shutdown(); httpd.server_close(); os.environ.pop('MV_TRUSTED_PROXY_HOST'); os.environ.pop('MV_REMOTE_TOKEN')


if __name__ == '__main__': unittest.main()
