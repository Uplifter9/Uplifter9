"""v7: sound engine, Hebrew word matching, illustration, photos licence filter, chat editor, AI-model
connector (mocked), connection store, prompt agent v7 and the autonomous browser (local mock site)."""
import glob, json, os, tempfile, threading, unittest, wave
from functools import partial
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from pathlib import Path
from unittest.mock import patch
from studio import textmatch, audio_engine as ae, illustrate, photos, editor, prompt_agent as pa, llm, connections, motion
from studio.core import ff, probe

class TextMatch(unittest.TestCase):
    def test_hebrew_prefix_and_whole_word(self):
        self.assertTrue(textmatch.has('טיול בים', 'ים')); self.assertTrue(textmatch.has('הים התיכון', 'ים'))
        self.assertFalse(textmatch.has('טיול בהרים', 'ים')); self.assertFalse(textmatch.has('סרט קולנועי', 'קול'))
        self.assertTrue(textmatch.has('תחליף למוזיקה רגועה', 'מוזיקה')); self.assertTrue(textmatch.has('make it epic', 'epic'))

class Sound(unittest.TestCase):
    def test_music_any_length_and_moods(self):
        with tempfile.TemporaryDirectory() as d:
            for mood in ae.MOODS:
                r = ae.make_music(Path(d) / f'{mood}.wav', 6, mood); self.assertEqual(r['mood'], mood)
                with wave.open(str(Path(d) / f'{mood}.wav')) as w: self.assertAlmostEqual(w.getnframes() / w.getframerate(), 6, delta=.05); self.assertEqual(w.getnchannels(), 2)
            r = ae.make_music(Path(d) / 'long.wav', 900, 'upbeat'); self.assertLess(r['unique_bars'], 40)  # bars are reused: unlimited length is cheap

    def test_mood_and_sfx_events(self):
        self.assertEqual(ae.pick_mood('טריילר אפי'), 'epic'); self.assertEqual(ae.pick_mood('x', 'course'), 'lofi')
        tl = [{'id': 'a', 'start': 0, 'end': 3}, {'id': 'b', 'start': 3, 'end': 6}, {'id': 'c', 'start': 6, 'end': 9}]
        ev = ae.sfx_events(tl, {'a': {'style': 'title'}, 'b': {'style': 'listicle'}, 'c': {'style': 'aurora'}})
        kinds = [k for k, _ in ev]; self.assertIn('impact', kinds); self.assertIn('pop', kinds); self.assertEqual(kinds.count('whoosh'), 2); self.assertIn('riser', kinds)

    def test_finalize_mix_with_voice_ducking(self):
        with tempfile.TemporaryDirectory() as d:
            v = Path(d) / 'v.mp4'
            ff('-f', 'lavfi', '-i', 'color=c=black:s=320x180:r=24:d=4', '-f', 'lavfi', '-i', 'sine=f=300:d=4', '-shortest', '-pix_fmt', 'yuv420p', '-c:a', 'aac', v)
            info = ae.finalize(v, d, [{'id': 'a', 'start': 0, 'end': 2}, {'id': 'b', 'start': 2, 'end': 4}], [{'id': 'a', 'style': 'title'}, {'id': 'b', 'style': 'aurora'}], 'calm', True, True, .5, True)
            self.assertEqual(info['music']['mood'], 'calm'); self.assertGreater(info['sfx'], 0)
            self.assertAlmostEqual(float(probe(v)['format']['duration']), 4, delta=.15)

class Visuals(unittest.TestCase):
    def test_illustration_detection(self):
        self.assertEqual(illustrate.detect('טיול בהרים')[0], 'mountains'); self.assertEqual(illustrate.detect('שקיעה על הים')[0:2], ('sea', 'sunset'))
        self.assertEqual(illustrate.detect('העיר בלילה')[0:2], ('city', 'night')); self.assertEqual(illustrate.detect('מסע לחלל')[1], 'night')

    def test_new_styles_render(self):
        for st in ('illustration', 'process'):
            for w, h in ((320, 180), (180, 320)):
                im = motion.make(st, {'title': 'שקיעה על הים', 'items': ['א', 'ב', 'ג'], 'duration_seconds': 3}, {}, w, h)(1.5, 3); self.assertEqual(im.size, (w, h))

    def test_photo_licence_filter(self):
        for ok in ('CC BY-SA 4.0', 'CC0', 'Public domain', 'CC BY 2.0'): self.assertTrue(photos.license_ok(ok), ok)
        for bad in ('CC BY-NC 2.0', 'CC BY-ND 3.0', 'Fair use', ''): self.assertFalse(photos.license_ok(bad), bad)

class Editor(unittest.TestCase):
    def project(self):
        return {'title': 'x', 'ratio': '16:9', 'audio': {'music': True, 'sfx': True, 'mood': 'calm'}, 'voice': {'provider': 'edge'},
                'scenes': [{'id': f's{i}', 'style': 'aurora', 'title': f't{i}', 'duration_seconds': 5} for i in range(1, 6)]}

    def test_rule_edits(self):
        with patch.object(llm, 'available', return_value=False):
            p = self.project()
            self.assertTrue(editor.edit(p, 'תקצר את הסצנה השלישית')[1]); self.assertLess(p['scenes'][2]['duration_seconds'], 5)
            editor.edit(p, 'מוזיקה אפית ובלי אפקטים'); self.assertEqual(p['audio']['mood'], 'epic'); self.assertFalse(p['audio']['sfx'])
            editor.edit(p, 'בלי קריינות'); self.assertEqual(p['voice']['provider'], 'none')
            editor.edit(p, 'תעשה את זה 2 דקות'); self.assertAlmostEqual(sum(s['duration_seconds'] for s in p['scenes']), 120, delta=2)
            editor.edit(p, 'תשנה את הכותרת של סצנה 1 ל: שלום'); self.assertEqual(p['scenes'][0]['title'], 'שלום')
            editor.edit(p, 'תעשה הכל ציורי'); self.assertEqual(p['scenes'][2]['style'], 'illustration')
            editor.edit(p, 'מחק סצנה 2'); self.assertEqual(len(p['scenes']), 4)
            editor.edit(p, 'תוסיף סצנה בסוף: תודה'); self.assertEqual(p['scenes'][-1]['narration'], 'תודה')
            reply, changes = editor.edit(p, 'בלה בלה'); self.assertFalse(changes)

class PromptAgentV7(unittest.TestCase):
    def test_unlimited_length_and_free_text(self):
        s, _ = pa.parse('דוקומנטרי של 5 שעות על תולדות האנושות'); self.assertEqual(s['seconds'], 18000)
        self.assertEqual(pa.parse_duration('1:30:00')[0], 5400); self.assertEqual(pa.parse_duration('שעה וחצי')[0], 5400); self.assertEqual(pa.parse_duration('2:30')[0], 150)
        proj, plan = pa.build(s); self.assertEqual(plan['chapters'], 60); self.assertTrue(plan['long_form'])

    def test_sound_on_by_default_and_voice(self):
        s, notes = pa.parse('סרטון הסבר על מחזור המים, דקה, עם קריינות'); self.assertTrue(s['music']); self.assertTrue(s['sfx']); self.assertEqual(s['voice'], 'edge')
        s, _ = pa.parse('ריל על קפה בלי מוזיקה'); self.assertFalse(s['music'])
        s, _ = pa.parse('סרטון קולנועי על ים'); self.assertNotEqual(s['voice'], 'edge')  # "קול" inside "קולנועי" is not "voice"
        s, _ = pa.parse('סרטון הסבר על אור\nתסריט: האור נע מהר. הוא מגיע מהשמש.'); proj, plan = pa.build(s); self.assertEqual(plan['voice'], 'edge')  # auto narration for narrated types with a script

    def test_photo_and_illustrated_formats(self):
        s, _ = pa.parse('ריאליסטי מתמונות אמיתיות על פריז, דקה'); self.assertEqual(s['format'], 'photo'); proj, plan = pa.build(s); self.assertGreater(plan['photo_scenes'], 0)
        s, _ = pa.parse('סרטון מאויר על יער'); self.assertEqual(s['format'], 'illustrated'); proj, _ = pa.build(s); self.assertIn('illustration', [x['style'] for x in proj['scenes']])

    def test_llm_storyboard_used_when_connected(self):
        board = {'title': 'מחזור המים', 'mood': 'ambient', 'scenes': [
            {'style': 'title', 'title': 'מחזור המים', 'subtitle': '', 'narration': 'מחזור המים.', 'values': [], 'labels': [], 'unit': '', 'items': [], 'image_query': '', 'scene_kind': '', 'generate_prompt': ''},
            {'style': 'illustration', 'title': 'אידוי', 'subtitle': '', 'narration': 'השמש מחממת את הים.', 'values': [], 'labels': [], 'unit': '', 'items': [], 'image_query': '', 'scene_kind': 'sea', 'generate_prompt': 'sun over sea'},
            {'style': 'infographic', 'title': 'מים בעולם', 'subtitle': '', 'narration': 'רוב המים מלוחים.', 'values': [97, 3], 'labels': ['מלוחים', 'מתוקים'], 'unit': '%', 'items': [], 'image_query': '', 'scene_kind': '', 'generate_prompt': ''},
            {'style': 'kenburns', 'title': 'גשם', 'subtitle': '', 'narration': 'הגשם יורד.', 'values': [], 'labels': [], 'unit': '', 'items': [], 'image_query': 'rain clouds', 'scene_kind': '', 'generate_prompt': ''}]}
        s, _ = pa.parse('סרטון הסבר על מחזור המים, 30 שניות')
        with patch.object(llm, 'available', return_value=True), patch.object(llm, 'storyboard', return_value=board):
            proj, plan = pa.build(s, use_llm=True)
        self.assertEqual(plan['script_source'], 'ai'); self.assertEqual(proj['audio']['mood'], 'ambient'); self.assertEqual(plan['voice'], 'edge')
        self.assertEqual(proj['scenes'][2]['values'], [97, 3]); self.assertEqual(proj['scenes'][3]['photo_query'], 'rain clouds'); self.assertEqual(proj['scenes'][1]['scene_kind'], 'sea')

class LLMConnector(unittest.TestCase):
    def test_openai_compatible_json(self):
        class R:
            status_code = 200; text = ''
            def raise_for_status(self): pass
            def json(self): return {'choices': [{'message': {'content': '```json\n{"ok": true}\n```'}}]}
        with patch.dict(os.environ, {'GEMINI_API_KEY': 'dummy'}), patch('studio.llm.requests.post', return_value=R()) as post:
            out = llm.complete_json('sys', 'user', provider='gemini', model='gemini-2.5-flash')
        self.assertEqual(out, {'ok': True}); self.assertIn('generativelanguage.googleapis.com', post.call_args[0][0])
        self.assertEqual(post.call_args[1]['headers']['Authorization'], 'Bearer dummy')

    def test_unavailable_without_connection(self):
        with tempfile.TemporaryDirectory() as d, patch.object(connections, 'CONN', Path(d) / 'c.json'):
            self.assertEqual(llm.active(), (None, None))
            with self.assertRaises(llm.LLMUnavailable): llm.complete_json('a', 'b')

class ConnectionStore(unittest.TestCase):
    def test_secret_saved_privately_and_never_listed(self):
        with tempfile.TemporaryDirectory() as d, patch.object(connections, 'SECRETS', Path(d) / 's.json'), patch.object(connections, 'CONN', Path(d) / 'c.json'), patch.dict(os.environ, {}, clear=False):
            os.environ.pop('RUNWAY_API_KEY', None)
            connections.set_secret('runway', 'key_abc123')
            self.assertEqual(oct(os.stat(Path(d) / 's.json').st_mode & 0o777), '0o600')
            summ = json.dumps(connections.summary()); self.assertNotIn('key_abc123', summ)
            self.assertTrue(next(x for x in connections.summary()['services'] if x['id'] == 'runway')['routes']['api'])
            with self.assertRaises(ValueError): connections.set_secret('runway', 'bad key with spaces')
            connections.remove_secret('runway'); self.assertNotIn('RUNWAY_API_KEY', os.environ)

@unittest.skipUnless(glob.glob('/opt/pw-browsers/chromium-*/chrome-linux*/chrome') or os.getenv('MV_CHROMIUM'), 'needs Chromium')
class AutonomousBrowser(unittest.TestCase):
    def test_connect_check_generate_and_safety(self):
        from studio import browser_agent as ba
        ba.ALLOW_PRIVATE_FOR_TESTS = True; self.addCleanup(setattr, ba, 'ALLOW_PRIVATE_FOR_TESTS', False)   # mock site on 127.0.0.1
        with tempfile.TemporaryDirectory() as d:
            site = Path(d) / 'site'; site.mkdir()
            ff('-f', 'lavfi', '-i', 'testsrc2=s=160x90:r=24:d=1', '-pix_fmt', 'yuv420p', site / 'out.mp4')
            (site / 'login.html').write_text("<button onclick=\"document.cookie='s=1;path=/';\">Log in</button>")
            (site / 'create.html').write_text("<script>if(!document.cookie.includes('s='))document.write('<button>Log in</button>')</script><textarea placeholder='Describe'></textarea>"
                                               "<button id=u onclick='window.up=1'>Upgrade plan</button><button id=g>Generate</button><div id=r></div>"
                                               "<script>window.n=0;g.onclick=()=>{n++;setTimeout(()=>r.innerHTML='<video src=/out.mp4></video>',800)}</script>")
            srv = ThreadingHTTPServer(('127.0.0.1', 0), partial(SimpleHTTPRequestHandler, directory=str(site))); threading.Thread(target=srv.serve_forever, daemon=True).start()
            base = f'http://127.0.0.1:{srv.server_address[1]}'
            svc = {'kind': 'video', 'name': 'Mock', 'env': None, 'site': base + '/create.html', 'login': base + '/login.html', 'create': base + '/create.html', 'domain': '127.0.0.1', 'routes': ['browser']}
            with patch.dict(connections.SERVICES, {'mock': svc}), patch.object(connections, 'CONN', Path(d) / 'c.json'), patch.object(ba, 'PROFILE', Path(d) / 'profile'):
                agent = ba.BrowserAgent()
                try:
                    self.assertFalse(agent.check('mock')['connected'])
                    agent.call(lambda: (lambda pg: (pg.goto(base + '/login.html'), pg.click('text=Log in'), pg.close()))(agent._context().new_page()))
                    self.assertTrue(agent.check('mock')['connected'])
                    r = agent.generate('mock', 'a fox', Path(d) / 'got.mp4', 'video', 30, use_llm=False)
                    self.assertTrue(Path(r['path']).stat().st_size > 1000); self.assertIn('clicked "Generate"', r['log'])
                    self.assertFalse(any('Upgrade' in x for x in r['log']))
                finally:
                    agent.close(); srv.shutdown()

if __name__ == '__main__':
    unittest.main()
