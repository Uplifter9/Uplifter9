"""Majestic View orchestration, music master clock and authorized provider routes."""
import json, math, re, copy, shutil
from pathlib import Path
from .core import duration,json_write,ff,probe
from .media import acquire

def creative(topic,genre='uplifting psychedelic trance',lyrics=''):
    title=' '.join(topic.strip().split()[:8]) or 'Beyond the Horizon'
    return {'title':title,'artist':'Majestic View','style':genre+', driving electronic drums, evolving melodic hook, cinematic transitions, expressive vocal','lyrics':lyrics,'concept':topic,'note':'Lyrics are supplied by the user/host model; empty lyrics request instrumental or provider-generated lyrics. No claim of generated lyrics.'}

def fill_template(x,values):
    if isinstance(x,dict): return {k:fill_template(v,values) for k,v in x.items()}
    if isinstance(x,list): return [fill_template(v,values) for v in x]
    if isinstance(x,str):
        return re.sub(r'\$\{(prompt|title|lyrics|style|duration|ratio)\}',lambda m:str(values.get(m.group(1),'')),x)
    return x

def provider_media(config,provider,route,values,target,approved=False):
    if not approved: raise PermissionError('External generation requires explicit credit authorization')
    spec=copy.deepcopy(config.get(provider,{}).get(route,{}))
    if not spec or not spec.pop('enabled',False): raise ValueError(f'{provider}/{route} not configured; use authorized host or import file')
    spec=fill_template(spec,values); spec['provider']=provider
    return acquire(spec,target,Path(target).parent,True)

def music_project(audio,out,ratio='9:16',resolution=480,fps=24,shot=5,style='cinema3d',title='Majestic View',media=None):
    audio=Path(audio).resolve(); d=duration(audio); assert 0<d<=7200,'Music duration outside supported range'; out=Path(out);out.mkdir(parents=True,exist_ok=True)
    # Detect high-energy moments for hook selection; preserve unbroken source track in master.
    from .sound import envelope
    e=envelope(audio); scenes=[]; frames=round(d*fps); per=max(fps,round(shot*fps)); start=0; i=0
    while start<frames:
        n=min(per,frames-start)
        if n<math.ceil(.25*fps) and scenes: scenes[-1]['duration_seconds']+=n/fps;break
        s={'id':f'shot-{i:04d}','style':style if i%3!=2 or style!='cinema3d' else 'music','title':title if i==0 else '', 'subtitle':'','duration_seconds':n/fps,'audio_offset':start/fps,'seed':73+i,'accent':['#57E7F0','#D083FF','#FFB267'][i%3]}
        if media and i in media: s['clip']=str(Path(media[i]).resolve())
        scenes.append(s); i+=1; start+=n
    p={'title':title,'brand':'MAJESTIC VIEW','ratio':ratio,'resolution':resolution,'fps':fps,'voice':{'provider':'none'},'music':str(audio),'master_audio':str(audio),'captions':False,'scenes':scenes}; path=out/'project.json';json_write(path,p);return path

def export_hook(master,out,seconds=15):
    from .sound import envelope
    d=duration(master); seconds=min(d,seconds); e=envelope(master); starts=range(max(1,int(d-seconds)+1)); best=max(starts,key=lambda t:sum(e(t+i*.2) for i in range(max(1,int(seconds*5)))))
    ff('-ss',str(best),'-i',master,'-t',str(seconds),'-c:v','libx264','-preset','fast','-crf','20','-threads','2','-c:a','aac','-movflags','+faststart',out);return {'start':best,'duration':seconds,'method':'highest RMS energy, not semantic chorus detection'}
