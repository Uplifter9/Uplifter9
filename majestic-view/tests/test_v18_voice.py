"""v18: built-in realistic voice (Chatterbox Multilingual) — chunks, fallback, own-voice consent, narration path, engine endpoint.
The real model needs PyTorch + a ~2GB download; here a stand-in with the same API (from_pretrained / generate / sr) is used."""
import struct, subprocess, sys, tempfile, types, unittest, wave
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from studio import chatterbox_tts as cb, voice  # noqa: E402


class FakeTensor:
    def __init__(self, n, ch=1): self.n, self.ch = n, ch
    def dim(self): return 2
    def unsqueeze(self, _): return self
    def cpu(self): return self


def fake_modules(calls):
    torch = types.ModuleType('torch')
    torch.zeros = lambda c, n: FakeTensor(n)
    torch.cat = lambda xs, dim=1: FakeTensor(sum(x.n for x in xs))
    torch.cuda = types.SimpleNamespace(is_available=lambda: False); torch.backends = types.SimpleNamespace(mps=types.SimpleNamespace(is_available=lambda: False))
    ta = types.ModuleType('torchaudio')
    def save(path, t, sr):
        with wave.open(path, 'wb') as w: w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr); w.writeframes(struct.pack('<' + 'h' * t.n, *([1000, -1000] * (t.n // 2) + [0] * (t.n % 2))))
    ta.save = save
    class Model:
        sr = 24000
        @classmethod
        def from_pretrained(cls, device): calls.append(('load', device)); return cls()
        def generate(self, text, **kw): calls.append(('gen', text, kw)); return FakeTensor(int(self.sr * 0.05 * max(1, len(text.split()))))
    mtl = types.ModuleType('chatterbox.mtl_tts'); mtl.ChatterboxMultilingualTTS = Model
    pkg = types.ModuleType('chatterbox'); pkg.mtl_tts = mtl
    return {'torch': torch, 'torchaudio': ta, 'chatterbox': pkg, 'chatterbox.mtl_tts': mtl}


class Chatterbox(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp()); self.calls = []
        self.p = [mock.patch.dict(sys.modules, fake_modules(self.calls)), mock.patch.object(cb, 'STATE_FILE', self.tmp / 'cb.json'),
                  mock.patch.object(cb, 'installed', lambda: True), mock.patch.object(cb, '_model', None)]
        for x in self.p: x.start()

    def tearDown(self):
        for x in self.p: x.stop()

    def test_chunks_never_cut_words(self):
        text = 'זה משפט ראשון. ' + ' '.join(['מילה'] * 120) + '! וסוף.'
        parts = cb.chunks(text, 120)
        self.assertTrue(all(len(p) <= 121 for p in parts)); self.assertEqual(' '.join(parts).split(), text.split())

    def test_hebrew_narration_uses_builtin_voice(self):
        work = self.tmp / 'w'; work.mkdir()
        scene = {'narration': 'שלום לכולם. היום נלמד על מחזור המים.'}
        target, words, timing, d = voice.synthesize(scene, {'voice': {'provider': 'edge', 'language': 'he'}, 'language': 'he'}, self.tmp, work)
        gens = [c for c in self.calls if c[0] == 'gen']
        self.assertEqual(len(gens), 2); self.assertEqual(gens[0][2]['language_id'], 'he'); self.assertNotIn('audio_prompt_path', gens[0][2])
        self.assertGreater(d, 0); self.assertEqual(timing, 'estimated'); self.assertTrue(words)

    def test_disabled_falls_back_to_free_voice(self):
        cb.save_settings(enabled=False); work = self.tmp / 'w2'; work.mkdir()
        def edge(text, v, project, target):
            subprocess.run(['ffmpeg', '-loglevel', 'error', '-y', '-f', 'lavfi', '-i', 'sine=d=0.5', str(target)], check=True); return []
        with mock.patch('studio.voice.edge_tts_words', side_effect=edge) as e:
            voice.synthesize({'narration': 'שלום'}, {'voice': {'provider': 'edge'}, 'language': 'he'}, self.tmp, work)
        self.assertTrue(e.called); self.assertFalse([c for c in self.calls if c[0] == 'gen'])

    def test_own_voice_needs_consent_and_is_used(self):
        sample = self.tmp / 'me.wav'; subprocess.run(['ffmpeg', '-loglevel', 'error', '-y', '-f', 'lavfi', '-i', 'sine=d=8', str(sample)], check=True)
        with self.assertRaises(PermissionError): cb.set_own_voice(sample, False)
        cb.set_own_voice(sample, True); self.assertEqual(oct((self.tmp / 'own_voice.wav').stat().st_mode & 0o777), '0o600')
        cb.synthesize('בדיקה', 'he', self.tmp / 'o.wav')
        self.assertTrue(any(c[0] == 'gen' and c[2].get('audio_prompt_path', '').endswith('own_voice.wav') for c in self.calls))

    def test_unsupported_language(self):
        with self.assertRaises(ValueError): cb.synthesize('x', 'xx', self.tmp / 'o.wav')


if __name__ == '__main__':
    unittest.main()
