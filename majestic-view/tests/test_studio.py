import unittest,tempfile,json
from pathlib import Path
from unittest.mock import patch,Mock
from studio.core import validate,dims,clock
from studio.voice import words_from_alignment,estimated
from studio.media import get_field,public_url,api_fetch,mcp_fetch,browser_fetch
from studio.pipeline import caption_groups
class StudioTests(unittest.TestCase):
    def test_ratio(self): self.assertEqual(dims({'ratio':'9:16','resolution':1080}),(1080,1920))
    def test_validate(self):
        with self.assertRaises(ValueError): validate({'scenes':[{'id':'../bad'}]})
        with self.assertRaises(ValueError): validate({'scenes':[{'id':'a'},{'id':'a'}]})
    def test_alignment(self):
        a={'characters':list('hi ok'),'character_start_times_seconds':[0,.1,.2,.3,.4],'character_end_times_seconds':[.1,.2,.3,.4,.5]}
        self.assertEqual([w['text'] for w in words_from_alignment(a)],['hi','ok'])
        self.assertEqual(caption_groups(estimated('a b',2)),[(0,2,'a b')])
    def test_clock(self): self.assertEqual(clock(3599.9999),'01:00:00,000')
    def test_field(self): self.assertEqual(get_field({'a':[{'b':'ok'}]},'a.0.b'),'ok')
    def test_blocked(self):
        with self.assertRaises(ValueError): public_url('http://localhost/a',['localhost'])
        for f in (api_fetch,mcp_fetch,browser_fetch):
            with self.assertRaises(PermissionError): f({},Path('x'),False)
    def test_api_mock(self):
        with tempfile.TemporaryDirectory() as d,patch('studio.media.request') as req,patch('studio.media.download') as dl:
            req.return_value.json.return_value={'result':{'url':'https://cdn.example.com/a.mp4'}}
            target=Path(d)/'out'; dl.return_value=target
            result=api_fetch({'allowed_hosts':['api.example.com','cdn.example.com'],'endpoint':'https://api.example.com/gen','url_field':'result.url','body':{}},target,True)
            self.assertEqual(result,target); self.assertEqual(dl.call_args.args[0],'https://cdn.example.com/a.mp4')
    def test_mcp_mock(self):
        import base64
        with tempfile.TemporaryDirectory() as d,patch('studio.media.mcp_call',return_value={'content':[{'text':json.dumps({'video':base64.b64encode(b'fixture').decode()})}]}) as call:
            target=Path(d)/'out'; self.assertEqual(mcp_fetch({'json_text_field':'content.0.text','result_field':'video','result_kind':'base64'},target,True).read_bytes(),b'fixture')
if __name__=='__main__': unittest.main()
