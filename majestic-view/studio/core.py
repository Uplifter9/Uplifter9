import hashlib, json, os, pathlib, shutil, subprocess, math, re
from pathlib import Path

def run(args):
    p=subprocess.run([str(a) for a in args],stdout=subprocess.PIPE,stderr=subprocess.PIPE)
    if p.returncode: raise RuntimeError(f'{args[0]} failed: {p.stderr.decode(errors="replace")[-2000:]}')
    return p.stdout

def ff(*args): return run(['ffmpeg','-hide_banner','-loglevel','error','-y',*args])
def probe(p): return json.loads(run(['ffprobe','-v','error','-show_streams','-show_format','-of','json',p]))
def duration(p): return float(probe(p)['format']['duration'])
def digest(p):
    h=hashlib.sha256()
    with open(p,'rb') as f:
        for b in iter(lambda:f.read(1024*1024),b''): h.update(b)
    return h.hexdigest()
def safe_name(s):
    if not re.fullmatch(r'[A-Za-z0-9_-]{1,64}',s): raise ValueError('Invalid identifier')
    return s

def resolve(base,p):
    p=Path(p); return (base/p).resolve() if not p.is_absolute() else p.resolve()

def json_write(p,obj):
    p=Path(p); tmp=p.with_suffix(p.suffix+'.tmp'); tmp.write_text(json.dumps(obj,ensure_ascii=False,indent=2),encoding='utf-8'); tmp.replace(p)

def clock(t):
    ms=round(max(t,0)*1000); h,ms=divmod(ms,3600000); m,ms=divmod(ms,60000); s,ms=divmod(ms,1000); return f'{h:02}:{m:02}:{s:02},{ms:03}'

STYLES=['explainer','cardboard','painted','3d','cinema3d','realistic','music','custom','aurora','kinetic','infographic','listicle','quote','title','kenburns','lyrics','news','timeline','compare','countdown','illustration','process']
def validate(p):
    if not isinstance(p,dict): raise ValueError('Project must be an object')
    if not isinstance(p.get('scenes'),list) or not p['scenes']: raise ValueError('scenes must be a nonempty list')
    if len(p['scenes'])>2000: raise ValueError('Maximum 2000 scenes per project; split longer projects')
    if p.get('ratio','16:9') not in ['16:9','9:16','1:1','4:5']: raise ValueError('Invalid ratio')
    if p.get('resolution',720) not in [360,480,720,1080,1440,2160]: raise ValueError('Invalid resolution (short edge)')
    if p.get('fps',30) not in [24,25,30,60]: raise ValueError('Invalid fps')
    ids=set()
    for i,s in enumerate(p['scenes']):
        sid=safe_name(s.get('id',f's{i+1:03}'))
        if sid in ids: raise ValueError('Duplicate scene id')
        ids.add(sid)
        if s.get('style',p.get('style','explainer')) not in STYLES: raise ValueError('Unknown style')
        d=s.get('duration_seconds',6)
        if not isinstance(d,(int,float)) or not math.isfinite(d) or not 0.25<=d<=300: raise ValueError('Scene duration must be 0.25–300 seconds')
        if not isinstance(s.get('narration',''),str) or len(s.get('narration',''))>12000: raise ValueError('Invalid narration; split text into scenes')
        for k in ['clip_volume','music_volume']:
            if k in s and not 0<=s[k]<=1: raise ValueError(f'{k} must be 0–1')
    return p

def dims(p):
    a,b=map(int,p.get('ratio','16:9').split(':')); r=p.get('resolution',720); return (round(r*a/min(a,b)/2)*2,round(r*b/min(a,b)/2)*2)
