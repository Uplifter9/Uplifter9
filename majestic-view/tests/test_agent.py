import unittest,os
from unittest.mock import patch
from studio import agent
class AgentTests(unittest.TestCase):
    def test_local(self):
        p,d=agent.plan({}, {'mode':'music','source':'local'},'production');self.assertEqual(d[0]['route'],'code')
    def test_requires_permission(self):
        with self.assertRaises(PermissionError):agent.plan({}, {'mode':'music','source':'suno'},'production')
    def test_no_fake_ready(self):
        with self.assertRaises(ValueError):agent.choose({},'suno')
    def test_priority(self):
        config={'suno':{'mcp':{'enabled':True,'type':'mcp','command':'trusted','tool':'create','result_field':'content.0.text'},'browser':{'enabled':True,'type':'browser','page_url':'https://suno.com','allowed_hosts':['suno.com'],'steps':[{'action':'click','selector':'button'}],'download_selector':'#download'}}}
        with patch('studio.agent.installed',return_value=True):
            self.assertEqual(agent.choose(config,'suno'),'mcp');config['suno']['mcp']['enabled']=False;self.assertEqual(agent.choose(config,'suno'),'browser')
    def test_credential_gate(self):
        with patch.dict(os.environ,{'ELEVENLABS_API_KEY':'dummy','ELEVENLABS_VOICE_ID':'dummy'}):self.assertEqual(agent.choose({},'elevenlabs'),'api')
    def test_kind_validation(self):
        with self.assertRaises(ValueError):agent.plan({}, {'provider':'suno','kind':'speech','authorized':True},'asset')
    def test_explicit_route(self):
        with self.assertRaises(ValueError):agent.choose({},'meta','browser')
