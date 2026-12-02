import tempfile,unittest,json
from pathlib import Path
from unittest.mock import patch
from studio.core import ff,probe
from studio import clip_import,stock

class ClipImportTests(unittest.TestCase):
 def test_clip_mapping(self):
  with tempfile.TemporaryDirectory() as tmp:
   folder=Path(tmp);uid='a'*32
   ff('-f','lavfi','-i','color=c=red:s=320x180:r=24:d=1','-c:v','libx264','-f','mp4',folder/uid)
   items=[{'id':uid,'scene':2,'start':.2,'fit':'contain','volume':.5}]
   clip_import.validate_clips(items,folder)
   p={'scenes':[{},{}]};clip_import.apply_clips(p,items,folder)
   self.assertEqual(p['scenes'][1]['clip'],str(folder/uid));self.assertEqual(p['scenes'][1]['clip_start'],.2)
   self.assertEqual(p['scenes'][1]['source_provenance']['provider'],'user upload')
   with self.assertRaises(ValueError):clip_import.validate_clips(items+items,folder)
   with self.assertRaises(ValueError):clip_import.apply_clips({'scenes':[{}]},items,folder)
 def test_stock_search_mock(self):
  with patch.object(stock,'_get',return_value={'videos':[{'id':123,'url':'https://www.pexels.com/video/example/','user':{'name':'Example'},'duration':6}]}):
   self.assertEqual(stock.search('ocean')[0]['creator'],'Example')
  self.assertFalse(stock._cdn('https://127.0.0.1/clip.mp4'));self.assertFalse(stock._cdn('https://videos.pexels.com.evil.test/clip.mp4'));self.assertTrue(stock._cdn('https://videos.pexels.com/a.mp4'))
