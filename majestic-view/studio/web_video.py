"""Public video references and opt-in, platform-permitted downloads.
No browser cookies, passwords, playlists, private content, DRM or geo bypass.
"""
import re, json, sys, shutil, subprocess, importlib.util, tempfile, os
from pathlib import Path
from urllib.parse import urlsplit, parse_qs
import requests
from .core import probe
MAX=100_000_000
HOSTS={ 'youtube.com':'youtube','www.youtube.com':'youtube','m.youtube.com':'youtube','youtu.be':'youtube','vimeo.com':'vimeo','www.vimeo.com':'vimeo','player.vimeo.com':'vimeo','www.tiktok.com':'tiktok','tiktok.com':'tiktok','www.instagram.com':'instagram','instagram.com':'instagram','www.facebook.com':'facebook','facebook.com':'facebook','www.reddit.com':'reddit','reddit.com':'reddit','x.com':'x','twitter.com':'x','www.dailymotion.com':'dailymotion','dailymotion.com':'dailymotion','dai.ly':'dailymotion'}

def identify(url):
    if not isinstance(url,str) or len(url)>2048: raise ValueError('כתובת סרטון לא תקינה')
    u=urlsplit(url)
    if u.scheme!='https' or u.username or u.password or u.port not in (None,443) or u.hostname not in HOSTS: raise ValueError('השתמשו בעמוד סרטון ציבורי נתמך (לא עמוד התחברות, פרוקסי או כתובת פרטית)')
    p=HOSTS[u.hostname]; path=u.path; video_id=None
    if p=='youtube':
        video_id=(path.strip('/') if u.hostname=='youtu.be' else parse_qs(u.query).get('v',[''])[0] if path=='/watch' else path.split('/')[2] if re.fullmatch(r'/(shorts|live|embed)/[\w-]{11}/?',path) else '')
        if not re.fullmatch(r'[A-Za-z0-9_-]{11}',video_id):raise ValueError('השתמשו בסרטון YouTube בודד, לא רשימת השמעה או ערוץ')
        url='https://www.youtube.com/watch?v='+video_id
    elif p=='vimeo':
        m=re.fullmatch(r'/(?:video/)?(\d{1,15})/?',path)
        if not m:raise ValueError('השתמשו בסרטון Vimeo ציבורי בודד')
        video_id=m[1];url='https://vimeo.com/'+video_id
    elif p=='facebook' and path=='/watch' and re.fullmatch(r'\d{1,25}',parse_qs(u.query).get('v',[''])[0]):
        video_id=parse_qs(u.query)['v'][0];url='https://www.facebook.com/watch/?v='+video_id
    elif not path or path=='/' or re.search(r'/(login|signin|account|redirect|settings)(/|$)',path,re.I):raise ValueError('השתמשו בסרטון ציבורי בודד')
    else: url='https://'+u.hostname+path # strip tracking and arbitrary query parameters
    return {'provider':p,'url':url,'video_id':video_id}

def inspect(url):
    result=identify(url);p=result['provider']; endpoint={'youtube':'https://www.youtube.com/oembed','vimeo':'https://vimeo.com/api/oembed.json','tiktok':'https://www.tiktok.com/oembed','dailymotion':'https://www.dailymotion.com/services/oembed'}.get(p)
    result.update(metadata_verified=False,download_available=bool(shutil.which('yt-dlp') or importlib.util.find_spec('yt_dlp')),title='',author='')
    if not endpoint:return {**result,'detail':'הפניה בלבד; אין ספק מטא-דאטה לפלטפורמה זו.'}
    try:
        with requests.get(endpoint,params={'url':result['url'],'format':'json'},timeout=(5,10),allow_redirects=False,stream=True) as r:
            r.raise_for_status(); raw=bytearray()
            for chunk in r.iter_content(4096):
                raw.extend(chunk)
                if len(raw)>262144:raise ValueError('Oversized metadata response')
            data=json.loads(raw)
        if not isinstance(data,dict) or not data.get('title'):raise ValueError('No public title')
        result.update(metadata_verified=True,title=str(data['title'])[:300],author=str(data.get('author_name',''))[:150],detail='מטא-דאטה ציבורית בלבד; תוכן הסרטון לא נותח.')
    except Exception:result['detail']='מטא-דאטה ציבורית לא זמינה; ההפניה נשמרה.'
    return result

def download(url,destination,authorized=False,audio=False):
    """audio=True keeps only the sound (song / effect / narration) as AAC in an .m4a container."""
    if authorized is not True:raise PermissionError('אשרו שהפלטפורמה מתירה הורדה ושיש לכם זכויות שימוש')
    info=identify(url);dest=Path(destination)
    # Only known extractors; no generic webpage extraction, cookies or credentials.
    cli=[shutil.which('yt-dlp')] if shutil.which('yt-dlp') else [sys.executable,'-m','yt_dlp'] if importlib.util.find_spec('yt_dlp') else None
    if not cli:raise RuntimeError('רכיב ההורדה חסר: הריצו python -m pip install -U yt-dlp במחשב הסטודיו')
    with tempfile.TemporaryDirectory(prefix='mv-web-video-') as td:
        tmp=Path(td);out=tmp/'clip.%(ext)s'
        extractor={'youtube':'Youtube','vimeo':'Vimeo','tiktok':'TikTok','instagram':'Instagram','facebook':'Facebook','reddit':'Reddit','x':'Twitter','dailymotion':'Dailymotion'}[info['provider']]
        cmd=cli+['--use-extractors',extractor,'--ignore-config','--no-playlist','--no-cookies','--no-cache-dir','--no-geo-bypass','--no-progress','--no-warnings','--no-overwrites','--socket-timeout','15','--retries','0','--fragment-retries','0','--max-filesize','95M','--match-filter','!is_live & duration <= 1800','-f','b[height<=720][ext=mp4]/b[height<=720]','-o',str(out),'--',info['url']]
        try:r=subprocess.run(cmd,cwd=td,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=180,check=False)
        except subprocess.TimeoutExpired:raise RuntimeError('ההורדה חרגה מהזמן; אין ניסיון חוזר אוטומטי')
        files=[x for x in tmp.glob('clip.*') if x.is_file() and not x.name.endswith(('.part','.ytdl'))]
        if r.returncode or len(files)!=1:raise RuntimeError('לא התקבל סרטון שמותר להוריד. השתמשו בייצוא של הפלטפורמה או צרפו קובץ משלכם.')
        f=files[0]
        if not 0<f.stat().st_size<=MAX:raise ValueError('הסרטון גדול מ-100MB')
        if not any(s.get('codec_type')=='video' for s in probe(f)['streams']):raise ValueError('המקור אינו סרטון')
        # Normalize container and codecs for Android / browser. Bound output file size as well.
        if audio:
            try:
                subprocess.run(['ffmpeg','-nostdin','-v','error','-y','-i',str(f),'-map','0:a:0','-vn','-c:a','aac','-b:a','192k','-movflags','+faststart','-f','mp4','-fs',str(MAX),str(dest)],check=True,timeout=180)
                if not 0<dest.stat().st_size<MAX or not any(s.get('codec_type')=='audio' for s in probe(dest)['streams']):raise ValueError('אין פס קול בסרטון')
            except subprocess.CalledProcessError:dest.unlink(missing_ok=True);raise ValueError('אין פס קול בסרטון')
            except Exception:dest.unlink(missing_ok=True);raise
            return {**info,'usage_rights_confirmed':True,'bytes':dest.stat().st_size,'kind':'audio'}
        try:
            subprocess.run(['ffmpeg','-nostdin','-v','error','-y','-i',str(f),'-map','0:v:0','-map','0:a:0?','-c:v','libx264','-preset','fast','-crf','23','-pix_fmt','yuv420p','-c:a','aac','-movflags','+faststart','-fs',str(MAX),str(dest)],check=True,timeout=180)
            if not 0<dest.stat().st_size<MAX or not any(s.get('codec_type')=='video' for s in probe(dest)['streams']):raise ValueError('Output too large or invalid')
        except Exception:dest.unlink(missing_ok=True);raise
    return {**info,'usage_rights_confirmed':True,'bytes':dest.stat().st_size}
