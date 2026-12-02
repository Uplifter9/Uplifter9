import unittest,tempfile, pathlib, numpy as np
from studio.audio_lab import *
from studio.quality import plan
from studio.balances import balances,balance_one
from unittest.mock import patch
class AudioTests(unittest.TestCase):
 def test_audio(self):
  with tempfile.TemporaryDirectory() as d:
   d=pathlib.Path(d); sr=24000;t=np.arange(sr)/sr
   write_wav(d/'a.wav',.2*np.sin(2*np.pi*440*t));write_wav(d/'b.wav',.1*np.sin(2*np.pi*220*t));combine([d/'a.wav',d/'b.wav'],[1,.5],d/'mix.wav');self.assertAlmostEqual(duration(d/'mix.wav'),1,places=2)
   midi_from_audio(d/'a.wav',d/'n.mid');self.assertGreater(info_midi(d/'n.mid')['tracks'][0]['notes'],0)
   import pretty_midi as pm
   self.assertEqual(pm.PrettyMIDI(str(d/'n.mid')).instruments[0].notes[0].pitch,69)
   edit_midi(d/'n.mid',d/'edit.mid',12,1.5,40);m=pm.PrettyMIDI(str(d/'edit.mid'));self.assertEqual(m.instruments[0].notes[0].pitch,81);self.assertEqual(m.instruments[0].program,40);midi_audio(d/'edit.mid',d/'s.wav');self.assertGreater(duration(d/'s.wav'),.3)
 def test_quality(self):
  p=plan(100,5,25,3);self.assertEqual(p['generated'],3);self.assertEqual(p['code'],17);self.assertIsNone(p['estimated_credits'])
 def test_balance(self):
  self.assertEqual(balance_one('test',{})['state'],'unavailable')
  with patch('studio.balances.request') as r:
   r.return_value.json.return_value={'used':10,'limit':50};v=balance_one('test',{'enabled':True,'endpoint':'https://example.com','allowed_hosts':['example.com'],'used_field':'used','limit_field':'limit'});self.assertEqual(v['remaining'],40);self.assertEqual(v['state'],'live')
