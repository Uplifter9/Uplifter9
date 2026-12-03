"""Regression tests for v4.0.1 fixes: RTL captions, eSpeak NG fallback, WebView export hook."""
import re, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
from studio import voice

ROOT = Path(__file__).resolve().parents[1]


class V41Fixes(unittest.TestCase):
    def test_caption_filter_auto_base_direction(self):
        # libass defaults to LTR base direction; Encoding=-1 enables auto (RTL for Hebrew/Arabic).
        src = (ROOT / 'studio/pipeline.py').read_text(encoding='utf-8')
        self.assertIn('Encoding=-1', src)

    def test_local_voice_accepts_espeak_ng(self):
        calls = []
        def fake_which(name):
            return '/usr/bin/espeak-ng' if name == 'espeak-ng' else None
        def fake_run(args, *a, **k):
            calls.append(args)
            raise RuntimeError('stop after command')
        with tempfile.TemporaryDirectory() as tmp, patch.object(voice.shutil, 'which', fake_which), patch.object(voice, 'run', fake_run):
            with self.assertRaisesRegex(RuntimeError, 'stop after command'):
                voice.synthesize({'narration': 'שלום'}, {'voice': {'provider': 'local', 'language': 'he'}}, Path(tmp), Path(tmp))
        self.assertEqual(calls[0][0], '/usr/bin/espeak-ng')

    def test_free_render_android_export_hook_in_sync(self):
        web = (ROOT / 'app/free.html').read_text(encoding='utf-8')
        android = (ROOT / 'android/app/src/main/assets/free.html').read_text(encoding='utf-8')
        self.assertEqual(web, android)
        self.assertIn('window.MajesticExport', web)
        java = (ROOT / 'android/app/src/main/java/com/majesticview/studio/MainActivity.java').read_text(encoding='utf-8')
        # Bridge only acts on the bundled local page, uses SAF, and is removed before loading a remote server.
        self.assertRegex(java, r'if\s*\(!localPage')
        self.assertIn('ACTION_CREATE_DOCUMENT', java)
        self.assertRegex(java, r'removeJavascriptInterface\("MajesticExport"\);\s*approved\s*=\s*u')


if __name__ == '__main__':
    unittest.main()
