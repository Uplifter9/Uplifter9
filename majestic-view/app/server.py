"""Local single-user app. Bind loopback only. Do not expose to internet."""
import sys, os, json, uuid, threading, subprocess, mimetypes, shutil, re, hashlib
from pathlib import Path
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlsplit, parse_qs
ROOT=Path(__file__).resolve().parents[1]; sys.path.insert(0,str(ROOT))
from studio.core import json_write,probe
from studio.majestic import creative, provider_media, music_project,export_hook
from studio.pipeline import render
from studio.sound import make_music
from studio import audio_lab as lab
from studio.balances import balances
from studio.quality import plan as quality_plan
from studio import extensions as ext
from studio import stock, clip_import, agent, formats, prompt_agent, longform, connections, editor, extras, siwc, cli_agents, private_pairing, web_video, provider_registry
import secrets
from studio.browser_agent import AGENT as BROWSER, installed as browser_installed, has_display
connections.load_into_env()
WORK=Path(os.getenv('MV_WORKSPACE',str(ROOT/'workspace'))).resolve(); WORK.mkdir(parents=True,exist_ok=True)
CONFIG=Path(os.getenv('MV_ROUTES',str(ROOT/'providers/routes.local.json'))); jobs={}; lock=threading.Lock(); gate=threading.Semaphore(1)

def routes():
    """providers/routes.local.json + MCP servers saved from the connections screen."""
    base=json.loads(CONFIG.read_text()) if CONFIG.is_file() else {}
    from studio import connections
    for sid,st in connections.get().get('services',{}).items():
        if st.get('mcp',{}).get('enabled'): base.setdefault(sid,{})['mcp']={**st['mcp'],'type':'mcp'}
    return base
def status(jid,**v):
    with lock:
        next_status={**jobs[jid],**v};json_write(WORK/jid/'status.json',next_status);jobs[jid]=next_status
def apply_hybrid(jid,p,scenes,out,topic):
    from studio.quality import plan
    q=plan(len(scenes),1,p.get('generated_percent',20),p.get('max_generations',1),p.get('video_provider','meta'));status(jid,state='media',progress=35,quality_plan=q)
    for i in q['indices']:
        if i+1 in {c['scene'] for c in p.get('clips',[])}:continue
        scene=scenes[i]; prompt=f"{topic}. Scene {i+1}: {scene.get('title','')}. {p['style']}"
        clip=provider_media(routes(),p.get('video_provider','meta'),p['meta_route'],{'prompt':prompt,'title':topic,'duration':scene['duration_seconds'],'ratio':p['ratio']},out/f'meta-{i}.media',p.get('authorized',False));scene['clip']=str(clip)

def lab_task(jid,p):
    out=WORK/jid
    with gate:
        try:
            status(jid,state='audio',progress=20)
            src=WORK/'uploads'/p['upload_id'] if p.get('upload_id') else None
            action=p['action']; files=[]; info=None
            if action=='split':
                if src is None:src=WORK/p['parent']/p['track']
                result=lab.split(src,out,p.get('model','htdemucs'),os.getenv('MV_DEMUCS_DEVICE','cpu'));files=[Path(x).name for x in result.values()]
            elif action=='mix':
                paths=[WORK/t['job']/t['file'] for t in p['sources']] if p.get('sources') else [WORK/p['parent']/n for n in p['tracks']];lab.combine(paths,p['gains'],out/'mix.wav');files=['mix.wav']
            elif action=='midi':
                if src is None:src=WORK/p['parent']/p['track']
                lab.midi_from_audio(src,out/'notes.mid',p.get('engine','mono'));info=lab.info_midi(out/'notes.mid');files=['notes.mid']
            elif action=='synth':
                if src is None:src=WORK/p['parent']/'notes.mid'
                lab.edit_midi(src,out/'edited.mid',int(p.get('transpose',0)),float(p.get('tempo',1)),p.get('program'),float(p.get('velocity',1)));lab.midi_audio(out/'edited.mid',out/'mix.wav',p.get('synth_engine','local'));info=lab.info_midi(out/'edited.mid');files=['edited.mid','mix.wav']
            status(jid,state='done',progress=100,lab_files=files,midi_info=info)
        except Exception as e:status(jid,state='error',error=str(e)[:500])

def extension_task(jid,p):
    out=WORK/jid
    with gate:
        try:
            status(jid,state='processing',progress=15)
            def source(key): return WORK/'uploads'/p[key]
            action=p['action'];files=[]; info=None
            if action=='soundtrack':
                info=ext.media_music(source('visual_id'),out,p['seconds'],p['provider'],p['route'],routes(),p.get('authorized',False),p.get('text',''));files=['soundtrack.wav','final.mp4','analysis.json']
            elif action in ('speech','music'):
                ext.generate_audio(p['provider'],p['route'],action,p['text'],out,out/'generated.wav',routes(),p.get('authorized',False),p['seconds'],p.get('language','en'));files=['generated.wav']
            elif action=='mix':
                ext.voice_mix(source('audio_id'),source('music_id'),out/'mix.wav',p.get('voice_gain',1),p.get('music_gain',.25));files=['mix.wav']
            elif action=='avatar':
                if p.get('engine')=='musetalk':
                    if p.get('consent') is not True:raise ValueError('Consent required')
                    ext.musetalk(source('visual_id'),source('audio_id'),out)
                else:ext.avatar_local(source('audio_id'),out)
                files=['final.mp4']
            status(jid,state='done',progress=100,lab_files=files,analysis=info,video=f'/files/{jid}/final.mp4' if 'final.mp4' in files else None)
        except Exception as e:status(jid,state='error',error=str(e)[:600])

def prompt_settings(body):
    """Parse a prompt-bar request into agent settings; validate uploads and optional AI Director."""
    if not isinstance(body.get('prompt'),str):raise ValueError('כתבו מה תרצו ליצור')
    o=body.get('overrides') or {}
    if not isinstance(o,dict):raise ValueError('Invalid overrides')
    imgs=[]
    for uid in o.get('images',[])[:200]:
        if not re.fullmatch('[a-f0-9]{32}',str(uid)) or not (WORK/'uploads'/uid).is_file():raise ValueError('תמונה לא תקינה')
        imgs.append(str(WORK/'uploads'/uid))
    o={**o,'images':imgs}
    for k,allowed in (('format',formats.FORMATS),('mode',formats.MODES),('theme',formats.THEMES_HE)):
        if o.get(k) and o[k] not in allowed:raise ValueError('Invalid '+k)
    if o.get('ratio') and o['ratio'] not in ('9:16','16:9','1:1','4:5'):raise ValueError('Invalid ratio')
    if o.get('agent_mode') and o['agent_mode'] not in ('auto','custom'):raise ValueError('Invalid agent_mode')
    if o.get('budget') is not None and (not isinstance(o['budget'],(int,float)) or not 0<=o['budget']<=1e7):raise ValueError('Invalid budget')
    if o.get('seconds') is not None and not ((isinstance(o['seconds'],(int,float)) and 3<=o['seconds']<=4*3600) or (isinstance(o['seconds'],str) and len(o['seconds'])<=40)):raise ValueError('Invalid duration')
    if o.get('platform') is not None and (not isinstance(o['platform'],str) or not re.fullmatch(r'[a-z_]{0,20}',o['platform'])):raise ValueError('Invalid platform')
    if o.get('caption_position') and o['caption_position'] not in ('top','middle','bottom','off'):raise ValueError('Invalid caption_position')
    if o.get('resolution') and int(o['resolution']) not in (360,480,720,1080,2160):raise ValueError('Invalid resolution')
    if o.get('voice') and o['voice'] not in ('none','auto','edge','local','elevenlabs','cartesia'):raise ValueError('Invalid voice')
    if o.get('route') and o['route'] not in ('auto','mcp','browser','api'):raise ValueError('Invalid route')
    if o.get('seconds'):
        sec=prompt_agent.parse_duration(str(o['seconds']))[0]
        if not sec or sec<3:raise ValueError('אורך לא תקין — כתבו למשל 45 שניות, 3 דקות, 1:30:00')
        o['seconds']=sec
    if o.get('music_id'):
        if not re.fullmatch('[a-f0-9]{32}',str(o['music_id'])) or not (WORK/'uploads'/o['music_id']).is_file():raise ValueError('קובץ מוזיקה לא תקין')
        o['music_file']=str(WORK/'uploads'/o['music_id'])
    if o.get('video_provider') and o['video_provider'] not in connections.SERVICES and o['video_provider'] not in formats.VIDEO_PROVIDERS:raise ValueError('Invalid provider')
    if not 0<=int(o.get('max_generations',12))<=500:raise ValueError('Invalid generation cap')
    s,notes=prompt_agent.parse(body['prompt'],o)
    if o.get('director') and not s['script']:
        cfg=routes().get('director',{})
        if not cfg.get('enabled'):raise ValueError('AI Director לא מוגדר (providers/routes.local.json)')
        from studio.director import direct
        d=direct(cfg,'video',s['topic'],s['format'],s['language'],s['seconds'],s['authorized'])
        s['script']=prompt_agent.extract_script('תסריט: '+d['narration']);notes.append('תסריט: נכתב ע״י AI Director')
    return s,notes

def produce(jid,project,s,out,plan=None):
    """Shared by new videos and chat edits: photos -> generative shots -> render -> sound -> extras."""
    log=lambda m:status(jid,stage_note=str(m)[:200])
    status(jid,state='media',progress=12)
    from studio import orchestra, jobctl, credits
    ctl=jobctl.get(jid); budget=credits.Budget(s.get('budget'))
    json_write(out/'plan_project.json',project);json_write(out/'agent_settings.json',{k:v for k,v in s.items() if k not in ('images',)})
    ctl.on_change=lambda st:status(jid,control=st,budget=budget.state())
    status(jid,control=ctl.state,budget=budget.state())
    board=orchestra.Board(orchestra.steps_for(project,s),lambda st:status(jid,steps=st))
    board.on_change([dict(x) for x in board.steps])
    if board.get('photos'):board.set('photos',state='running')
    photo_report=longform.acquire_photos(project,out,log)
    if board.get('photos'):board.set('photos',state='done',detail=f"{sum(1 for r in photo_report if r.get('state')=='photo')} תמונות")
    gen_report=[]
    for sc in project['scenes']:   # older projects: one provider for all scenes
        if sc.get('generate') and not sc['generate'].get('route'):sc['generate']['route']=agent.choose(routes(),sc['generate']['provider'],s.get('route','auto'))
    if any(sc.get('generate') for sc in project['scenes']) or (board.get('music') or {}).get('provider')=='suno':
        status(jid,state='media',progress=15)
        gen_report=orchestra.run(project,out,routes(),s,lambda sc,g,route:longform.generate_scene(sc,g,out,routes(),route,project),board,log,ctl=ctl,budget=budget)
        status(jid,budget=budget.state())
    ctl.checkpoint()
    if board.get('music') and board.get('music')['state']=='pending':board.set('music',state='running')
    if board.get('voice'):board.set('voice',state='running')
    board.set('render',state='running')
    def prog(stage,chapters_done,chapters_total):
        ctl.checkpoint();status(jid,state=stage,progress=20+int(70*chapters_done/max(1,chapters_total)),chapters_done=chapters_done,chapters_total=chapters_total)
    try:rep=longform.render_project(project,out,allow_paid=s.get('authorized') is True,progress=prog)
    except jobctl.Stopped:
        board.set('render',state='stopped');raise
    except Exception:
        board.set('render',state='error');raise
    for k in ('music','voice'):
        if board.get(k) and board.get(k)['state']=='running':board.set(k,state='done')
    board.set('render',state='done')
    rep['generative']=gen_report; rep['photos']=photo_report
    try:extras.thumbnail(out/'final.mp4',out,rep.get('timeline',[]));extras.description(project,rep,out)
    except Exception as e:rep['extras_error']=str(e)[:200]
    json_write(out/'report.json',rep); json_write(out/'agent_settings.json',{k:v for k,v in s.items() if k not in ('images',)})
    status(jid,state='done',progress=100,report=rep,video=f'/files/{jid}/final.mp4?v={int(__import__("time").time())}',captions=f'/files/{jid}/captions.srt',thumbnail=f'/files/{jid}/thumbnail.jpg',plan=plan or jobs[jid].get('plan'))

def job_failed(e):
    from studio import jobctl
    if isinstance(e,jobctl.Stopped):return {'state':'stopped','control':'stopped','error':None,'stage_note':'ההפקה נעצרה. השוטים שכבר נוצרו נשמרו — "המשך" יפיק שוב בלי לשלם עליהם שוב.'}
    return {'state':'error','error':str(e)[:600]}

def run_prompt_job(jid,s):
    out=WORK/jid
    with gate:
        try:
            status(jid,state='planning',progress=4)
            project,plan=prompt_agent.build(s,routes(),use_llm=True,log=lambda m:status(jid,stage_note=m))
            status(jid,state='planning',progress=10,plan=plan)
            produce(jid,project,s,out,plan)
        except Exception as e:status(jid,**job_failed(e))
        finally:
            from studio import jobctl;jobctl.drop(jid)

def run_resume_job(jid):
    """Continue a stopped production: shots already generated are reused from disk (generate_scene caches them)."""
    out=WORK/jid
    with gate:
        try:
            s=json.loads((out/'agent_settings.json').read_text(encoding='utf-8')) if (out/'agent_settings.json').exists() else {}
            project=json.loads((out/'plan_project.json').read_text(encoding='utf-8')) if (out/'plan_project.json').exists() else json.loads((out/'project.json').read_text(encoding='utf-8'))
            produce(jid,project,s,out)
        except Exception as e:status(jid,**job_failed(e))
        finally:
            from studio import jobctl;jobctl.drop(jid)

def run_edit_job(jid,instruction):
    out=WORK/jid
    with gate:
        try:
            project=json.loads((out/'project.json').read_text(encoding='utf-8')); s=json.loads((out/'agent_settings.json').read_text(encoding='utf-8')) if (out/'agent_settings.json').exists() else {}
            reply,changes=editor.edit(project,instruction)
            if not changes:status(jid,state='done',progress=100,reply=reply);return
            n=len(list(out.glob('final_v*.mp4')))+1
            if (out/'final.mp4').exists():shutil.copyfile(out/'final.mp4',out/f'final_v{n}.mp4')
            status(jid,state='planning',progress=6,reply=reply,edits=(jobs[jid].get('edits') or [])+[{'text':instruction,'reply':reply}])
            produce(jid,project,s,out)
            status(jid,reply=reply)
        except Exception as e:status(jid,**job_failed(e))
        finally:
            from studio import jobctl;jobctl.drop(jid)

def run_job(jid,p):
    out=WORK/jid
    with gate:
        try:
            status(jid,state='planning',progress=12)
            topic=p['topic']; mode=p['mode']; style=p['style']; ratio=p['ratio']; r=p['resolution']; audio=None; narration=p.get('narration',''); result=None
            generated=None
            if p.get('director'):
                from studio.director import direct
                generated=direct(routes().get('director',{}),mode,topic,p.get('genre',''),p['language'],p['seconds'],p.get('authorized',False)); topic=generated['title']; narration=generated.get('narration',narration)
            if mode=='music':
                c=creative(topic,p.get('genre','uplifting trance'),p.get('lyrics',''));
                if generated:c.update(generated)
                json_write(out/'creative.json',c);status(jid,state='audio',progress=23,creative=c)
                if p.get('audio_id'): audio=WORK/'uploads'/p['audio_id'];
                elif p.get('source')=='suno': audio=provider_media(routes(),'suno',p['route'],{**c,'prompt':c['concept']},out/'suno.media',p.get('authorized',False))
                else: audio=out/'local_demo.wav';make_music(audio,p['seconds'])
                from studio.core import ff
                ff('-i',audio,'-vn','-c:a','pcm_s16le',out/'song.wav');audio=out/'song.wav'
                path=music_project(audio,out,ratio,r,p.get('fps',24),5,style,topic)
                if p.get('meta_route'):
                    pr=json.loads(path.read_text()); apply_hybrid(jid,p,pr['scenes'],out,topic);json_write(path,pr)
            else:
                lines=[x.strip() for x in re.split(r'(?<=[.!?。！？])\s+|\n+',narration) if x.strip()]; n=max(1, min(600, round(p['seconds']/6))); n=max(n,len(lines)); per=p['seconds']/n; scenes=[]
                for i in range(n):
                    line=lines[i] if i<len(lines) else ''; scenes.append({'id':f'scene-{i:03}','style':style,'title':(topic if i==0 else (line[:120] if line else '')),'narration':line,'duration_seconds':per,'seed':42+i,'caption_text':line if p['voice']=='none' else ''})
                if p.get('meta_route'): apply_hybrid(jid,p,scenes,out,topic)
                pr={'title':topic,'brand':'MAJESTIC VIEW','language':p['language'],'ratio':ratio,'resolution':r,'fps':24,'voice':{'provider':p['voice'],'language':p['language'],'route':p.get('voice_route','api')},'captions':p['captions'],'procedural_music':p['music'],'scenes':scenes};path=out/'project.json';json_write(path,pr)
            pr=json.loads(path.read_text());pr['fps']=p.get('fps',24);clip_import.apply_clips(pr,p.get('clips',[]),WORK/'uploads');json_write(path,pr)
            status(jid,state='rendering',progress=50)
            # Separate process for logs; scene progress read from persisted metadata.
            args=[sys.executable,str(ROOT/'scripts/studio.py'),'render',str(path),'--out',str(out)]
            if p.get('authorized'):args+=['--allow-paid']
            with (out/'render.log').open('w') as log:
                proc=subprocess.Popen(args,stdout=log,stderr=subprocess.STDOUT)
                total=len(json.loads(path.read_text())['scenes']);
                while proc.poll() is None:
                    import time;time.sleep(1);done=len(list((out/'scenes').glob('*/scene.json')));status(jid,progress=50+int(38*min(1,done/total)),scenes_done=done,scenes_total=total)
                if proc.returncode: raise RuntimeError('Render failed; see render.log. '+(out/'render.log').read_text()[-300:])
            status(jid,state='quality',progress=92)
            if mode=='music':
                json_write(out/'hook.json',export_hook(out/'final.mp4',out/'hook.mp4'));json_write(out/'reel.json',export_hook(out/'final.mp4',out/'reel.mp4',50))
            report=json.loads((out/'report.json').read_text());status(jid,state='done',progress=100,report=report,video=f'/files/{jid}/final.mp4',hook=f'/files/{jid}/hook.mp4' if mode=='music' else None,reel=f'/files/{jid}/reel.mp4' if mode=='music' else None,song=f'/files/{jid}/song.wav' if mode=='music' else None)
        except Exception as e: status(jid,state='error',error=str(e)[:600])

def agent_asset_task(jid,p):
    out=WORK/jid
    with gate:
        try:
            status(jid,state='media',progress=20)
            from studio.core import ff
            from studio.extensions import generate_audio
            provider=p['provider'];kind=p.get('kind','video');duration=p.get('seconds',5)
            if kind in ('speech','music') and provider in ('elevenlabs','cartesia','elevenlabs_music','cartesia_music','suno'):
                generate_audio(provider.removesuffix('_music'),p['route'],kind,p['prompt'],out,out/'agent.wav',routes(),True,duration,p.get('language','en'));name='agent.wav'
            else:
                raw=provider_media(routes(),provider,p['route'],{'prompt':p['prompt'],'title':p['prompt'][:80],'duration':duration,'ratio':p.get('ratio','16:9')},out/'asset.media',True)
                streams=probe(raw)['streams'];name='agent.mp4' if any(x['codec_type']=='video' for x in streams) else 'agent.wav'
                if name.endswith('mp4'):ff('-i',raw,'-c:v','libx264','-threads','2','-pix_fmt','yuv420p','-c:a','aac','-movflags','+faststart',out/name)
                else:ff('-i',raw,'-vn','-c:a','pcm_s16le',out/name)
            uid=uuid.uuid4().hex;(WORK/'uploads').mkdir(exist_ok=True);shutil.copyfile(out/name,WORK/'uploads'/uid)
            status(jid,state='done',progress=100,lab_files=[name],upload_id=uid,asset_kind='video' if name.endswith('mp4') else 'audio')
        except Exception as e:status(jid,state='error',error=str(e)[:500]+'; not retried automatically.')

def web_video_task(jid,p):
    try:
        status(jid,state='media',progress=15)
        audio=bool(p.get('audio')); name='agent.m4a' if audio else 'agent.mp4'
        ck=None
        if p.get('use_session'):
            status(jid,state='media',progress=10,detail='לוקח את ההתחברות שלכם מהדפדפן של האפליקציה (רק לאתר הזה)')
            try:ck=BROWSER.cookies_for(p['url'])
            except Exception:ck=None
        prov=web_video.download(p['url'],WORK/jid/name,p.get('authorized'),audio=audio,cookies=ck)
        prov.pop('cookies',None);audio=prov.get('kind')=='audio'
        if audio and name.endswith('.mp4'):(WORK/jid/name).rename(WORK/jid/'agent.m4a');name='agent.m4a'
        json_write(WORK/jid/'report.json',prov)
        uid=uuid.uuid4().hex;(WORK/'uploads').mkdir(exist_ok=True);shutil.copyfile(WORK/jid/name,WORK/'uploads'/uid)
        status(jid,state='done',progress=100,lab_files=[name],upload_id=uid,asset_kind='audio' if audio else 'video',provenance=prov)
    except Exception as e:status(jid,state='error',error=str(e)[:300])

# ---- live browser: short-lived view tickets (so an <img> MJPEG stream / no-cors input can authenticate) ----
LIVE_TICKETS={}; LIVE_LOCK=threading.Lock(); VOICE_LOCK=threading.Lock()
def live_ticket():
    import time as _t
    t=secrets.token_hex(24)
    with LIVE_LOCK:
        now=_t.time()
        for k in [k for k,v in LIVE_TICKETS.items() if v<now]:LIVE_TICKETS.pop(k,None)
        LIVE_TICKETS[t]=now+20*60
    return t
def live_ticket_ok(t):
    import time as _t
    with LIVE_LOCK:return isinstance(t,str) and len(t)==48 and LIVE_TICKETS.get(t,0)>_t.time()
LIVE_SITES=provider_registry.sites()   # one registry for phone, PC and engine (studio/provider_registry.json)

LIVE_TASKS={}   # agent browser tasks (Suno / Kling / Veo …): run in the engine, survive the phone closing, watched in the live pane
def live_task(service,prompt):
    from studio.browser_agent import NeedUser
    spec=connections.SERVICES.get(service) or {}
    if 'browser' not in spec.get('routes',[]):raise ValueError('השירות לא נתמך לעבודה אוטונומית בדפדפן')
    prompt=str(prompt or '').strip()[:2000]
    if not prompt:raise ValueError('חסר פרומפט')
    if any(t['state']=='running' for t in LIVE_TASKS.values()):raise RuntimeError('הסוכן כבר עובד בדפדפן — חכו לסיום')
    kind={'video':'video','image':'image','music':'music'}.get(spec.get('kind'),'video'); tid=uuid.uuid4().hex[:12]
    ext={'video':'.mp4','image':'.png','music':'.mp3'}[kind]; out=WORK/'live-tasks'/(tid+ext)
    t=LIVE_TASKS[tid]={'id':tid,'service':service,'name':spec.get('name',service),'kind':kind,'prompt':prompt,'state':'running','message':'פותח את '+spec.get('name',service),'started':__import__('time').time(),'file':None}
    def run():
        try:
            r=BROWSER.generate(service,prompt,out,kind);f=Path(r['path'])
            t.update(state='done',message='התוצר מוכן',file=f.name,size=f.stat().st_size)
        except NeedUser as e:t.update(state='need_user',message=str(e)[:300])
        except Exception as e:t.update(state='error',message=str(e)[:300])
    threading.Thread(target=run,daemon=True).start()
    while len(LIVE_TASKS)>40:LIVE_TASKS.pop(next(iter(LIVE_TASKS)))
    return t

class Handler(BaseHTTPRequestHandler):
    def send_bytes(self,data,typ='application/json',code=200):
        self.send_response(code);self.send_header('Content-Type',typ);self.send_header('Content-Length',str(len(data)));self.send_header('Cache-Control','no-store');self.end_headers();self.wfile.write(data)
    def j(self,data,code=200):self.send_bytes(json.dumps(data,ensure_ascii=False).encode(),'application/json; charset=utf-8',code)
    def is_loopback_host(self):
        # Local trust needs all three: a loopback Host header, a loopback TCP peer, and no proxy headers
        # (Tailscale Serve / cloud proxies connect from 127.0.0.1 but add X-Forwarded-For / Tailscale-*).
        if self.headers.get('Host','').rsplit(':',1)[0].strip('[]') not in ('localhost','127.0.0.1','::1'):return False
        if self.client_address and self.client_address[0] not in ('127.0.0.1','::1','::ffff:127.0.0.1'):return False
        return not any(k.lower().startswith(('x-forwarded','forwarded','tailscale-','x-real-ip','cf-connecting','x-vercel')) for k in self.headers.keys())
    def paired_proxy(self):
        """בקשה שהגיעה דרך שרת HTTPS פרטי (Tailscale Serve) לשם המארח המוגדר, עם אסימון צימוד חזק."""
        extra=os.getenv('MV_TRUSTED_PROXY_HOST',''); token=os.getenv('MV_REMOTE_TOKEN','')
        return bool(extra) and len(token)>=32 and self.headers.get('Host','').split(':')[0]==extra
    def remote_authorized(self):
        if not self.paired_proxy():return False
        extra=os.getenv('MV_TRUSTED_PROXY_HOST',''); token=os.getenv('MV_REMOTE_TOKEN','')
        origin=self.headers.get('Origin')
        if origin and origin!='https://'+extra:return False
        if secrets.compare_digest(self.headers.get('Authorization',''),'Bearer '+token):return True
        return private_pairing.verify(self.headers.get('Cookie',''),token)
    def local(self):
        host=self.headers.get('Host','')
        if self.is_loopback_host():
            return not self.headers.get('Origin') or self.headers['Origin'] in ('http://'+host,'https://'+host)
        return self.remote_authorized()
    def pairing_page(self,error=''):
        msg=f"<p class=err>{error}</p>" if error else ''
        html=f"""<!doctype html><html lang=he dir=rtl><meta charset=utf-8><meta name=viewport content='width=device-width, initial-scale=1'><title>Majestic View · צימוד</title>
<style>@font-face{{font-family:Rubik;src:url(/fonts/Rubik-Variable.ttf)}}body{{margin:0;min-height:100vh;display:grid;place-items:center;background:radial-gradient(circle at 20% 0,#3b2a7a,#0b0d1a 60%);color:#f4f2ff;font:17px Rubik,system-ui}}
main{{width:min(420px,88vw);padding:28px;border-radius:24px;background:rgba(255,255,255,.06);border:1px solid rgba(255,255,255,.12);backdrop-filter:blur(14px)}}h1{{margin:0 0 6px;font-size:26px}}p{{opacity:.8;line-height:1.5}}
input,button{{box-sizing:border-box;width:100%;padding:14px;margin:8px 0;font:inherit;border-radius:14px;border:1px solid rgba(255,255,255,.18);background:rgba(0,0,0,.3);color:inherit}}button{{background:linear-gradient(90deg,#8b5cf6,#ec4899);border:0;font-weight:700;cursor:pointer}}.err{{color:#fca5a5}}</style>
<main><h1>✦ Majestic View</h1><p>כניסה פרטית למנוע במחשב שלך. הזינו את אסימון הצימוד שהודפס במחשב (הקובץ ‎~/.majestic-view/pairing-token‎).</p>{msg}
<form method=post action=/pair><input name=token type=password required autocomplete=off aria-label='אסימון צימוד' placeholder='אסימון צימוד'><button>התחברות</button></form><p style='font-size:13px'>החיבור נשמר 12 שעות במכשיר הזה בלבד.</p></main></html>"""
        self.send_bytes(html.encode(),'text/html; charset=utf-8',403 if error else 200)
    def live_stream(self,mjpeg,q):
        import time as _t
        quality=max(30,min(85,int(q.get('q',['62'])[0] or 62)));grid=q.get('grid',['0'])[0]=='1'
        frame=(lambda qq:BROWSER.live_grid(qq)) if grid else BROWSER.live_frame
        if not mjpeg:
            f=frame(quality)
            return self.send_bytes(f,'image/jpeg') if f else self.j({'error':'הדפדפן החי לא פתוח'},404)
        self.send_response(200);self.send_header('Content-Type','multipart/x-mixed-replace; boundary=mvframe');self.send_header('Cache-Control','no-store');self.send_header('X-Accel-Buffering','no');self.end_headers()
        last=None;end=_t.time()+30*60;idle=0
        try:
            while _t.time()<end:
                t0=_t.time();f=frame(quality)
                if f and f!=last:
                    self.wfile.write(b'--mvframe\r\nContent-Type: image/jpeg\r\nContent-Length: '+str(len(f)).encode()+b'\r\n\r\n'+f+b'\r\n');self.wfile.flush();last=f;idle=0
                else:idle+=1
                _t.sleep(max(0.04,(0.12 if idle<20 else 0.5)-(_t.time()-t0)))
        except (BrokenPipeError,ConnectionResetError,OSError):pass
    def live_post(self,path,length):
        q=parse_qs(urlsplit(self.path).query)
        if not (self.local() or (path=='/api/live/input' and live_ticket_ok(q.get('t',[''])[0]))):return self.j({'error':'נדרש חיבור מאושר'},403)
        if length>(70_000_000 if path=='/api/live/upload' else 8192):raise ValueError('בקשה גדולה מדי')
        b=json.loads(self.rfile.read(length) or b'{}')
        if path=='/api/live/ticket':return self.j({'ticket':live_ticket(),'expires_in':1200})
        if path=='/api/live/state':return self.j(BROWSER.live_state())
        if path=='/api/live/focus':return self.j(BROWSER.live_focus(int(b.get('i',-1))))
        if path=='/api/live/open':
            url=LIVE_SITES.get(b.get('provider')) or b.get('url')
            if not browser_installed():raise RuntimeError('הדפדפן האוטונומי לא מותקן במנוע: pip install playwright ואז python -m playwright install chromium')
            return self.j(BROWSER.live_open(url,b.get('width',430),b.get('height',860)))
        if path=='/api/live/input':return self.j(BROWSER.live_input(b))
        if path=='/api/live/task':
            if not browser_installed():raise RuntimeError('הדפדפן לא מותקן במנוע')
            return self.j(live_task(b.get('service'),b.get('prompt')))
        if path=='/api/live/tasks':return self.j({'tasks':list(LIVE_TASKS.values())[-10:]})
        if path=='/api/live/control':return self.j(BROWSER.live_take(bool(b.get('take'))))
        if path=='/api/live/accounts':
            if not browser_installed():raise RuntimeError('הדפדפן לא מותקן במנוע')
            return self.j(BROWSER.live_accounts())
        if path in ('/api/live/backends','/api/live/backend','/api/live/native'):
            from studio import browser_backends as BB
            if path=='/api/live/backend':
                bid=str(b.get('id') or '')
                if bid not in BB.BACKENDS:raise ValueError('דפדפן לא מוכר')
                if b.get('remove'):
                    BB.remove_keys(bid)
                    if BB.active()==bid:BB.select('local');BROWSER.switch_backend('none')
                if b.get('keys'):BB.set_keys(bid,b['keys'] if isinstance(b['keys'],dict) else {})
                if b.get('select'):
                    if not browser_installed():raise RuntimeError('Playwright לא מותקן במנוע')
                    BROWSER.switch_backend(bid)
            if path=='/api/live/native':
                if not BROWSER.ctx:raise RuntimeError('הדפדפן לא פתוח')
                u=BROWSER.native_live_url()
                if not u:raise RuntimeError('לדפדפן הזה אין תצוגה חיה של הספק — השתמשו בשידור שלנו')
                return self.j({'url':u})
            st=BROWSER.backend_state() if browser_installed() else {}
            return self.j({**BB.listing(st.get('backend') if st.get('running') else None),'state':st})
        if path=='/api/live/upload':
            import base64 as _b64
            return self.j(BROWSER.live_upload(str(b.get('name') or 'file'),_b64.b64decode(str(b.get('data') or ''),validate=True)))
        return self.j({'error':'Not found'},404)
    def pair(self):
        extra=os.getenv('MV_TRUSTED_PROXY_HOST','')
        # Origin 'null' = the Android app's one-time WebView form post; the token itself is still required.
        if not self.paired_proxy() or self.headers.get('Origin') not in (None,'null','https://'+extra):return self.j({'error':'נדרשת כתובת HTTPS פרטית'},403)
        try:
            length=int(self.headers.get('Content-Length',0))
            if not 0<length<=1024:raise ValueError
            submitted=parse_qs(self.rfile.read(length).decode('utf-8'),max_num_fields=2).get('token',[''])[0].strip()
        except (ValueError,UnicodeError):return self.pairing_page('בקשת צימוד לא תקינה')
        if not secrets.compare_digest(submitted.encode(),os.getenv('MV_REMOTE_TOKEN','').encode()):return self.pairing_page('אסימון שגוי')
        self.send_response(303);self.send_header('Location','/');self.send_header('Set-Cookie',private_pairing.cookie(os.getenv('MV_REMOTE_TOKEN','')));self.send_header('Cache-Control','no-store');self.send_header('Content-Length','0');self.end_headers()
    def do_GET(self):
        path=urlsplit(self.path).path
        if path=='/fonts/Rubik-Variable.ttf':return self.send_bytes((ROOT/'studio/fonts/Rubik-Variable.ttf').read_bytes(),'font/ttf')
        if path=='/api/live/result':
            q=parse_qs(urlsplit(self.path).query);t=LIVE_TASKS.get(q.get('id',[''])[0])
            if not (self.local() or live_ticket_ok(q.get('t',[''])[0])):return self.j({'error':'נדרש חיבור מאושר'},403)
            if not t or not t.get('file'):return self.j({'error':'Not found'},404)
            f=WORK/'live-tasks'/t['file'];data=f.read_bytes()
            return self.send_bytes(data,mimetypes.guess_type(f.name)[0] or 'application/octet-stream')
        if path in ('/api/live/stream','/api/live/frame'):
            q=parse_qs(urlsplit(self.path).query)
            if not (self.local() or live_ticket_ok(q.get('t',[''])[0])):return self.j({'error':'נדרש כרטיס צפייה'},403)
            return self.live_stream(path.endswith('stream'),q)
        if path.startswith('/api/brain/openrouter/callback/'):   # back from OpenRouter's sign-in page; only a nonce we issued is accepted
            from studio import openrouter_auth
            import html as _h
            try:openrouter_auth.callback(path.rsplit('/',1)[1],parse_qs(urlsplit(self.path).query).get('code',[''])[0]);connections.update(llm={'provider':'openrouter','model':(connections.get().get('llm') or {}).get('model') if (connections.get().get('llm') or {}).get('provider')=='openrouter' else 'anthropic/claude-sonnet-4.5'});msg='✅ OpenRouter מחובר והוא המוח. אפשר לסגור את החלון ולחזור לסטודיו.'
            except Exception as e:msg='❌ '+_h.escape(str(e)[:200])
            body="<!doctype html><html lang=he dir=rtl><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'><title>Majestic View</title><body style='font:18px system-ui;background:#0b0d1a;color:#f4f2ff;display:grid;place-items:center;min-height:90vh'><p>"+msg+"</p></body></html>"
            return self.send_bytes(body.encode(),'text/html; charset=utf-8')
        if path=='/api/mcp/callback':   # the provider's sign-in page sends the browser back here; only a state we issued is accepted
            from studio import mcp_hub
            import html as _h
            q=parse_qs(urlsplit(self.path).query)
            try:svc=mcp_hub.callback(q.get('code',[''])[0],q.get('state',[''])[0]);msg='✅ החיבור ל-'+_h.escape(mcp_hub.PRESETS.get(svc,{}).get('name',svc))+' התקבל. אפשר לסגור את החלון ולחזור לסטודיו.'
            except Exception as e:msg='❌ '+_h.escape(str(e)[:200])
            body="<!doctype html><html lang=he dir=rtl><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'><title>Majestic View</title><body style='font:18px system-ui;background:#0b0d1a;color:#f4f2ff;display:grid;place-items:center;min-height:90vh'><p>"+msg+"</p></body></html>"
            return self.send_bytes(body.encode(),'text/html; charset=utf-8')
        # the phone plays a finished video with a short-lived view ticket (a <video> tag cannot send the Bearer token)
        ticket_file=path.startswith('/files/') and path.endswith(('/final.mp4','/thumbnail.jpg')) and live_ticket_ok(parse_qs(urlsplit(self.path).query).get('t',[''])[0])
        if not self.local() and not ticket_file:
            if self.paired_proxy() and not path.startswith('/api/'):return self.pairing_page()
            return self.j({'error':'Local origin required'},403)
        if path=='/api/engine/health':
            from studio.engine_health import health
            return self.j(health(remote_paired=not self.is_loopback_host()))
        if path=='/api/providers':return self.j(provider_registry.public())
        if path=='/api/mcp/presets':
            from studio import mcp_hub
            return self.j({'presets':mcp_hub.listing(connections.get().get('services',{}))})
        if path=='/api/agent/catalog':return self.j(agent.catalog(routes()))
        if path=='/api/formats':return self.j(formats.public_catalog())
        if path=='/api/connections':
            from studio import llm
            data=connections.summary(BROWSER.status()); p_,m_=llm.active()
            data.update(llm_active={'provider':p_,'model':m_},browser={'installed':browser_installed(),'display':has_display()},llm_defaults=llm.DEFAULT_MODELS,siwc=siwc.public_status(),cli=cli_agents.status())
            return self.j(data)
        if path=='/fonts/Rubik-Variable.ttf':return self.send_bytes((ROOT/'studio/fonts/Rubik-Variable.ttf').read_bytes(),'font/ttf')
        if path=='/':return self.send_bytes((ROOT/'app/index.html').read_bytes(),'text/html; charset=utf-8')
        if path in ('/studio','/studio/'):return self.send_bytes((ROOT/'app/classic.html').read_bytes(),'text/html; charset=utf-8')
        if path=='/api/siwc/status':return self.j(siwc.public_status())
        if path=='/api/brain/openrouter/status':
            from studio import openrouter_auth
            return self.j({**openrouter_auth.STATE,'signed_in':bool(os.getenv('OPENROUTER_API_KEY'))})
        if path=='/api/cli/status':return self.j(cli_agents.status())
        if path in ('/manifest.webmanifest','/sw.js','/icon-192.png','/icon-512.png','/extras.js','/media-library.js','/agent.js','/free.html','/offline.html','/tutorial.mp4','/classic.html','/studio6.js','/studio6.css','/planner.html','/agent7.js','/agent7.css','/agent16.js'):
            f=ROOT/'app'/path[1:]
            if f.is_file():
                if path=='/tutorial.mp4':
                    # short bundled tutorial, browser can read the entire file
                    return self.send_bytes(f.read_bytes(),'video/mp4')
                return self.send_bytes(f.read_bytes(),mimetypes.guess_type(str(f))[0] or ('application/manifest+json' if path.endswith('webmanifest') else 'application/javascript'))
        if path=='/api/stock/search':
            try:
                q=parse_qs(urlsplit(self.path).query);return self.j(stock.search(q.get('q',[''])[0],q.get('orientation',[''])[0]))
            except Exception as e:return self.j({'error':str(e)[:300]},400)
        if path=='/api/readiness':return self.j(ext.readiness())
        if path=='/api/balances':return self.j(balances(routes().get('balances',{})))
        if path=='/api/credits':
            from studio import credits
            try:live=balances(routes().get('balances',{}))
            except Exception:live=[]
            return self.j({'credits':credits.snapshot(live=live)})
        if path=='/api/status':return self.j({'routes':{k:[r for r,s in v.items() if isinstance(s,dict) and s.get('enabled')] for k,v in routes().items() if k not in ('director','balances')},'director':bool(routes().get('director',{}).get('enabled')),'tts':{k:bool(os.getenv(k.upper()+'_API_KEY') and os.getenv(k.upper()+'_VOICE_ID')) for k in ('elevenlabs','cartesia')}})
        if path=='/api/jobs':
            return self.j([json.loads(x.read_text()) for x in sorted(WORK.glob('*/status.json'),key=lambda x:x.stat().st_mtime,reverse=True)][:50])
        if path.startswith('/api/jobs/'):
            jid=path.rsplit('/',1)[-1]; f=WORK/jid/'status.json'
            if re.fullmatch('[a-f0-9]{32}',jid) and f.is_file():return self.j(json.loads(f.read_text()))
        if path.startswith('/files/'):
            parts=path.split('/');
            if len(parts)==4 and re.fullmatch('[a-f0-9]{32}',parts[2]) and parts[3] in ('final.mp4','hook.mp4','reel.mp4','creative.json','project.json','report.json','captions.srt','render.log','vocals.wav','drums.wav','bass.wav','other.wav','guitar.wav','piano.wav','mix.wav','song.wav','notes.mid','edited.mid','generated.wav','soundtrack.wav','analysis.json','agent.mp4','agent.wav','thumbnail.jpg','description.txt','credits.txt','music.wav'):
                f=WORK/parts[2]/parts[3]
                if f.is_file():
                    size=f.stat().st_size; start,end=0,size-1; code=200; rg=self.headers.get('Range','')
                    if rg:
                        m=re.fullmatch(r'bytes=(\d+)-(\d*)',rg)
                        if not m:return self.j({'error':'Invalid range'},416)
                        start=int(m[1]);end=min(end,int(m[2])) if m[2] else end
                        if start>end:return self.j({'error':'Invalid range'},416)
                        code=206
                    self.send_response(code);self.send_header('Content-Type',mimetypes.guess_type(str(f))[0] or 'application/octet-stream');self.send_header('Content-Length',str(end-start+1));self.send_header('Accept-Ranges','bytes');
                    if code==206:self.send_header('Content-Range',f'bytes {start}-{end}/{size}')
                    self.end_headers()
                    with f.open('rb') as src:
                        src.seek(start);left=end-start+1
                        while left:
                            b=src.read(min(left,65536));self.wfile.write(b);left-=len(b)
                    return
        return self.j({'error':'Not found'},404)
    def do_POST(self):
        if urlsplit(self.path).path=='/pair':return self.pair()
        if urlsplit(self.path).path=='/api/live/input' and live_ticket_ok(parse_qs(urlsplit(self.path).query).get('t',[''])[0]):
            try:return self.live_post('/api/live/input',int(self.headers.get('Content-Length',0)))
            except Exception as e:return self.j({'error':str(e)[:300]},400)
        if not self.local():return self.j({'error':'Local origin required'},403)
        try:
            length=int(self.headers.get('Content-Length',0));path=urlsplit(self.path).path
            if path.startswith('/api/live/'):return self.live_post(path,length)
            if path in ('/api/web-video/inspect','/api/web-video/download','/api/web-video/update'):
                if length>4096:raise ValueError('בקשה גדולה מדי')
                b=json.loads(self.rfile.read(length) or b'{}')
                if path=='/api/web-video/update':
                    if not (self.is_loopback_host() or self.paired_proxy()):raise PermissionError('רק מהמנוע')
                    return self.j(web_video.update())
                info=web_video.identify(b.get('url'))
                if path.endswith('/inspect'):return self.j(web_video.inspect(info['url']))
                if b.get('authorized') is not True:raise PermissionError('אשרו שהפלטפורמה מתירה הורדה ושיש לכם זכויות שימוש')
                jid=uuid.uuid4().hex;(WORK/jid).mkdir();jobs[jid]={'id':jid,'title':'ייבוא סרטון · '+info['provider'],'state':'queued','progress':0,'kind':'web_video'};status(jid)
                threading.Thread(target=web_video_task,args=(jid,{'url':info['url'],'authorized':True,'audio':b.get('audio') is True,'use_session':b.get('use_session') is True}),daemon=True).start();return self.j(jobs[jid],202)
            if path in ('/api/voice/chatterbox','/api/voice/say'):
                from studio import chatterbox_tts as cb
                if length>20000:raise ValueError('בקשה גדולה מדי')
                b=json.loads(self.rfile.read(length) or b'{}')
                if path=='/api/voice/say':   # the phone (paired) or the PC asks the built-in voice for one narration
                    text=str(b.get('text',''))[:3000]
                    if not text.strip():raise ValueError('אין טקסט')
                    lang=str(b.get('language','he'))[:2]; out=WORK/'voice-cache';out.mkdir(exist_ok=True)
                    key=hashlib.sha256(json.dumps([text,lang,cb.cache_key()],ensure_ascii=False).encode()).hexdigest()[:24];f=out/(key+'.wav')
                    if not f.is_file():
                        with VOICE_LOCK:cb.synthesize(text,lang,f)
                    import base64 as _b
                    return self.j({'ok':True,'engine':'chatterbox','wav':_b.b64encode(f.read_bytes()).decode()})
                a=b.get('action')
                if a=='install':
                    if not self.is_loopback_host():raise PermissionError('התקנה רק מהמחשב שעליו רץ המנוע')
                    return self.j(cb.install())
                if a in ('enable','disable'):cb.save_settings(enabled=a=='enable')
                elif a=='settings':
                    ex=b.get('exaggeration');cw=b.get('cfg_weight')
                    cb.save_settings(exaggeration=float(ex) if isinstance(ex,(int,float)) and 0.25<=ex<=1.5 else None,cfg_weight=float(cw) if isinstance(cw,(int,float)) and 0<=cw<=1 else None,use_own_voice=b.get('use_own_voice') if isinstance(b.get('use_own_voice'),bool) else None)
                elif a=='own_voice':
                    uid=str(b.get('upload_id',''))
                    if not re.fullmatch(r'[a-f0-9]{32}',uid):raise ValueError('קובץ לא תקין')
                    return self.j(cb.set_own_voice(WORK/'uploads'/uid,b.get('consent')))
                elif a!='status':raise ValueError('פעולה לא מוכרת')
                return self.j(cb.status())
            if path=='/api/research':
                from studio import research
                if length>4096:raise ValueError('בקשה גדולה מדי')
                b=json.loads(self.rfile.read(length) or b'{}');q=str(b.get('query',''))[:300]
                out={'query':q}
                if b.get('web',True):out.update(research.search(q,min(10,max(1,int(b.get('n',6)))) if str(b.get('n','6')).isdigit() else 6,'en' if b.get('lang')=='en' else 'he'))
                if b.get('images'):out['images']=research.images(q,8)
                return self.j(out)
            if path=='/api/web-media/fetch':
                from studio import research
                if length>4096:raise ValueError('בקשה גדולה מדי')
                b=json.loads(self.rfile.read(length) or b'{}')
                if b.get('kind') not in (None,'image','video','audio'):raise ValueError('Invalid kind')
                return self.j(research.fetch_media(str(b.get('url','')),WORK/'uploads',b.get('kind')))
            if path.startswith('/api/siwc/'):
                b=json.loads(self.rfile.read(length)) if length else {}
                if path=='/api/siwc/start':
                    accts=siwc.accounts(); i=b.get('account_index')
                    acct=accts[int(i)]['client_id'] if isinstance(i,int) and 0<=i<len(accts) else None
                    r=siwc.start(acct, open_browser=b.get('open_browser',True)); return self.j({'authorize_url':r['authorize_url']})
                if path=='/api/siwc/models':return self.j({'models':siwc.models()})
                if path=='/api/siwc/model':
                    if not re.fullmatch(r'[A-Za-z0-9._:-]{1,80}',str(b.get('model',''))):raise ValueError('מודל לא תקין')
                    siwc.set_model(b['model']); connections.update(llm={'provider':'chatgpt','model':b['model']}); return self.j({'ok':True})
                if path=='/api/siwc/test':
                    from studio import llm
                    try:return self.j({'ok':llm.test('chatgpt')})
                    except Exception as e:return self.j({'ok':False,'error':str(e)[:300]})
                if path=='/api/siwc/signout':return self.j(siwc.sign_out())
                raise ValueError('Invalid request')
            if path in ('/api/agent/manual-prompt','/api/agent/import'):
                if not 0<length<2_000_000:raise ValueError('Invalid request')
                body=json.loads(self.rfile.read(length)); s_,notes=prompt_settings({'prompt':str(body.get('message','')),'overrides':body.get('overrides') or {}})
                if path=='/api/agent/manual-prompt':return self.j({'prompt':prompt_agent.manual_prompt(s_),'notes':notes})
                board=prompt_agent.parse_manual_board(body.get('json',''))
                project,plan=prompt_agent.build(s_,routes(),board_override=board)
                if not plan['can_render']:return self.j({'kind':'blocked','notes':notes,'plan':plan},200)
                jid=uuid.uuid4().hex;(WORK/jid).mkdir();jobs[jid]={'id':jid,'title':project['title'],'state':'queued','progress':0,'notes':notes,'plan':plan,'kind':'new'};status(jid)
                def run_import(jid=jid,project=project,s_=s_,plan=plan):
                    with gate:
                        try:produce(jid,project,s_,WORK/jid,plan)
                        except Exception as e:status(jid,state='error',error=str(e)[:600])
                threading.Thread(target=run_import,daemon=True).start();return self.j(jobs[jid],202)
            if path=='/api/brain/openrouter/start':
                from studio import openrouter_auth
                extra=os.getenv('MV_TRUSTED_PROXY_HOST','')
                base=f"http://localhost:{self.server.server_address[1]}" if self.is_loopback_host() else f'https://{extra}'
                return self.j({'auth_url':openrouter_auth.begin(base)})
            if path.startswith('/api/connections/'):
                if not 0<length<20000:raise ValueError('Invalid request')
                b=json.loads(self.rfile.read(length)); svc=b.get('service')
                if path=='/api/connections/key':
                    if b.get('remove'):connections.remove_secret(svc)
                    else:connections.set_secret(svc,b.get('key',''))
                    return self.j({'ok':True})
                if path=='/api/connections/llm':
                    from studio import llm
                    if svc not in llm.DEFAULT_MODELS:raise ValueError('מודל לא מוכר')
                    model=str(b.get('model') or llm.DEFAULT_MODELS[svc] or '')[:120]
                    if model and not re.fullmatch(r'[A-Za-z0-9._:/@-]+',model):raise ValueError('שם מודל לא תקין')
                    connections.update(llm={'provider':svc,'model':model})
                    if b.get('test'):
                        try:ok=llm.test(svc,model)
                        except Exception as e:return self.j({'ok':False,'error':str(e)[:300]})
                        return self.j({'ok':ok})
                    return self.j({'ok':True})
                if path=='/api/connections/mcp':
                    if svc not in connections.SERVICES:raise ValueError('שירות לא מוכר')
                    if b.get('remove'):connections.set_service(svc,mcp={});return self.j({'ok':True})
                    spec={'enabled':True,'transport':b.get('transport','http'),'tool':str(b.get('tool','')).strip(),'result_field':str(b.get('result_field','')).strip() or 'content.0.text','result_kind':b.get('result_kind','url'),
                          'arguments':b.get('arguments') if isinstance(b.get('arguments'),dict) else {'prompt':'${prompt}'}}
                    if not re.fullmatch(r'[A-Za-z0-9_.-]{1,80}',spec['tool']):raise ValueError('שם כלי MCP לא תקין')
                    if spec['transport']=='http':
                        u=urlsplit(str(b.get('url','')))
                        if u.scheme!='https' or not u.hostname:raise ValueError('כתובת MCP חייבת להיות https')
                        spec.update(url=u.geturl(),allowed_hosts=[u.hostname]+[h for h in b.get('allowed_hosts',[]) if isinstance(h,str)][:5])
                    else:
                        if not b.get('command') or not isinstance(b.get('args',[]),list):raise ValueError('נדרשת פקודה')
                        spec.update(command=str(b['command']),args=[str(a) for a in b.get('args',[])][:20],allowed_hosts=[h for h in b.get('allowed_hosts',[]) if isinstance(h,str)][:5])
                    connections.set_service(svc,mcp=spec);return self.j({'ok':True})
                if path=='/api/connections/browser':
                    if svc not in connections.SERVICES or 'browser' not in connections.SERVICES[svc]['routes']:raise ValueError('לשירות הזה אין חיבור דפדפן')
                    if not browser_installed():raise ValueError('התקינו: pip install playwright && python -m playwright install chromium')
                    act=b.get('action','connect')
                    if act=='connect':return self.j(BROWSER.connect(svc))
                    if act=='check':return self.j(BROWSER.check(svc))
                    if act=='disconnect':connections.set_service(svc,browser_connected=False);return self.j({'ok':True})
                    raise ValueError('Invalid action')
                if path=='/api/connections/prefs':
                    ch={}
                    if b.get('default_route') in ('auto','mcp','browser','api'):ch['default_route']=b['default_route']
                    if b.get('video_provider') in connections.SERVICES:ch['video_provider']=b['video_provider']
                    connections.update(**ch);return self.j({'ok':True})
                raise ValueError('Invalid request')
            m=re.fullmatch(r'/api/jobs/([a-f0-9]{32})/control',path)
            if m:
                b=json.loads(self.rfile.read(length) or b'{}') if 0<length<4096 else {}
                from studio import jobctl
                jid=m[1]; act=b.get('action')
                if act=='continue':
                    st=jobs.get(jid) or (json.loads((WORK/jid/'status.json').read_text()) if (WORK/jid/'status.json').is_file() else None)
                    if not st or st.get('state')!='stopped' or not (WORK/jid/'project.json').is_file():raise ValueError('אין הפקה עצורה להמשך')
                    jobs[jid]=st;status(jid,state='queued',progress=0,control='running');threading.Thread(target=run_resume_job,args=(jid,),daemon=True).start();return self.j(jobs[jid],202)
                ctl=jobctl.get(jid,create=False)
                if not ctl:raise ValueError('ההפקה כבר לא רצה')
                if act not in ('pause','resume','stop'):raise ValueError('Invalid action')
                getattr(ctl,act)();return self.j({'ok':True,'control':ctl.state})
            if path.startswith('/api/mcp/'):
                b=json.loads(self.rfile.read(length) or b'{}') if 0<length<4096 else {}
                from studio import mcp_hub
                if path=='/api/mcp/custom':   # the user's own MCP server
                    if b.get('action')=='remove':mcp_hub.remove_custom(str(b.get('service','')));return self.j({'ok':True})
                    local=self.is_loopback_host() and not self.paired_proxy()
                    sid=mcp_hub.add_custom(b.get('name'),b.get('url'),b.get('transport','http'),b.get('auth','oauth'),b.get('kind','video'),b.get('key'),b.get('key_header','Authorization'),b.get('key_prefix','Bearer '),b.get('command'),b.get('args'),local_ok=local)
                    return self.j({'ok':True,'service':sid})
                svc=str(b.get('service',''))
                if svc not in mcp_hub.PRESETS:raise ValueError('שירות לא מוכר')
                if path=='/api/mcp/connect':
                    extra=os.getenv('MV_TRUSTED_PROXY_HOST','')
                    redirect=f"http://{self.headers.get('Host','127.0.0.1:8765')}/api/mcp/callback" if self.is_loopback_host() else f'https://{extra}/api/mcp/callback'
                    if b.get('key'):
                        p_=mcp_hub.PRESETS[svc]; env=(p_.get('alt') or {}).get('key_env') or p_.get('key_env')
                        if not env:raise ValueError('לשירות הזה אין התחברות במפתח — התחברו עם החשבון')
                        val=str(b['key']).strip()
                        if not re.fullmatch(r'[\x21-\x7e]{8,400}',val):raise ValueError('מפתח לא תקין')
                        connections.set_env_secret(env,val)
                    return self.j(mcp_hub.connect(svc,redirect,mode=b.get('mode') if b.get('mode') in ('key','stdio') else ('key' if b.get('key') else None)))
                if path=='/api/mcp/disconnect':mcp_hub.disconnect(svc);return self.j({'ok':True})
                if path=='/api/mcp/tool':
                    st=connections.service_state(svc).get('mcp') or {}
                    if b.get('tool') not in (st.get('tools') or []):raise ValueError('כלי לא מוכר')
                    connections.set_service(svc,mcp={**st,'tool':b['tool']});return self.j({'ok':True})
                raise ValueError('Invalid request')
            if path=='/api/credits':
                b=json.loads(self.rfile.read(length) or b'{}') if 0<length<4096 else {}
                from studio import credits
                num=lambda k:(float(b[k]) if isinstance(b.get(k),(int,float)) and 0<=b[k]<=1e9 else None)
                credits.set_balance(str(b.get('provider','')),num('balance'),num('full'),num('cost_per_clip'),b.get('unit'))
                return self.j({'credits':credits.snapshot()})
            if path=='/api/agent/chat':
                if not 0<length<200000:raise ValueError('Invalid request')
                body=json.loads(self.rfile.read(length)); vid=body.get('video_id'); msg=str(body.get('message','')).strip()
                if not msg:raise ValueError('כתבו או הקליטו הודעה לסוכן')
                if vid:
                    if not re.fullmatch('[a-f0-9]{32}',vid) or not (WORK/vid/'project.json').is_file():raise ValueError('הסרטון לא נמצא')
                    if jobs.get(vid,{}).get('state') not in (None,'done','error'):raise ValueError('הסרטון עדיין בהפקה — חכו שיסתיים')
                    jobs.setdefault(vid,json.loads((WORK/vid/'status.json').read_text()))
                    status(vid,state='queued',progress=0,error=None,reply=None);threading.Thread(target=run_edit_job,args=(vid,msg),daemon=True).start()
                    return self.j({**jobs[vid],'kind':'edit'},202)
                prefs=connections.get(); o=body.get('overrides') or {}
                o.setdefault('route',prefs.get('default_route','auto'))
                if prefs.get('video_provider'):o.setdefault('default_provider',prefs['video_provider'])
                s_,notes=prompt_settings({'prompt':msg,'overrides':o})
                if s_['format']=='music':
                    p={'topic':s_['topic'],'mode':'music','style':'cinema3d','ratio':s_['ratio'],'resolution':min(1080,s_['resolution']),'seconds':min(600,s_['seconds']),'fps':24,'language':s_['language'],'voice':'none','captions':False,'music':True,
                       'source':'suno' if s_['music_source']=='suno' else ('upload' if body.get('audio_id') else 'local'),'audio_id':body.get('audio_id'),'route':s_['route'],'authorized':s_['authorized']}
                    if p['audio_id'] and (not re.fullmatch('[a-f0-9]{32}',p['audio_id']) or not (WORK/'uploads'/p['audio_id']).is_file()):raise ValueError('Invalid audio upload')
                    p,decisions=agent.plan(routes(),p,'production')
                    jid=uuid.uuid4().hex;(WORK/jid).mkdir();jobs[jid]={'id':jid,'title':s_['topic'],'state':'queued','progress':0,'notes':notes,'kind':'music'};status(jid);threading.Thread(target=run_job,args=(jid,p),daemon=True).start();return self.j(jobs[jid],202)
                project,plan=prompt_agent.build(s_,routes())
                if not plan['can_render']:return self.j({'kind':'blocked','notes':notes,'plan':plan},200)
                jid=uuid.uuid4().hex;(WORK/jid).mkdir();jobs[jid]={'id':jid,'title':s_['topic'],'state':'queued','progress':0,'notes':notes,'plan':plan,'kind':'new','request':msg[:500]};status(jid)
                threading.Thread(target=run_prompt_job,args=(jid,s_),daemon=True).start();return self.j(jobs[jid],202)
            if path=='/api/transcribe':
                if not 0<length<=30_000_000:raise ValueError('הקלטה עד 30MB')
                f=WORK/'uploads'/('rec_'+uuid.uuid4().hex);f.parent.mkdir(exist_ok=True);f.write_bytes(self.rfile.read(length))
                try:
                    from faster_whisper import WhisperModel
                except ImportError:raise ValueError('תמלול בשרת דורש faster-whisper (pip install faster-whisper). בכרום אפשר להשתמש בזיהוי הדיבור של הדפדפן.')
                global _whisper
                try:_whisper
                except NameError:_whisper=WhisperModel(os.getenv('MV_WHISPER_MODEL','small'),device='cpu',compute_type='int8')
                segs,info=_whisper.transcribe(str(f),language=None if self.headers.get('X-Lang')=='auto' else (self.headers.get('X-Lang') or 'he'))
                text=' '.join(x.text.strip() for x in segs);f.unlink(missing_ok=True);return self.j({'text':text,'language':info.language})
            if path in ('/api/prompt/plan','/api/prompt/render'):
                if not 0<length<200000:raise ValueError('Invalid request')
                body=json.loads(self.rfile.read(length)); s,notes=prompt_settings(body)
                if path=='/api/prompt/plan':
                    project,plan=prompt_agent.build(s,routes()); return self.j({'settings':{k:v for k,v in s.items() if k not in ('script','images')},'notes':notes,'plan':plan})
                if s['format']=='music':
                    p={'topic':s['topic'],'mode':'music','style':'cinema3d','ratio':s['ratio'],'resolution':s['resolution'] if s['resolution']<=1080 else 1080,'seconds':min(600,s['seconds']),'fps':24,'language':s['language'],'voice':'none','captions':False,'music':True,'source':'suno' if s['music_source']=='suno' else ('upload' if body.get('audio_id') else 'local'),'audio_id':body.get('audio_id'),'route':s['route'],'authorized':s['authorized']}
                    if p['audio_id'] and (not re.fullmatch('[a-f0-9]{32}',p['audio_id']) or not (WORK/'uploads'/p['audio_id']).is_file()):raise ValueError('Invalid audio upload')
                    p,decisions=agent.plan(routes(),p,'production')
                    jid=uuid.uuid4().hex;(WORK/jid).mkdir();jobs[jid]={'id':jid,'title':s['topic'],'state':'queued','progress':0,'decisions':decisions,'notes':notes};status(jid);threading.Thread(target=run_job,args=(jid,p),daemon=True).start();return self.j(jobs[jid],202)
                project,plan=prompt_agent.build(s,routes())
                if not plan['can_render']:raise ValueError(' '.join(w for w in plan['warnings'] if 'לא מחובר' in w or 'אישור הוצאה' in w))
                jid=uuid.uuid4().hex;(WORK/jid).mkdir();jobs[jid]={'id':jid,'title':s['topic'],'state':'queued','progress':0,'notes':notes,'plan':plan};status(jid);threading.Thread(target=run_prompt_job,args=(jid,s),daemon=True).start();return self.j(jobs[jid],202)
            if path in ('/api/agent/plan','/api/agent/discover','/api/agent/asset'):
                if not 0<length<65536:raise ValueError('Invalid request')
                p=json.loads(self.rfile.read(length))
                if path=='/api/agent/plan':
                    resolved,decisions=agent.plan(routes(),p['settings'],p['kind']);return self.j({'settings':resolved,'decisions':decisions})
                if path=='/api/agent/discover':
                    import asyncio
                    if p.get('authorized') is not True:raise ValueError('Authorize MCP discovery')
                    return self.j(asyncio.run(asyncio.wait_for(agent.discover(routes(),p['provider']),30)))
                if not isinstance(p.get('prompt'),str) or not 1<=len(p['prompt'])<=12000:raise ValueError('Enter media prompt')
                if not 1<=p.get('seconds',5)<=600 or p.get('ratio','16:9') not in ('16:9','9:16','1:1','4:5'):raise ValueError('Invalid media settings')
                p,decisions=agent.plan(routes(),p,'asset');jid=uuid.uuid4().hex;(WORK/jid).mkdir();jobs[jid]={'id':jid,'title':'Agent · '+p['provider'],'state':'queued','progress':0,'decisions':decisions};status(jid);threading.Thread(target=agent_asset_task,args=(jid,p),daemon=True).start();return self.j(jobs[jid],202)
            if path=='/api/stock/import':
                if not 0<length<4096:raise ValueError('Invalid request')
                p=json.loads(self.rfile.read(length))
                if p.get('authorized') is not True:raise ValueError('Confirm media usage rights')
                return self.j(stock.import_video(p.get('id'),WORK/'uploads'))
            if path in ('/api/upload','/api/upload-midi','/api/upload-visual','/api/upload-video'):
                if not 0<length<=100_000_000:raise ValueError('Media upload max 100MB')
                uid=uuid.uuid4().hex; d=WORK/'uploads';d.mkdir(exist_ok=True);f=d/uid
                with f.open('wb') as dest:
                    left=length
                    while left:
                        b=self.rfile.read(min(left,65536));
                        if not b:raise ValueError('Incomplete upload')
                        dest.write(b);left-=len(b)
                try:
                    if path=='/api/upload-midi':
                        if f.open('rb').read(4)!=b'MThd':raise ValueError('Not MIDI')
                        lab.info_midi(f)
                    elif path in ('/api/upload-visual','/api/upload-video'):
                        if not any(s['codec_type']=='video' for s in probe(f)['streams']):raise ValueError('No visual stream')
                        if path=='/api/upload-video' and float(probe(f)['format'].get('duration',0))<=0:raise ValueError('Video must have a duration')
                    elif not any(s['codec_type']=='audio' for s in probe(f)['streams']):raise ValueError('No audio stream')
                except: f.unlink(missing_ok=True);raise
                return self.j({'audio_id':uid})
            if path=='/api/extensions':
                if not 0<length<65536:raise ValueError('Invalid body')
                p=json.loads(self.rfile.read(length));a=p.get('action')
                if a not in ('speech','music','soundtrack','mix','avatar'):raise ValueError('Invalid action')
                p.setdefault('provider','local');p.setdefault('route','auto');p.setdefault('seconds',15)
                p,decisions=agent.plan(routes(),p,'extension')
                if p['provider']=='local' or a in ('mix','avatar'):p['route']='api'
                if p['provider'] not in ('local','elevenlabs','cartesia','suno') or p['route'] not in ('api','mcp','browser') or not 3<=p['seconds']<=600:raise ValueError('Invalid provider or duration')
                if p.get('language','en') not in ('en','he','es','fr','de','ar'):raise ValueError('Invalid language')
                if a in ('speech','music') and (not isinstance(p.get('text'),str) or not 1<=len(p['text'])<=12000):raise ValueError('Enter text')
                if a=='speech' and p['provider']=='suno':raise ValueError('Suno is a music provider')
                if a in ('music','soundtrack') and p['provider']=='cartesia' and not routes().get('cartesia_music',{}).get(p['route'],{}).get('enabled'):raise ValueError('Cartesia music not configured; use speech + mix or another provider')
                if a in ('speech','music','soundtrack') and p['provider']!='local' and p.get('authorized') is not True:raise ValueError('Credit authorization required')
                if a=='avatar' and p.get('engine','local') not in ('local','musetalk'):raise ValueError('Unknown avatar engine')
                keys={'soundtrack':['visual_id'],'mix':['audio_id','music_id'],'avatar':['audio_id']+(['visual_id'] if p.get('engine')=='musetalk' else [])}.get(a,[])
                for k in keys:
                    if not re.fullmatch('[a-f0-9]{32}',p.get(k,'')) or not (WORK/'uploads'/p[k]).is_file():raise ValueError('Select valid media: '+k)
                jid=uuid.uuid4().hex;(WORK/jid).mkdir();jobs[jid]={'id':jid,'title':'Studio Lab · '+a,'state':'queued','progress':0,'decisions':decisions};status(jid);threading.Thread(target=extension_task,args=(jid,p),daemon=True).start();return self.j(jobs[jid],202)
            if path=='/api/lab':
                if not 0<length<65536:raise ValueError('Invalid body')
                p=json.loads(self.rfile.read(length));action=p.get('action');uid=p.get('upload_id');parent=p.get('parent')
                if action not in ('split','mix','midi','synth'):raise ValueError('Invalid lab action')
                if uid and (not re.fullmatch('[a-f0-9]{32}',uid) or not (WORK/'uploads'/uid).is_file()):raise ValueError('Invalid upload')
                if parent and (not re.fullmatch('[a-f0-9]{32}',parent) or not (WORK/parent).is_dir()):raise ValueError('Invalid source project')
                allowed={n+'.wav' for n in lab.STEMS}|{'mix.wav','song.wav'}
                if action=='split' and not uid and (not parent or p.get('track') not in allowed or not (WORK/parent/p['track']).is_file()):raise ValueError('Upload or select audio')
                if action=='mix':
                    if p.get('sources'):
                        if not 1<=len(p['sources'])<=16 or any(not re.fullmatch('[a-f0-9]{32}',t.get('job','')) or t.get('file') not in allowed or not (WORK/t['job']/t['file']).is_file() for t in p['sources']):raise ValueError('Invalid mix sources')
                    elif not parent or not p.get('tracks') or any(x not in allowed or not (WORK/parent/x).is_file() for x in p['tracks']):raise ValueError('Select existing tracks')
                if action=='midi' and not uid and (not parent or p.get('track') not in allowed or not (WORK/parent/p['track']).is_file()):raise ValueError('Select audio track')
                if action=='synth' and not uid and (not parent or not (WORK/parent/'notes.mid').is_file()):raise ValueError('Select MIDI')
                jid=uuid.uuid4().hex;(WORK/jid).mkdir();jobs[jid]={'id':jid,'title':'Audio Lab · '+action,'state':'queued','progress':0};status(jid);threading.Thread(target=lab_task,args=(jid,p),daemon=True).start();return self.j(jobs[jid],202)
            if not 0<length<65536 or path!='/api/jobs':raise ValueError('Invalid request')
            p=json.loads(self.rfile.read(length));
            p,decisions=agent.plan(routes(),p,'production')
            if p.get('voice_route')=='auto':p['voice_route']='api'
            if not isinstance(p.get('topic'),str) or not p['topic'].strip() or len(p['topic'])>2000:raise ValueError('Enter a topic')
            if p.get('mode') not in ('music','video') or p.get('style') not in ('cinema3d','music','cardboard','painted','explainer','3d') or p.get('ratio') not in ('9:16','16:9','1:1','4:5') or p.get('resolution') not in (360,480,720,1080,2160) or not 3<=p.get('seconds',0)<=3600:raise ValueError('Invalid settings')
            if p.get('video_provider','meta') not in ('meta','veo','kling','grok','runway','minimax','midjourney','sora'):raise ValueError('Invalid video provider')
            if p.get('fps',24) not in (24,25,30,60) or not 0<=p.get('generated_percent',20)<=100 or not isinstance(p.get('max_generations',1),int) or not 0<=p.get('max_generations',1)<=100:raise ValueError('Invalid quality/budget settings')
            if p.get('voice_route','api') not in ('api','mcp','browser') or p.get('voice') not in ('none','local','elevenlabs','cartesia') or p.get('language') not in ('en','he','es','fr','de','ar'):raise ValueError('Invalid voice/language')
            if p.get('audio_id') and (not re.fullmatch('[a-f0-9]{32}',p['audio_id']) or not (WORK/'uploads'/p['audio_id']).is_file()):raise ValueError('Invalid audio upload')
            clip_import.validate_clips(p.get('clips',[]),WORK/'uploads')
            if p.get('mode')=='music' and p.get('source') not in ('local','suno','upload'):raise ValueError('Invalid music source')
            if p.get('mode')=='music' and p.get('source')=='upload' and not p.get('audio_id'):raise ValueError('Upload a song first')
            if p.get('mode')=='video' and p.get('voice')!='none' and not p.get('narration','').strip() and not p.get('director'):raise ValueError('Enter narration or choose no narration')
            if p.get('director') and not routes().get('director',{}).get('enabled'):raise ValueError('Director API not configured')
            if p.get('director') or p.get('source')=='suno' or p.get('meta_route') or p.get('voice') in ('elevenlabs','cartesia'):
                if p.get('authorized') is not True:raise ValueError('Explicit credit authorization needed')
            for provider,key in [('meta','meta_route'),('suno','route')]:
                if (provider=='meta' and p.get(key)) or (provider=='suno' and p.get('source')=='suno'):
                    if not routes().get(p.get('video_provider','meta') if provider=='meta' else provider,{}).get(p.get(key),{}).get('enabled'):raise ValueError(f'{provider} route is not configured')
            jid=uuid.uuid4().hex;(WORK/jid).mkdir(); jobs[jid]={'id':jid,'title':p['topic'],'state':'queued','progress':0,'decisions':decisions};status(jid);threading.Thread(target=run_job,args=(jid,p),daemon=True).start();return self.j(jobs[jid],202)
        except Exception as e:return self.j({'error':str(e)[:400]},400)
if __name__=='__main__':
    port=int(os.getenv('MV_PORT','8790'));host=os.getenv('MV_HOST','127.0.0.1')
    if host not in ('127.0.0.1','localhost','::1') and len(os.getenv('MV_REMOTE_TOKEN',''))<32:raise SystemExit('MV_HOST חיצוני דורש MV_REMOTE_TOKEN באורך 32+ ו-MV_TRUSTED_PROXY_HOST')
    print(f'Majestic View: http://127.0.0.1:{port}',flush=True);ThreadingHTTPServer((host,port),Handler).serve_forever()
