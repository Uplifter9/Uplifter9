"""Video / sound from a link: YouTube, TikTok, Instagram, Facebook, X, Vimeo, Reddit… and almost any other site.
* yt-dlp (1800+ sites, plus its generic extractor for ordinary pages with a video), always with the user's rights confirmation.
* Sites that show the video only to signed-in users (Instagram, Facebook, some TikTok): the user signs in **themselves**
  in the app's own browser; with their explicit consent ("use my session") only that site's cookies are handed to
  yt-dlp for that one download, in a temp file that is deleted right after. No passwords are ever seen or stored.
* Browser impersonation (curl_cffi) when installed, retries, and a clear reason when a site refuses.
* No DRM / paywall / geo-block circumvention, no private content of other people, no playlists or whole channels.
* A direct link to a media file falls back to studio.research.fetch_media.
"""
import re, json, sys, shutil, subprocess, importlib.util, tempfile, os, time
from pathlib import Path
from urllib.parse import urlsplit, parse_qs
import requests
from .core import probe
MAX=250_000_000
HOSTS={ 'youtube.com':'youtube','www.youtube.com':'youtube','m.youtube.com':'youtube','music.youtube.com':'youtube','youtu.be':'youtube','vimeo.com':'vimeo','www.vimeo.com':'vimeo','player.vimeo.com':'vimeo','www.tiktok.com':'tiktok','tiktok.com':'tiktok','vm.tiktok.com':'tiktok','vt.tiktok.com':'tiktok','m.tiktok.com':'tiktok','www.instagram.com':'instagram','instagram.com':'instagram','www.facebook.com':'facebook','facebook.com':'facebook','m.facebook.com':'facebook','fb.watch':'facebook','web.facebook.com':'facebook','www.reddit.com':'reddit','reddit.com':'reddit','old.reddit.com':'reddit','v.redd.it':'reddit','x.com':'x','twitter.com':'x','mobile.twitter.com':'x','www.dailymotion.com':'dailymotion','dailymotion.com':'dailymotion','dai.ly':'dailymotion','www.threads.net':'threads','threads.net':'threads','www.threads.com':'threads','soundcloud.com':'soundcloud','m.soundcloud.com':'soundcloud','www.twitch.tv':'twitch','clips.twitch.tv':'twitch','www.pinterest.com':'pinterest','pin.it':'pinterest','www.linkedin.com':'linkedin','www.bilibili.com':'bilibili','rumble.com':'rumble','www.snapchat.com':'snapchat','bsky.app':'bluesky'}
LOGIN_HINT={'instagram','facebook','threads','tiktok','x','linkedin','snapchat','pinterest'}

def identify(url):
    if not isinstance(url,str) or len(url)>2048: raise ValueError('כתובת סרטון לא תקינה')
    u=urlsplit(url)
    if u.scheme!='https' or not u.hostname or u.username or u.password or u.port not in (None,443): raise ValueError('השתמשו בקישור https לעמוד או לקובץ (לא כתובת פרטית)')
    h=u.hostname.lower(); path=u.path; video_id=None
    if h not in HOSTS:   # any other site: a public host only, then yt-dlp's own extractors / generic page extractor
        from .research import _public
        _public(url)
        if not path or path=='/' or re.search(r'/(login|signin|sign-in|account|oauth|checkout|settings)(/|$)',path,re.I):raise ValueError('השתמשו בקישור לעמוד של הסרטון / השיר עצמו')
        return {'provider':'web','url':u._replace(fragment='').geturl(),'video_id':None,'host':h}
    p=HOSTS[h]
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
    elif not path or path=='/' or re.search(r'/(login|signin|accounts/login|account|redirect|settings)(/|$)',path,re.I):raise ValueError('השתמשו בקישור לסרטון / פוסט בודד')
    elif p in ('reddit','x','facebook','threads','pinterest','linkedin','bilibili','twitch','soundcloud','tiktok','instagram'): url='https://'+h+path+(('?'+u.query) if p=='facebook' and u.query else '')
    else: url='https://'+h+path # strip tracking and arbitrary query parameters
    return {'provider':p,'url':url,'video_id':video_id,'host':h}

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

def _cli():
    if shutil.which('yt-dlp'):return [shutil.which('yt-dlp')]
    if importlib.util.find_spec('yt_dlp'):return [sys.executable,'-m','yt_dlp']
    return None

def update():
    """Sites change often; a fresh yt-dlp fixes most "it stopped working". Local engine only."""
    r=subprocess.run([sys.executable,'-m','pip','install','-q','-U','yt-dlp','curl_cffi'],capture_output=True,text=True,timeout=600)
    if r.returncode:raise RuntimeError('העדכון נכשל: '+(r.stderr or r.stdout).strip().splitlines()[-1][:200] if (r.stderr or r.stdout).strip() else 'העדכון נכשל')
    v=subprocess.run((_cli() or [sys.executable,'-m','yt_dlp'])+['--version'],capture_output=True,text=True,timeout=60).stdout.strip()
    return {'ok':True,'version':v}

def version():
    c=_cli()
    if not c:return None
    try:return subprocess.run(c+['--version'],capture_output=True,text=True,timeout=30).stdout.strip() or None
    except Exception:return None

def _netscape(cookies,path):
    """Cookies of one site only (from the user's own signed-in app browser), Netscape format for yt-dlp."""
    lines=['# Netscape HTTP Cookie File']
    for c in cookies:
        d=str(c.get('domain',''));
        if not d or '\t' in str(c.get('value','')) or '\n' in str(c.get('value','')):continue
        lines.append('\t'.join([d,'TRUE' if d.startswith('.') else 'FALSE',str(c.get('path','/')),'TRUE' if c.get('secure') else 'FALSE',str(int(c.get('expires') or 0) if (c.get('expires') or 0)>0 else 0),str(c.get('name','')),str(c.get('value',''))]))
    path.write_text('\n'.join(lines)+'\n');os.chmod(path,0o600)

REASONS=[(r'(log ?in|sign ?in|cookies|authentication|private|registered users|age)', 'האתר מציג את זה רק למשתמשים מחוברים. התחברו לאתר בעצמכם בדפדפן של האפליקציה, ואז סמנו "השתמש בהתחברות שלי".'),
         (r'(unsupported url|no video|no media|unable to extract)', 'לא נמצא וידאו או שמע בעמוד הזה. נסו קישור ישיר לפוסט / לסרטון.'),
         (r'(drm|protected)', 'התוכן מוגן ב-DRM — אין הורדה (וגם לא עוקפים).'),
         (r'(geo|not available in your country)', 'התוכן חסום באזור הזה — לא עוקפים חסימה.'),
         (r'(429|too many requests|rate)', 'האתר מגביל כרגע הורדות. נסו שוב בעוד כמה דקות.'),
         (r'(403|forbidden)', 'האתר חסם את ההורדה. עדכנו את רכיב ההורדה ("עדכן רכיב הורדה"), ואם צריך — התחברו בדפדפן של האפליקציה.'),
         (r'(file is larger|max-filesize)', 'הקובץ גדול מ-250MB.'),
         (r'(duration|is_live|live)', 'שידור חי או סרטון ארוך משעה — לא נתמך.')]

def _reason(err):
    low=(err or '').lower()
    for rx,msg in REASONS:
        if re.search(rx,low):return msg
    last=[l for l in (err or '').splitlines() if 'ERROR' in l]
    return 'ההורדה נכשלה'+(': '+re.sub(r'https?://\S+','',last[-1].split('ERROR:',1)[-1]).strip()[:180] if last else '. עדכנו את רכיב ההורדה ונסו שוב.')

def download(url,destination,authorized=False,audio=False,cookies=None):
    """audio=True keeps only the sound (song / effect / narration) as AAC in an .m4a container.
    cookies: optional list of the target site's cookies from the user's own signed-in app browser (only with their consent)."""
    if authorized is not True:raise PermissionError('אשרו שיש לכם זכויות שימוש בתוכן (שלכם, ברישיון, או מותר לשימוש)')
    info=identify(url);dest=Path(destination)
    cli=_cli()
    if not cli:
        if info['provider']=='web':return _direct(info,dest,audio)
        raise RuntimeError('רכיב ההורדה חסר: לחצו "עדכן רכיב הורדה" או הריצו python -m pip install -U yt-dlp')
    with tempfile.TemporaryDirectory(prefix='mv-web-video-') as td:
        tmp=Path(td);out=tmp/'clip.%(ext)s'
        fmt='ba[ext=m4a]/ba/b' if audio else 'b[height<=1080][ext=mp4]/bv*[height<=1080]+ba/b[height<=1080]/b'
        cmd=cli+['--ignore-config','--no-playlist','--no-cache-dir','--no-geo-bypass','--no-progress','--no-overwrites','--socket-timeout','20','--retries','3','--fragment-retries','3','--extractor-retries','2',
                 '--max-filesize','240M','--match-filter','!is_live & (!duration | duration <= 3600)','-f',fmt,'-o',str(out)]
        if importlib.util.find_spec('curl_cffi'):cmd+=['--impersonate','chrome']
        if cookies:
            cf=tmp/'cookies.txt';_netscape(cookies,cf);cmd+=['--cookies',str(cf)]
        else:cmd+=['--no-cookies']
        if not audio:cmd+=['--merge-output-format','mp4']
        cmd+=['--',info['url']]
        try:r=subprocess.run(cmd,cwd=td,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE,text=True,timeout=600,check=False)
        except subprocess.TimeoutExpired:raise RuntimeError('ההורדה חרגה מ-10 דקות')
        files=[x for x in tmp.glob('clip.*') if x.is_file() and not x.name.endswith(('.part','.ytdl'))]
        if r.returncode or len(files)!=1:
            if info['provider']=='web':
                try:return _direct(info,dest,audio)
                except Exception:pass
            raise RuntimeError(_reason(r.stderr)+('' if cookies or info['provider'] not in LOGIN_HINT else ''))
        return _finish(files[0],dest,info,audio)

def _direct(info,dest,audio):
    from .research import fetch_media
    d=dest.parent;r=fetch_media(info['url'],d)
    f=d/r['upload_id']
    if r['kind']=='image':f.unlink(missing_ok=True);raise ValueError('הקישור מוביל לתמונה, לא לווידאו או שמע')
    try:return _finish(f,dest,info,audio)
    finally:f.unlink(missing_ok=True)

def _finish(f,dest,info,audio):
    if not 0<f.stat().st_size<=MAX:raise ValueError('הקובץ גדול מ-250MB')
    streams=probe(f)['streams']
    has_v=any(s.get('codec_type')=='video' and s.get('disposition',{}).get('attached_pic')!=1 for s in streams);has_a=any(s.get('codec_type')=='audio' for s in streams)
    if audio or not has_v:
        if not has_a:raise ValueError('אין פס קול בקובץ')
        try:
            subprocess.run(['ffmpeg','-nostdin','-v','error','-y','-i',str(f),'-map','0:a:0','-vn','-c:a','aac','-b:a','192k','-movflags','+faststart','-f','mp4','-fs',str(MAX),str(dest)],check=True,timeout=300)
            if not 0<dest.stat().st_size<MAX:raise ValueError('הקובץ גדול מדי')
        except subprocess.CalledProcessError:dest.unlink(missing_ok=True);raise ValueError('אין פס קול בקובץ')
        except Exception:dest.unlink(missing_ok=True);raise
        return {**info,'usage_rights_confirmed':True,'bytes':dest.stat().st_size,'kind':'audio'}
    try:   # normalize for Android / browsers, bounded size
        subprocess.run(['ffmpeg','-nostdin','-v','error','-y','-i',str(f),'-map','0:v:0','-map','0:a:0?','-c:v','libx264','-preset','fast','-crf','22','-pix_fmt','yuv420p','-vf','scale=trunc(min(iw\\,1920)/2)*2:-2','-c:a','aac','-movflags','+faststart','-fs',str(MAX),str(dest)],check=True,timeout=900)
        if not 0<dest.stat().st_size<MAX or not any(s.get('codec_type')=='video' for s in probe(dest)['streams']):raise ValueError('Output too large or invalid')
    except Exception:dest.unlink(missing_ok=True);raise
    return {**info,'usage_rights_confirmed':True,'bytes':dest.stat().st_size,'kind':'video'}
