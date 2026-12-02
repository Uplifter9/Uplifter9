"""Optional authenticated localhost API for pre-reviewed projects only; not a public web service."""
import json, os, sys, secrets, subprocess
from pathlib import Path
from http.server import BaseHTTPRequestHandler,HTTPServer
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from studio.core import safe_name
from studio.pipeline import make_plan
ROOT=Path(os.environ.get('STUDIO_WORKSPACE','./workspace')).resolve(); TOKEN=os.environ.get('STUDIO_API_TOKEN'); ROOT.mkdir(parents=True,exist_ok=True)
if not TOKEN or len(TOKEN)<24: raise SystemExit('Set STUDIO_API_TOKEN to a random secret of at least 24 characters')
class Handler(BaseHTTPRequestHandler):
    def send_json(self,status,data):
        b=json.dumps(data,ensure_ascii=False).encode(); self.send_response(status); self.send_header('Content-Type','application/json'); self.send_header('Content-Length',str(len(b))); self.end_headers(); self.wfile.write(b)
    def do_POST(self):
        if not secrets.compare_digest(self.headers.get('Authorization',''),'Bearer '+TOKEN): return self.send_json(401,{'error':'Unauthorized'})
        try:
            n=int(self.headers.get('Content-Length','0')); assert 0<n<100_000
            d=json.loads(self.rfile.read(n)); name=safe_name(d['project']); path=(ROOT/(name+'.json')).resolve(); assert path.is_relative_to(ROOT)
            p=json.loads(path.read_text(encoding='utf-8'))
            if self.path=='/plan': return self.send_json(200,make_plan(p))
            if self.path!='/render': return self.send_json(404,{'error':'Not found'})
            # Trusted-local reviewed manifests only; network acquisition via CLI first.
            for s in [p]+p['scenes']:
                if s.get('media') or s.get('voice',{}).get('align')=='whisper': raise ValueError('External acquisition/alignment disabled in HTTP mode')
                for k in ['clip','image','voice_file','music','word_timestamps']:
                    if s.get(k) and not (path.parent/s[k]).resolve().is_relative_to(ROOT): raise ValueError('Asset outside workspace')
            out=(ROOT/(name+'-output')).resolve(); assert out.is_relative_to(ROOT)
            from studio.pipeline import render
            f=render(path,out,False); return self.send_json(200,{'file':str(f),'report':json.loads((out/'report.json').read_text())})
        except Exception as e: self.send_json(400,{'error':str(e)[:500]})
if __name__=='__main__': HTTPServer(('127.0.0.1',8765),Handler).serve_forever()
