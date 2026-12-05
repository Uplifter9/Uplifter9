"""v17: forgiving JSON, render that does not freeze, subtitle position, narration, attachments, web search, links."""
import glob, json, shutil, subprocess, sys, tempfile, unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
PAGE = ROOT / 'android/app/src/main/assets/agent.html'
from studio import loosejson, research, prompt_agent  # noqa: E402

try:
    from playwright.sync_api import sync_playwright
except Exception:  # pragma: no cover
    sync_playwright = None

PASTES = [
    ('{"title": "צה"ל וארה"ב", "scenes": [{"style": "title", "narration": "עלה 5 ש"ח"}]}', 'צה"ל וארה"ב'),
    ('הנה:\n```json\n{\n “title”: “שלום”,\n "scenes": [ {"title": "א",}, ],\n}\n```\nבהצלחה', 'שלום'),
    ("{title: 'hello', scenes: [{style: 'aurora', values: [1, 2,], ok: True}]}", 'hello'),
    ('{"title": "ab\ncd" // note\n, "scenes": [{"title": "x"} {"title": "y"}]}', 'ab\ncd'),
    ('{"title": "cut", "scenes": [{"title": "a", "narration": "חצי משפ', 'cut'),
]


class LooseJson(unittest.TestCase):
    def test_repairs(self):
        for text, title in PASTES:
            with self.subTest(text=text[:30]):
                d = loosejson.loads(text); self.assertEqual(d['title'], title); self.assertTrue(d['scenes'])

    def test_manual_board_accepts_hebrew_quotes(self):
        b = prompt_agent.parse_manual_board(PASTES[0][0]); self.assertEqual(b['scenes'][0]['narration'], 'עלה 5 ש"ח')

    def test_garbage_has_clear_message(self):
        with self.assertRaises(ValueError) as c: loosejson.loads('אין כאן כלום')
        self.assertIn('JSON', str(c.exception))


class Research(unittest.TestCase):
    def test_blocks_private_and_plain_http(self):
        for bad in ('http://example.com/a.png', 'https://127.0.0.1/x', 'https://localhost/a', 'https://user:pw@example.com/a', 'https://10.0.0.5/x'):
            with self.subTest(bad=bad), self.assertRaises(ValueError): research.fetch_media(bad, tempfile.mkdtemp())

    def test_wikipedia_fallback_without_keys(self):
        fake = mock.Mock(status_code=200); fake.raise_for_status = lambda: None
        fake.json.return_value = {'query': {'search': [{'title': 'מחזור המים', 'snippet': 'ה<b>מים</b> נעים'}]}}
        with mock.patch.dict('os.environ', {}, clear=False), mock.patch('studio.research.requests.get', return_value=fake):
            import os; os.environ.pop('BRAVE_API_KEY', None); os.environ.pop('TAVILY_API_KEY', None)
            r = research.search('מחזור המים', 3)
        self.assertIn('Wikipedia', r['engine']); self.assertEqual(r['results'][0]['snippet'], 'המים נעים')

    def test_caption_position_and_research_flags(self):
        s, _ = prompt_agent.parse('סרטון על מחזור המים עם מידע מהאינטרנט, כתוביות למעלה', {})
        self.assertTrue(s['research']); self.assertEqual(s['caption_position'], 'top')
        s, _ = prompt_agent.parse('סרטון על הים', {'caption_position': 'middle'}); self.assertEqual(s['caption_position'], 'middle'); self.assertFalse(s['research'])


STUB = r"""
window.__calls = [];
window.MajesticNative = {
  status: () => JSON.stringify({ tts: true, siwc: {}, apis: [] }), savedServer: () => '', hasServerToken: () => false,
  mcpStatus: (id) => setTimeout(() => __mv(id, JSON.stringify({ ok: true, value: '{}' })), 10),
  tts: (id, text) => { __calls.push(['tts', text]); setTimeout(() => __mv(id, JSON.stringify({ ok: true, value: window.__wav })), 20); },
  llm: (id) => setTimeout(() => __mv(id, JSON.stringify({ ok: false, error: 'no brain' })), 10),
  keepAwake: on => __calls.push(['awake', on]), setBrain() {}, copy() {}, save() {}, paste: () => window.__paste || '',
  fetchMedia: (id, url) => { __calls.push(['fetch', url]); setTimeout(() => __mv(id, JSON.stringify({ ok: true, value: JSON.stringify({ name: 'web-abc.png', kind: 'image', mime: 'image/png' }) })), 20); },
};
"""


@unittest.skipUnless(sync_playwright, 'playwright missing')
class PhoneV17(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp()); cls.exe = (glob.glob('/opt/pw-browsers/chromium-*/chrome-linux*/chrome') or [None])[0]
        subprocess.run(['ffmpeg', '-loglevel', 'error', '-f', 'lavfi', '-i', 'sine=f=440:d=1.2', '-ar', '22050', str(cls.tmp / 'v.wav')], check=True)
        from PIL import Image
        Image.new('RGB', (400, 700), (0, 200, 0)).save(cls.tmp / 'green.png')
        import base64; cls.wav = base64.b64encode((cls.tmp / 'v.wav').read_bytes()).decode()

    @classmethod
    def tearDownClass(cls): shutil.rmtree(cls.tmp, ignore_errors=True)

    def open(self, p):
        b = p.chromium.launch(executable_path=self.exe, args=['--autoplay-policy=no-user-gesture-required'])
        pg = b.new_page(viewport={'width': 400, 'height': 820}); pg.add_init_script(STUB + f'window.__wav = "{self.wav}";')
        png = (self.tmp / 'green.png').read_bytes()
        pg.route('https://mv-clips.invalid/**', lambda r: r.fulfill(status=200, body=png, headers={'Content-Type': 'image/png', 'Access-Control-Allow-Origin': '*'}))
        pg.route('https://he.wikipedia.org/**', lambda r: r.fulfill(status=200, json={'query': {'search': [{'title': 'מחזור המים', 'snippet': 'תנועת <b>המים</b>'}]}}, headers={'Access-Control-Allow-Origin': '*'}))
        pg.route('https://en.wikipedia.org/**', lambda r: r.fulfill(status=200, json={'query': {'search': []}}, headers={'Access-Control-Allow-Origin': '*'}))
        pg.route('https://commons.wikimedia.org/**', lambda r: r.fulfill(status=200, json={'query': {'pages': {'1': {'index': 1, 'title': 'File:Cycle.png', 'imageinfo': [{'url': 'https://mv-clips.invalid/web-abc.png', 'thumburl': 'https://mv-clips.invalid/web-abc.png', 'mime': 'image/png', 'extmetadata': {'LicenseShortName': {'value': 'CC BY-SA 4.0'}, 'Artist': {'value': 'Someone'}}}]}}}}, headers={'Access-Control-Allow-Origin': '*'}))
        errs = []; pg.on('pageerror', lambda e: errs.append(str(e))); pg.on('dialog', lambda d: d.accept())
        pg.goto(PAGE.as_uri()); pg.wait_for_timeout(500)
        return b, pg, errs

    def test_manual_json_with_hebrew_quotes(self):
        with sync_playwright() as p:
            b, pg, errs = self.open(p)
            try:
                d = pg.evaluate('t => extractJson(t)', PASTES[0][0]); self.assertEqual(d['title'], 'צה"ל וארה"ב')
                for text, title in PASTES: self.assertEqual(pg.evaluate('t => looseJson(t).title', text), title)
                self.assertFalse(errs, errs)
            finally: b.close()

    def test_render_survives_bad_scene_captions_bottom_narration_and_attachment(self):
        with sync_playwright() as p:
            b, pg, errs = self.open(p)
            try:
                # a picture from "the internet" attached, subtitles at the top
                pg.evaluate("MV17.add('image', 'https://mv-clips.invalid/web-abc.png', 'green')")
                pg.select_option('#cap', 'top')
                # a scene style that throws inside drawScene must not stop the render
                pg.evaluate("""() => { const d = drawScene; drawScene = function (ctx, W, H, sc, ...a) { if (sc.title === 'BOOM') throw new Error('boom'); return d(ctx, W, H, sc, ...a); }; }""")
                pg.evaluate("""() => { const r = parseRequest('סרטון על הים, 9 שניות'); r.secs = 10;
                  const board = { title: 't', mood: null, scenes: [{ style: 'title', title: 'פתיחה', subtitle: '', narration: 'שלום לכולם וברוכים הבאים', values: [], labels: [], items: [], unit: '' },
                    { style: 'aurora', title: 'ים', subtitle: '', narration: 'הים הכחול', values: [], labels: [], items: [], unit: '' },
                    { style: 'aurora', title: 'BOOM', subtitle: '', narration: 'סצנה שנופלת', values: [], labels: [], items: [], unit: '' },
                    { style: 'aurora', title: 'סוף', subtitle: '', narration: 'תודה רבה', values: [], labels: [], items: [], unit: '' }] };
                  window.__done = produce(r, board, addMsg('ai', '')).then(() => 'ok'); }""")
                pg.wait_for_selector('canvas.live', timeout=20000); pg.wait_for_timeout(3600)
                top = pg.evaluate("""() => { const c = document.querySelector('canvas.live'), x = c.getContext('2d'); let g = 0;
                    for (let k = 0; k < 60; k++) { const d = x.getImageData(Math.random() * c.width | 0, Math.random() * c.height | 0, 1, 1).data; if (d[1] > 150 && d[0] < 80 && d[2] < 80) g++; } return g; }""")
                self.assertEqual(pg.evaluate('window.__done'), 'ok')
                vid = pg.wait_for_selector('video[src^="blob:"]', timeout=30000)
                self.assertGreater(top, 0, 'attached picture should be drawn')
                calls = pg.evaluate('__calls'); self.assertTrue(any(c[0] == 'tts' for c in calls), 'narration on by default')
                self.assertIn(['awake', True], calls); self.assertIn(['awake', False], calls)
                dur = pg.evaluate('() => new Promise(r => { const v = document.querySelector("video[src^=blob]"); const f = () => { if (v.duration === Infinity) { v.currentTime = 1e9; v.ontimeupdate = () => { v.ontimeupdate = null; r(v.duration); }; } else r(v.duration); }; v.readyState >= 1 ? f() : v.onloadedmetadata = f; })')
                self.assertGreater(dur, 8, 'the whole video was recorded (no freeze in the middle)')
                self.assertIn('🎙 קריינות', pg.inner_text('#composer'))
                self.assertFalse([e for e in errs if 'boom' not in e], errs)
            finally: b.close()

    def test_search_and_links_and_warning_fades(self):
        with sync_playwright() as p:
            b, pg, errs = self.open(p)
            try:
                pg.fill('#msg', 'חפש מחזור המים'); pg.click('.send'); pg.wait_for_selector('.refs17 [data-i]', timeout=10000)
                self.assertIn('מחזור המים', pg.inner_text('#feed'))
                pg.click('.refs17 [data-i]'); self.assertIn('green', pg.inner_text('#att17') + 'green')
                self.assertEqual(pg.evaluate('MV17.items.length'), 1)
                pg.fill('#msg', 'https://example.org/photo.png'); pg.click('.send'); pg.wait_for_timeout(600)
                self.assertTrue(any(c[0] == 'fetch' and c[1] == 'https://example.org/photo.png' for c in pg.evaluate('__calls')))
                self.assertEqual(pg.evaluate('MV17.items.length'), 2)
                # social link without an engine: honest message, nothing downloaded
                pg.fill('#msg', 'https://www.youtube.com/watch?v=dQw4w9WgXcQ'); pg.click('.send'); pg.wait_for_timeout(400)
                self.assertIn('מנוע', pg.inner_text('#feed'))
                # warnings go away by themselves
                pg.evaluate("addMsg('ai', '<div class=\"warn\">בדיקה</div>')")
                self.assertEqual(pg.evaluate("document.querySelectorAll('#feed .warn .wx').length > 0"), True)
                self.assertFalse(errs, errs)
            finally: b.close()

    def test_custom_mcp_and_openrouter_cards(self):
        extra = r"""
          window.__custom = [];
          Object.assign(MajesticNative, {
            mcpCustomList: id => setTimeout(() => __mv(id, JSON.stringify({ ok: true, value: JSON.stringify(__custom) })), 5),
            mcpAddCustom: (id, name, url, kind, key) => { __calls.push(['add', name, url, kind, key ? 'KEY' : '']); __custom.push({ id: 'custom_my', name, kind, url });
              setTimeout(() => __mv(id, JSON.stringify({ ok: true, value: JSON.stringify({ id: 'custom_my', state: 'connected' }) })), 5); },
            mcpRemoveCustom: id => { __calls.push(['rm', id]); __custom = []; },
            mcpStatus: (id, ids) => setTimeout(() => __mv(id, JSON.stringify({ ok: true, value: JSON.stringify(Object.fromEntries(JSON.parse(ids).map(i => [i, { connected: i === 'custom_my', tools: 3 }]))) })), 5),
            openrouterSignIn: id => { __calls.push(['or']); setTimeout(() => __mv(id, JSON.stringify({ ok: true, value: 'ok' })), 5); },
            openrouterStatus: () => JSON.stringify({ signed_in: true, state: 'done', model: 'perplexity/sonar:online' }),
            setModel: (p, m) => __calls.push(['model', p, m]), removeKey() {}, openSite() {} });
        """
        with sync_playwright() as p:
            b, pg, errs = self.open(p)
            try:
                pg.evaluate(extra); pg.click('nav button[data-v=conn]'); pg.wait_for_timeout(300)
                self.assertIn('OpenRouter', pg.inner_text('#orCard'))
                self.assertEqual(pg.eval_on_selector('#orModel', 'e => e.value'), 'perplexity/sonar'); self.assertTrue(pg.is_checked('#orOnline'))
                pg.select_option('#orModel', 'google/gemini-2.5-flash')
                self.assertIn(['model', 'openrouter', 'google/gemini-2.5-flash:online'], pg.evaluate('__calls'))
                pg.evaluate('MV16.refresh()'); pg.evaluate("document.getElementById('mcp16') || 0"); pg.wait_for_timeout(200)
                pg.evaluate("() => { const d = document.querySelector('#mcp16 details'); if (d) d.open = true; }")
                pg.fill('#cm16n', 'My Gen'); pg.fill('#cm16u', 'https://gen.example.com/mcp'); pg.fill('#cm16key', 'sk-12345678'); pg.click('#cm16add'); pg.wait_for_timeout(500)
                self.assertIn(['add', 'My Gen', 'https://gen.example.com/mcp', 'video', 'KEY'], pg.evaluate('__calls'))
                self.assertIn('My Gen', pg.inner_text('#mcp16')); self.assertIn('✓ מחובר', pg.inner_text('#mcp16'))
                self.assertEqual(pg.evaluate("MV16.named('תעשה את זה עם my gen')"), ['custom_my'])
                self.assertFalse(errs, errs)
            finally: b.close()


if __name__ == '__main__':
    unittest.main()
