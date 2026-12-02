import tempfile, unittest
from pathlib import Path
from PIL import Image
from studio.extensions import visual_features,compose_visual,media_music,avatar_local,voice_mix,readiness
from studio.core import duration,probe
class Extensions(unittest.TestCase):
 def test_local_pipeline(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d); im=p/'input.png';Image.new('RGB',(320,180),'#4455aa').save(im)
   f=visual_features(im); self.assertTrue(65<=f['bpm']<=160)
   media_music(im,p,3);self.assertAlmostEqual(duration(p/'final.mp4'),3,places=1)
   voice_mix(p/'soundtrack.wav',p/'soundtrack.wav',p/'mix.wav');self.assertAlmostEqual(duration(p/'mix.wav'),3,places=1)
   a=p/'avatar';a.mkdir();avatar_local(p/'mix.wav',a);self.assertTrue(any(s['codec_type']=='video' for s in probe(a/'final.mp4')['streams']))
 def test_readiness(self):self.assertIn('demucs_installed',readiness())
