"""v6: prompt agent, video-type catalogue, motion styles, render modes, chapters."""
import json, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
from studio import prompt_agent as pa, formats, motion, longform
from studio.core import ff, probe


class PromptAgent(unittest.TestCase):
    def test_hebrew_prompt_parsing(self):
        s, notes = pa.parse('ריל טיקטוק על 5 טיפים לשינה, 30 שניות, רק קוד')
        self.assertEqual((s['format'], s['ratio'], s['mode'], s['seconds']), ('reel', '9:16', 'code', 30))
        self.assertTrue(any('זוהה' in n for n in notes))

    def test_durations(self):
        for text, sec in [('דקה וחצי', 90), ('חצי שעה', 1800), ('3 דקות', 180), ('שלוש דקות', 180), ('שעתיים', 7200), ('45 שניות', 45), ('2 minutes', 120)]:
            self.assertEqual(pa.parse_duration(text)[0], sec, text)

    def test_duration_not_read_from_script(self):
        s, _ = pa.parse('פרסומת למאפייה\nתסריט: לחם טרי. משלוח תוך 40 דקות.')
        self.assertLess(s['seconds'], 60); self.assertEqual(len(s['script']), 2)

    def test_format_detection_earliest(self):
        self.assertEqual(pa.detect_format('שיעור על צילום עם מוזיקה')[0], 'course')
        self.assertEqual(pa.detect_format('קליפ לשיר שלי')[0], 'music')

    def test_modes_and_provider(self):
        s, _ = pa.parse('דוקומנטרי משולב עם Veo דרך MCP'); self.assertEqual((s['mode'], s['video_provider'], s['route']), ('hybrid', 'veo', 'mcp'))
        s, _ = pa.parse('פרסומת גנרטיבי בלבד עם Kling'); self.assertEqual((s['mode'], s['video_provider']), ('generative', 'kling'))
        s, _ = pa.parse('סרטון עם Runway'); self.assertEqual(s['mode'], 'hybrid')

    def test_outline_is_flagged_not_invented(self):
        s, _ = pa.parse('סרטון הסבר על פוטוסינתזה, דקה'); proj, plan = pa.build(s)
        self.assertEqual(plan['script_source'], 'outline'); self.assertTrue(plan['warnings'])
        self.assertTrue(all(sc['style'] in __import__('studio.core', fromlist=['STYLES']).STYLES for sc in proj['scenes']))

    def test_long_form_chapters(self):
        s, _ = pa.parse('דוקומנטרי של 20 דקות על תולדות המחשב'); proj, plan = pa.build(s)
        self.assertTrue(plan['long_form']); self.assertEqual(plan['chapters'], 4)
        self.assertEqual(sorted({sc['chapter'] for sc in proj['scenes']}), [1, 2, 3, 4])
        self.assertTrue(any(sc['id'].startswith('c') and sc['style'] == 'title' for sc in proj['scenes']))

    def test_generative_blocked_without_route_and_consent(self):
        s, _ = pa.parse('פרסומת גנרטיבי בלבד עם Kling\nתסריט: לחם טרי. מאפים חמים.'); proj, plan = pa.build(s, {})
        self.assertFalse(plan['can_render']); self.assertEqual(plan['generative_scenes'], len(proj['scenes']))

    def test_hybrid_keeps_data_scenes_in_code(self):
        s, _ = pa.parse('סרטון נתונים משולב עם Veo\nתסריט: מכירות: 10, 20, 30. עלייה של 50%. סיכום השנה. תודה.')
        proj, plan = pa.build(s, {})
        for sc in proj['scenes']:
            if sc['style'] == 'infographic': self.assertNotIn('generate', sc)

    def test_script_numbers_become_chart(self):
        s, _ = pa.parse('סרטון נתונים\nתסריט: פתיחה. מכירות לפי שנה: 10, 20, 35, 50. סיום.')
        proj, _ = pa.build(s); charts = [sc for sc in proj['scenes'] if sc['style'] == 'infographic']
        self.assertTrue(charts); self.assertEqual(charts[0]['values'], [10, 20, 35, 50])

    def test_catalogue(self):
        c = formats.public_catalog(); self.assertGreaterEqual(len(c['formats']), 18); self.assertEqual({m['id'] for m in c['modes']}, {'code', 'hybrid', 'generative'})


class MotionStyles(unittest.TestCase):
    def test_every_style_draws_rtl_and_ltr(self):
        for style in motion.MOTION_STYLES:
            for title in ('כותרת בעברית 2026', 'English title'):
                sc = {'style': style, 'title': title, 'subtitle': 'משנה', 'narration': title + ' עם עוד מילים.', 'values': [1, 3, 2], 'labels': ['א', 'ב', 'ג'],
                      'items': ['2019 התחלה', '2024 סיום'], 'left': ['a'], 'right': ['b'], 'number': 3, 'duration_seconds': 3}
                draw = motion.make(style, sc, {}, 320, 180)
                for t in (0, 1.5, 2.9):
                    im = draw(t, 3); self.assertEqual(im.size, (320, 180)); self.assertEqual(im.mode, 'RGB')

    def test_portrait_and_square_sizes(self):  # regression: float text boxes at some sizes
        for w, h in ((720, 1280), (1080, 1080), (864, 1080)):
            for style in motion.MOTION_STYLES:
                motion.make(style, {'title': 'פרסומת לבית קפה שכונתי', 'narration': '12 סוגי מאפים.'}, {}, w, h)(1, 3)

    def test_easing_bounds(self):
        for f in (motion.ease_out_cubic, motion.ease_in_out, motion.ease_out_expo):
            self.assertAlmostEqual(f(0), 0, 3); self.assertAlmostEqual(f(1), 1, 3)


class GenerativeAndChapters(unittest.TestCase):
    def test_generative_acquisition_and_fallback(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp); clip = out / 'fake.mp4'
            ff('-f', 'lavfi', '-i', 'testsrc2=s=320x180:r=24:d=2', '-pix_fmt', 'yuv420p', clip)
            proj = {'title': 't', 'ratio': '16:9', 'scenes': [{'id': 's1', 'duration_seconds': 2, 'generate': {'provider': 'veo', 'prompt': 'p'}},
                                                             {'id': 's2', 'duration_seconds': 2, 'generate': {'provider': 'veo', 'prompt': 'q'}}]}
            calls = []
            def fake(config, provider, route, values, target, approved):
                calls.append(values['prompt'])
                if values['prompt'] == 'q': raise ValueError('provider down')
                return clip
            with patch('studio.majestic.provider_media', fake):
                rep = longform.acquire_generative(proj, out, {}, 'mcp', True, log=lambda *a: None)
            self.assertEqual([r['state'] for r in rep], ['generated', 'fallback_code']); self.assertEqual(calls, ['p', 'q'])  # no retry
            self.assertIn('clip', proj['scenes'][0]); self.assertNotIn('clip', proj['scenes'][1])

    def test_chaptered_render_joins_and_merges_captions(self):
        with tempfile.TemporaryDirectory() as tmp:
            proj = {'title': 'ch', 'ratio': '16:9', 'resolution': 360, 'fps': 24, 'voice': {'provider': 'none'}, 'captions': True, 'scenes': [
                {'id': 'a', 'style': 'aurora', 'title': 'פרק א', 'duration_seconds': 1, 'chapter': 1, 'caption_text': 'שלום'},
                {'id': 'b', 'style': 'kinetic', 'narration': 'שתי מילים', 'duration_seconds': 1, 'chapter': 2, 'caption_text': 'עולם'}]}
            rep = longform.render_project(proj, tmp, workers=2)
            self.assertEqual(rep['chapters'], 2); self.assertTrue(rep['qa']['duration_ok'])
            self.assertAlmostEqual(float(probe(Path(tmp) / 'final.mp4')['format']['duration']), 2.0, delta=0.2)
            self.assertEqual((Path(tmp) / 'captions.srt').read_text(encoding='utf-8').count('-->'), 2)


if __name__ == '__main__':
    unittest.main()
