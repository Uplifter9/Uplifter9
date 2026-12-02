"""Map validated user media to explicit project scenes, with provenance."""
import re,json,math
from pathlib import Path
from .core import probe,duration

def validate_clips(items,folder):
    if not isinstance(items,list) or len(items)>100:raise ValueError('Up to 100 imported clips')
    seen=set()
    for x in items:
        uid=x.get('id','');scene=x.get('scene');start=x.get('start',0);volume=x.get('volume',0)
        if not re.fullmatch('[a-f0-9]{32}',uid) or not (folder/uid).is_file():raise ValueError('Invalid clip upload')
        if type(scene) is not int or not 1<=scene<=2000 or scene in seen:raise ValueError('Choose a unique scene number (1–2000)')
        if not isinstance(start,(int,float)) or not math.isfinite(start) or start<0:raise ValueError('Invalid trim start')
        if not isinstance(volume,(int,float)) or not 0<=volume<=1:raise ValueError('Invalid clip volume')
        if x.get('fit','cover') not in ('cover','contain'):raise ValueError('Invalid fit')
        seen.add(scene)
        if not any(s['codec_type']=='video' for s in probe(folder/uid)['streams']) or start>=duration(folder/uid):raise ValueError('Clip start must be within video')
    return items

def apply_clips(project,items,folder):
    for x in items:
        if x['scene']>len(project['scenes']):raise ValueError(f"Scene {x['scene']} does not exist; project has {len(project['scenes'])} scenes")
        uid=x['id'];s=project['scenes'][x['scene']-1];s.pop('media',None);s.pop('image',None)
        s.update(clip=str((folder/uid).resolve()),clip_start=x.get('start',0),clip_fit=x.get('fit','cover'),clip_volume=x.get('volume',0))
        meta=folder/(uid+'.json');s['source_provenance']=json.loads(meta.read_text()) if meta.is_file() else {'provider':'user upload','upload_id':uid}
    return project
