"""v16 on the phone page (agent.html) in a real Chromium, with a stand-in for the native bridge:
switch / wheel / formats, MCP connect card, credit lights, the autonomous pick, parallel generation per service,
and the clips drawn into the on-device render (pixels checked). The Java MCP client itself is compiled by the APK build."""
import glob, json, shutil, subprocess, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PAGE = ROOT / 'android/app/src/main/assets/agent.html'

try:
    from playwright.sync_api import sync_playwright
except Exception:  # pragma: no cover
    sync_playwright = None

STUB = r"""
window.__calls = [];
const reply = (id, v, ok = true) => setTimeout(() => window.__mv(id, JSON.stringify(ok ? { ok: true, value: v } : { ok: false, error: v })), 30);
window.__mcp = { runway: { connected: true, tools: 4, tool: 'generate_video' }, fal: { connected: true, tools: 9, tool: 'run_model' }, suno: { connected: false } };
window.MajesticNative = {
  status: () => JSON.stringify({ tts: false, siwc: {}, apis: [] }),
  savedServer: () => '', hasServerToken: () => false,
  mcpStatus: (id, ids) => { __calls.push(['status']); reply(id, JSON.stringify(window.__mcp)); },
  mcpConnect: (id, svc) => { __calls.push(['connect', svc]); window.__mcp[svc] = { signing_in: true }; reply(id, JSON.stringify({ state: 'waiting_signin' }));
    setTimeout(() => { window.__mcp[svc] = { connected: true, tools: 3, tool: 'create_song' }; }, 400); },
  mcpDisconnect: svc => { __calls.push(['disconnect', svc]); window.__mcp[svc] = {}; },
  mcpGenerate: (id, svc, kind, prompt, secs, ratio) => { __calls.push(['gen', svc, kind, prompt, secs, ratio, performance.now()]);
    setTimeout(() => window.__mv(id, JSON.stringify({ ok: true, value: JSON.stringify({ name: svc + '-abc123.webm', mime: 'video/webm', bytes: 1000 }) })), 900); },
  llm: (id) => reply(id, 'no brain', false), setBrain() {}, copy() {}, save() {},
};
"""


@unittest.skipUnless(sync_playwright, 'playwright missing')
class PhoneV16(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp())
        cls.clip = cls.tmp / 'red.webm'
        subprocess.run(['ffmpeg', '-loglevel', 'error', '-f', 'lavfi', '-i', 'color=c=red:s=320x568:d=3:r=25', '-c:v', 'libvpx', '-b:v', '300k', str(cls.clip)], check=True)
        cls.exe = (glob.glob('/opt/pw-browsers/chromium-*/chrome-linux*/chrome') or [None])[0]

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def page(self, p):
        b = p.chromium.launch(executable_path=self.exe, args=['--autoplay-policy=no-user-gesture-required'])
        pg = b.new_page(viewport={'width': 400, 'height': 820})
        pg.add_init_script(STUB)
        data = self.clip.read_bytes()
        pg.route('https://mv-clips.invalid/**', lambda r: r.fulfill(status=200, body=data, headers={'Content-Type': 'video/webm', 'Access-Control-Allow-Origin': '*'}))
        errs = []; pg.on('pageerror', lambda e: errs.append(str(e)))
        pg.on('dialog', lambda d: d.accept())
        pg.goto(PAGE.as_uri()); pg.wait_for_timeout(600)
        return b, pg, errs

    def test_bar_and_connect_card(self):
        with sync_playwright() as p:
            b, pg, errs = self.page(p)
            try:
                self.assertIn('התאמה אישית', pg.inner_text('#sw16'))
                pg.click('#sw16'); self.assertIn('אוטונומי', pg.inner_text('#sw16')); self.assertTrue(pg.is_visible('#budget16'))
                opts = pg.eval_on_selector_all('#ratio option', 'os => os.map(o => o.dataset.p + "=" + o.value)')
                for want in ('reels=9:16', 'tiktok=9:16', 'youtube=16:9', 'facebook=16:9', 'square=1:1', 'feed=4:5'): self.assertIn(want, opts)
                # wheel: 2 minutes 30 seconds
                pg.click('#wheelBtn')
                pg.eval_on_selector_all('.wcol16', 'cs => { cs[1].scrollTop = 2 * 36; cs[2].scrollTop = 30 * 36; }'); pg.wait_for_timeout(300)
                pg.click('#wOk'); self.assertEqual(pg.eval_on_selector('#len', 'e => e.dataset.secs'), '150')
                self.assertEqual(pg.evaluate('parseRequest("סרטון על הים").secs'), 150)
                ov = pg.evaluate('MV16.overrides()'); self.assertEqual(ov['agent_mode'], 'auto'); self.assertEqual(ov['seconds'], 150)
                # credit lights for the connected services
                pg.evaluate("localStorage.setItem('mv_credits', JSON.stringify({ runway: { balance: 30, full: 500 }, fal: { balance: 80, full: 100 } }))")
                pg.evaluate('MV16.refresh()'); pg.wait_for_timeout(200)
                lights = pg.inner_text('#lights16'); self.assertIn('🔴', lights); self.assertIn('🟢', lights)
                # connections tab: MCP card, connect Suno with the account
                pg.click('nav button[data-v=conn]'); pg.wait_for_selector('#mcp16')
                card = pg.inner_text('#mcp16')
                for w in ('Runway', 'Suno', 'Kling', 'אין ל-Kling שרת MCP רשמי', '✓ מחובר'): self.assertIn(w, card)
                pg.click('[data-mc=suno]'); pg.wait_for_timeout(3800)
                self.assertIn(['connect', 'suno'], [c for c in pg.evaluate('__calls') if c[0] == 'connect'])
                self.assertEqual(pg.evaluate('JSON.parse(JSON.stringify(window.__mcp)).suno.connected'), True)
                self.assertFalse(errs, errs)
            finally:
                b.close()

    def test_autonomous_parallel_and_clips_in_render(self):
        with sync_playwright() as p:
            b, pg, errs = self.page(p)
            try:
                pg.evaluate("localStorage.setItem('mv_agent', JSON.stringify('auto')); localStorage.setItem('mv_credits', JSON.stringify({ runway: { balance: 400, full: 500 }, fal: { balance: 90, full: 100 } }))")
                pg.reload(); pg.wait_for_timeout(700)
                pg.fill('#len', '12 שניות'); pg.select_option('#ratio', index=0)
                pg.fill('#msg', 'סרטון על טיול בטבע ושקיעה בים'); pg.click('.send')
                # capture a frame while the render runs
                pg.wait_for_selector('canvas.live', timeout=30000); pg.wait_for_timeout(2500)
                px = pg.evaluate("""() => { const c = document.querySelector('canvas.live'); const x = c.getContext('2d');
                    let red = 0; for (let k = 0; k < 40; k++) { const d = x.getImageData(Math.random() * c.width | 0, Math.random() * c.height * .6 | 0, 1, 1).data; if (d[0] > 180 && d[1] < 60 && d[2] < 60) red++; } return red; }""")
                pg.wait_for_selector('video[src^="blob:"]', timeout=60000)
                gens = [c for c in pg.evaluate('__calls') if c[0] == 'gen']
                text = pg.inner_text('#feed')
                self.assertGreaterEqual(len(gens), 2, text)
                self.assertEqual({g[1] for g in gens} >= {'runway', 'fal'}, True, gens)
                starts = sorted(g[6] for g in gens)
                self.assertLess(starts[1] - starts[0], 500, 'services must run in parallel')
                self.assertTrue(all(g[5] == '9:16' for g in gens))
                self.assertIn('🤖 בחירה אוטונומית', text)
                self.assertIn('קטעים משירותים', text)
                self.assertGreater(px, 0, 'generated clip pixels should appear in the render')
                cr = pg.evaluate("JSON.parse(localStorage.getItem('mv_credits'))")
                self.assertTrue(cr['runway'].get('spent', 0) > 0 or cr['fal'].get('spent', 0) > 0)
                self.assertFalse(errs, errs)
            finally:
                b.close()

    def test_custom_mode_only_named_and_budget(self):
        with sync_playwright() as p:
            b, pg, errs = self.page(p)
            try:
                pg.evaluate('MV16.refresh()'); pg.wait_for_timeout(200)
                board = {'scenes': [{'style': 'title', 'title': 'a'}] + [{'style': 'aurora', 'title': f'ים {i}', 'narration': ''} for i in range(6)] + [{'style': 'aurora', 'title': 'end'}]}
                r = {'request': 'ים', 'secs': 40, 'mood': 'calm'}
                plan = pg.evaluate('([b, r]) => MV16.plan(b, r, "תעשה את זה ב-Runway", false)', [board, r])
                self.assertTrue(plan['map']); self.assertEqual({v['id'] for v in plan['map'].values()}, {'runway'})
                plan2 = pg.evaluate('([b, r]) => MV16.plan(b, r, "סרטון על הים", false)', [board, r])
                self.assertEqual(plan2['map'], {})
                pg.evaluate("localStorage.setItem('mv_budget', JSON.stringify('30'))")
                plan3 = pg.evaluate('([b, r]) => MV16.plan(b, r, "סרטון על הים", true)', [board, r])
                self.assertLessEqual(plan3['total'], 30); self.assertTrue(any('תקציב' in n for n in plan3['notes']))
                # a service with an empty balance is skipped
                pg.evaluate("localStorage.setItem('mv_budget', '\"\"'); localStorage.setItem('mv_credits', JSON.stringify({ runway: { balance: 0 }, fal: { balance: 0 } }))")
                plan4 = pg.evaluate('([b, r]) => MV16.plan(b, r, "סרטון על הים", true)', [board, r])
                self.assertEqual(plan4['map'], {})
                self.assertFalse(errs, errs)
            finally:
                b.close()


if __name__ == '__main__':
    unittest.main()
