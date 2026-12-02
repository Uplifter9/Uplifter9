"""Pexels search and authorized video import; no arbitrary URL fetching."""
import os, uuid, json
from pathlib import Path
from urllib.parse import urlsplit
import requests
from .core import probe
BASE='https://api.pexels.com/v1/videos'
MAX=100_000_000

def _get(path,params=None):
    key=os.getenv('PEXELS_API_KEY')
    if not key: raise ValueError('Set PEXELS_API_KEY on the server; alternatively search in browser and upload a licensed clip.')
    r=requests.get(BASE+path,params=params,headers={'Authorization':key},timeout=15,allow_redirects=False)
    r.raise_for_status();return r.json()

def summarize(v):
    return {'id':int(v['id']),'url':v.get('url',''),'duration':v.get('duration'),'creator':v.get('user',{}).get('name',''),'creator_url':v.get('user',{}).get('url',''),'provider':'Pexels'}

def search(query,orientation=None):
    if not isinstance(query,str) or not 1<=len(query.strip())<=150:raise ValueError('Enter search terms (1–150 characters)')
    p={'query':query.strip(),'per_page':12}
    if orientation in ('landscape','portrait','square'):p['orientation']=orientation
    return [summarize(v) for v in _get('/search',p).get('videos',[])]

def _cdn(url):
    u=urlsplit(url); return u.scheme=='https' and u.hostname in ('videos.pexels.com','player.vimeo.com','www.pexels.com') and not u.username and not u.password and u.port in (443,None)

def import_video(video_id,folder,max_height=1080):
    if type(video_id) is not int or not 0<video_id<10**12:raise ValueError('Invalid video ID')
    v=_get('/videos/'+str(video_id)); options=[x for x in v.get('video_files',[]) if x.get('file_type')=='video/mp4' and x.get('height') and _cdn(x.get('link',''))]
    if not options:raise ValueError('No supported MP4 source')
    eligible=[x for x in options if min(x.get('width') or x['height'],x['height'])<=max_height]; f=max(eligible,key=lambda x:min(x.get('width') or x['height'],x['height'])) if eligible else min(options,key=lambda x:x['height'])
    folder=Path(folder);folder.mkdir(parents=True,exist_ok=True); uid=uuid.uuid4().hex;dest=folder/uid
    try:
        with requests.get(f['link'],stream=True,timeout=(10,30),allow_redirects=False) as r:
            if r.status_code!=200:raise ValueError('Media source did not return a direct authorized file')
            if int(r.headers.get('Content-Length') or 0)>MAX:raise ValueError('Clip exceeds 100 MB')
            n=0
            with dest.open('wb') as o:
                for b in r.iter_content(65536):
                    n+=len(b)
                    if n>MAX:raise ValueError('Clip exceeds 100 MB')
                    o.write(b)
        if not any(s['codec_type']=='video' for s in probe(dest)['streams']):raise ValueError('Not a video')
        meta=summarize(v);(folder/(uid+'.json')).write_text(json.dumps(meta,ensure_ascii=False));return {'audio_id':uid,**meta}
    except Exception:dest.unlink(missing_ok=True);raise
