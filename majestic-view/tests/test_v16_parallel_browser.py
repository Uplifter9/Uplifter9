"""v16: several browser sub-agents at once — one tab each, results awaited side by side, split live view."""
import subprocess, sys, tempfile, threading, time, unittest
from functools import partial
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from pathlib import Path
from unittest.mock import patch
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT))
from studio import connections


class ParallelTabs(unittest.TestCase):
    def test_three_services_overlap_and_grid(self):
        from studio import browser_agent as ba
        ba.ALLOW_PRIVATE_FOR_TESTS = True; self.addCleanup(setattr, ba, 'ALLOW_PRIVATE_FOR_TESTS', False)
        with tempfile.TemporaryDirectory() as d:
            site = Path(d) / 'site'; site.mkdir()
            subprocess.run(['ffmpeg', '-v', 'error', '-y', '-f', 'lavfi', '-i', 'testsrc2=s=160x90:r=24:d=1', '-pix_fmt', 'yuv420p', str(site / 'out.mp4')], check=True)
            # every mock service "renders" for 3 seconds after Generate is clicked
            (site / 'create.html').write_text("<textarea placeholder='Describe'></textarea><button id=g>Generate</button><div id=r></div>"
                                               "<script>g.onclick=()=>setTimeout(()=>r.innerHTML='<video src=/out.mp4></video>',3000)</script>")
            srv = ThreadingHTTPServer(('127.0.0.1', 0), partial(SimpleHTTPRequestHandler, directory=str(site))); threading.Thread(target=srv.serve_forever, daemon=True).start()
            base = f'http://127.0.0.1:{srv.server_address[1]}'
            svc = lambda n: {'kind': 'video', 'name': n, 'env': None, 'site': base + '/create.html', 'create': base + f'/create.html?{n}', 'domain': '127.0.0.1', 'routes': ['browser']}
            with patch.dict(connections.SERVICES, {'m1': svc('m1'), 'm2': svc('m2'), 'm3': svc('m3')}), patch.object(connections, 'CONN', Path(d) / 'c.json'), patch.object(ba, 'PROFILE', Path(d) / 'profile'):
                agent = ba.BrowserAgent(); res = {}
                try:
                    agent.call(lambda: agent._context() and True)
                    t0 = time.time()
                    ths = [threading.Thread(target=lambda n=n: res.setdefault(n, agent.generate(n, f'shot {n}', Path(d) / f'{n}.mp4', 'video', 60, use_llm=False))) for n in ('m1', 'm2', 'm3')]
                    for t in ths: t.start()
                    grid = None; tabs = []
                    for _ in range(60):
                        time.sleep(0.25); st = agent.live_state()
                        if len(st.get('tabs', [])) >= 2 and grid is None:
                            tabs = st['tabs']; grid = agent.live_grid(50)
                            agent.live_focus(1); self.assertTrue(agent.live_state()['tabs'][1]['focused'])
                        if all(not t.is_alive() for t in ths): break
                    for t in ths: t.join(60)
                    took = time.time() - t0
                    self.assertEqual(set(res), {'m1', 'm2', 'm3'})
                    for n, r in res.items(): self.assertGreater(Path(r['path']).stat().st_size, 1000, n)
                    self.assertGreaterEqual(agent.peak_tabs, 3, 'three tabs open at the same time')
                    self.assertLess(took, 3 * 3 + 6, f'waits overlapped (took {took:.1f}s, one-by-one would be > 13s)')
                    self.assertTrue(grid and grid[:2] == b'\xff\xd8', 'split view is a JPEG'); self.assertGreaterEqual(len(tabs), 2)
                    from PIL import Image; import io
                    self.assertGreater(Image.open(io.BytesIO(grid)).width, 700, 'grid holds tabs side by side')
                finally:
                    agent.close(); srv.shutdown()


if __name__ == '__main__': unittest.main()
