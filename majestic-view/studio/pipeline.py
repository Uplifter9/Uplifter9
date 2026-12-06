from pathlib import Path
import hashlib,json,math,os,shutil
from .core import *
from .voice import synthesize
from .visual import render_frames,frame_fn
from .media import acquire

VERSION='6.0.0'
def make_plan(project):
    validate(project); w,h=dims(project)
    return {'resolution':[w,h],'fps':project.get('fps',30),'estimated_seconds':sum(s.get('duration_seconds',6) for s in project['scenes']),'scenes':[{'id':s.get('id',f's{i+1:03}'),'style':s.get('style',project.get('style','explainer')),'media':bool(s.get('media') or s.get('clip') or s.get('image')),'voice':s.get('voice',{}).get('provider',project.get('voice',{}).get('provider','none'))} for i,s in enumerate(project['scenes'])]}

def mix(visual,voice,music,scene,seconds,target):
    args=['-i',visual]; aud=[]; idx=1
    if voice:
        args+=['-i',voice]; aud.append(f'[{idx}:a]aresample=48000,aformat=channel_layouts=stereo,apad,atrim=0:{seconds},volume=1[a{len(aud)}]'); idx+=1
    if scene.get('clip_volume',0)>0 and any(s['codec_type']=='audio' for s in probe(visual)['streams']):
        aud.append(f'[0:a]aresample=48000,aformat=channel_layouts=stereo,apad,atrim=0:{seconds},volume={scene["clip_volume"]*(.28 if voice else 1)}[a{len(aud)}]')
    if music:
        args+=['-stream_loop','-1','-ss',str(scene.get('audio_offset',0)),'-i',music]; vol=scene.get('music_volume',.12 if voice else .35); aud.append(f'[{idx}:a]aresample=48000,aformat=channel_layouts=stereo,atrim=0:{seconds},volume={vol}[a{len(aud)}]'); idx+=1
    if not aud:
        args+=['-f','lavfi','-i','anullsrc=r=48000:cl=stereo']; amap=f'{idx}:a'
    else:
        filt=';'.join(aud)+';'+''.join(f'[a{i}]' for i in range(len(aud)))+f'amix=inputs={len(aud)}:normalize=0,alimiter=limit=0.9[aout]'; args+=['-filter_complex',filt]; amap='[aout]'
    ff(*args,'-map','0:v:0','-map',amap,'-t',str(seconds),'-c:v','copy','-c:a','aac','-ar','48000','-ac','2','-b:a','160k',target)

def normalize_clip(path,scene,w,h,fps,seconds,target):
    start=float(scene.get('clip_start',0)); original=duration(path)
    if start<0 or start>=original: raise ValueError('clip_start outside media duration')
    if scene.get('clip_fit','cover')=='contain': vf=f'scale={w}:{h}:force_original_aspect_ratio=decrease,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2:color=black'
    else: vf=f'scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h}'
    vf+=f',setsar=1,fps={fps},tpad=stop_mode=clone:stop_duration={seconds},format=yuv420p'
    ff('-ss',str(start),'-i',path,'-t',str(seconds),'-vf',vf,'-map','0:v:0','-map','0:a:0?','-c:v','libx264','-preset','fast','-crf','19','-threads','2','-c:a','aac','-ar','48000','-ac','2',target)

def caption_groups(words,mode='phrase'):
    if mode=='word': return [(w['start'],w['end'],w['text']) for w in words]
    out=[]; group=[]
    for w in words:
        if group and (len(group)>=6 or w['end']-group[0]['start']>3.8 or w['start']-group[-1]['end']>.6):
            out.append((group[0]['start'],group[-1]['end'],' '.join(x['text'] for x in group))); group=[]
        group.append(w)
    if group: out.append((group[0]['start'],group[-1]['end'],' '.join(x['text'] for x in group)))
    return out

def render(project_path,out,allow_paid=False,refresh_media=False):
    project_path=Path(project_path).resolve(); base=project_path.parent; p=validate(json.loads(project_path.read_text(encoding='utf-8'))); out=Path(out).resolve(); out.mkdir(parents=True,exist_ok=True); cache=out/'scenes'; cache.mkdir(exist_ok=True); w,h=dims(p); fps=p.get('fps',30); segments=[]; timeline=[]; cues=[]; offset=0
    for i,s in enumerate(p['scenes']):
        sid=s.get('id',f's{i+1:03}'); work=cache/sid; work.mkdir(exist_ok=True); clip=None; still=None
        if s.get('media'):
            clip=work/'imported.media'; spec=s['media']; spec_hash=hashlib.sha256(json.dumps([spec,digest(resolve(base,spec['path'])) if spec.get('type','file')=='file' else None],sort_keys=True).encode()).hexdigest(); marker=work/'media.sha256'
            if refresh_media or not clip.exists() or not marker.exists() or marker.read_text()!=spec_hash:
                acquire(spec,clip,base,allow_paid); marker.write_text(spec_hash)
            if spec.get('kind')=='image': still=clip; clip=None
        elif s.get('clip'): clip=resolve(base,s['clip'])
        if s.get('image'): still=resolve(base,s['image'])
        music=resolve(base,s.get('music',p.get('music'))) if s.get('music',p.get('music')) else None
        if not music and s.get('procedural_music',p.get('procedural_music',False)):
            from .sound import make_music
            music=out/'procedural_music.wav'
            if not music.exists(): make_music(music)
        if s.get('style',p.get('style'))=='realistic' and not clip and not still: raise ValueError('Realistic style requires a supplied/imported visual; not pretending to generate photorealism')
        if s.get('style',p.get('style'))=='custom' and not clip and not still: raise ValueError('Custom style requires agent-rendered clip or image')
        inputs=[x for x in [clip,still,music,resolve(base,s['voice_file']) if s.get('voice_file') else None,resolve(base,s['word_timestamps']) if s.get('word_timestamps') else None] if x]
        common={k:v for k,v in p.items() if k not in ('scenes','audio','meta')}; fingerprint=hashlib.sha256(json.dumps([VERSION,common,s,[digest(x) for x in inputs]],sort_keys=True,ensure_ascii=False).encode()).hexdigest(); seg=work/'segment.mp4'; meta=work/'scene.json'
        old=json.loads(meta.read_text()) if meta.exists() else {}
        if old.get('fingerprint')==fingerprint and seg.exists() and old.get('sha256')==digest(seg) and not refresh_media:
            result=old; print(f'{sid}: cache hit',flush=True)
        else:
            voice_key=hashlib.sha256(json.dumps([VERSION,p.get('language'),p.get('voice'),s.get('voice'),s.get('narration'),s.get('voice_file'),s.get('word_timestamps'),[digest(resolve(base,s[k])) for k in ['voice_file','word_timestamps'] if s.get(k)],os.getenv('ELEVENLABS_VOICE_ID'),os.getenv('CARTESIA_VOICE_ID'),__import__('studio.chatterbox_tts',fromlist=['cache_key']).cache_key()],sort_keys=True,ensure_ascii=False).encode()).hexdigest()
            voice_meta=work/'voice.json'; old_voice=json.loads(voice_meta.read_text()) if voice_meta.exists() else {}
            if old_voice.get('key')==voice_key and (not old_voice.get('has_voice') or (work/'voice.wav').exists()):
                voice=(work/'voice.wav') if old_voice['has_voice'] else None; words=old_voice['words']; timing=old_voice['timing']; voice_d=old_voice['duration']
            else:
                voice,words,timing,voice_d=synthesize(s,p,base,work,allow_paid)
                json_write(voice_meta,{'key':voice_key,'has_voice':bool(voice),'words':words,'timing':timing,'duration':voice_d})
            requested=s.get('duration_seconds',6); seconds=max(requested,voice_d+.25 if voice else 0); seconds=math.ceil(seconds*fps)/fps
            if s.get('strict_duration',p.get('strict_duration',False)) and seconds>requested+1/fps: raise ValueError(f'{sid}: narration longer than target; shorten script, do not truncate speech')
            vis=work/'visual.mp4'
            if clip:
                normalize_clip(clip,s,w,h,fps,seconds,vis)
                if s.get('overlay_title'):
                    from .motion import overlay_card
                    card=overlay_card(str(s['overlay_title'])[:120],w,h,work/'card.png'); tmp=work/'visual_card.mp4'
                    ff('-i',vis,'-loop','1','-i',card,'-filter_complex',f"[1:v]format=rgba,fade=in:st=0.35:d=0.5:alpha=1,fade=out:st={max(0.9,seconds-0.7):.2f}:d=0.5:alpha=1[o];[0:v][o]overlay=0:0:shortest=1,format=yuv420p[v]",
                       '-map','[v]','-map','0:a?','-t',str(seconds),'-c:v','libx264','-preset','fast','-crf','19','-threads','2','-c:a','copy',tmp); tmp.replace(vis)
            else:
                sw={**s,'_words':words,'duration_seconds':seconds}; render_frames(sw,p,w,h,fps,seconds,vis,still,music or voice); frame_fn(sw,p,w,h,still)(seconds*.5,seconds).save(work/'preview.jpg',quality=88)
            mix(vis,voice,music,s,seconds,seg)
            ff('-ss',str(seconds*.5),'-i',seg,'-frames:v','1',work/'preview.jpg')
            result={'fingerprint':fingerprint,'id':sid,'seconds':seconds,'words':words,'timing':timing,'voice_seconds':voice_d,'sha256':digest(seg)}; json_write(meta,result); print(f'{sid}: rendered {seconds:.2f}s ({timing})',flush=True)
        segments.append(seg); seconds=result['seconds']; timeline.append({'id':sid,'start':offset,'end':offset+seconds,'timing':result['timing'],'media_source':s.get('media',{}).get('type','file') if (s.get('media') or s.get('clip') or s.get('image')) else 'procedural','preview':str((work/'preview.jpg').relative_to(out)),'source_provenance':s.get('source_provenance')})
        if p.get('captions',True) and s.get('captions',True):
            groups=caption_groups(result['words'],p.get('caption_mode','phrase'))
            if not groups and s.get('caption_text'): groups=[(0,seconds,s['caption_text'])]
            cues.extend((offset+a,offset+b,t) for a,b,t in groups)
        offset+=seconds
    concat=out/'concat.txt'; concat.write_text(''.join("file '"+str(s.relative_to(out)).replace("'","'\\''")+"'\n" for s in segments),encoding='utf-8'); raw=out/'master.mp4'
    ff('-f','concat','-safe','0','-i',concat,'-c','copy','-movflags','+faststart',raw)
    srt=out/'captions.srt'; srt.write_text(''.join(f'{i}\n{clock(a)} --> {clock(b)}\n{t}\n\n' for i,(a,b,t) in enumerate(cues,1)),encoding='utf-8'); final=out/'final.mp4'
    if p.get('burn_captions',True) and cues:
        # Use cwd-local fixed filename to avoid filter-string injection through project paths.
        import subprocess
        fdir=out/'fonts'; fdir.mkdir(exist_ok=True)
        for fnt in (Path(__file__).with_name('fonts')).glob('*.ttf'): shutil.copyfile(fnt,fdir/fnt.name)
        align,margin={'top':(8,26),'middle':(5,0),'bottom':(2,22)}.get(p.get('caption_position','bottom'),(2,22))
        filt=f"subtitles=captions.srt:fontsdir=fonts:force_style='FontName=Rubik,Bold=1,FontSize=19,PrimaryColour=&H00FFFFFF,OutlineColour=&H00131820,BorderStyle=1,Outline=2,Shadow=0,Alignment={align},MarginV={margin},Encoding=-1'"
        r=subprocess.run(['ffmpeg','-hide_banner','-loglevel','error','-y','-i','master.mp4','-vf',filt,'-c:v','libx264','-preset','fast','-crf','19','-threads','2','-c:a','copy','-movflags','+faststart','final.mp4'],cwd=out,capture_output=True)
        if r.returncode: raise RuntimeError(r.stderr.decode(errors='replace')[-2000:])
    else: shutil.copyfile(raw,final)
    if p.get('master_audio'):
        master_audio=resolve(base,p['master_audio']); mastered=out/'mastered.mp4'
        ff('-i',final,'-i',master_audio,'-map','0:v:0','-map','1:a:0','-c:v','copy','-c:a','aac','-b:a','192k','-af','apad','-t',str(offset),'-movflags','+faststart',mastered); mastered.replace(final)
    info=probe(final); vs=next(x for x in info['streams'] if x['codec_type']=='video'); audio=any(x['codec_type']=='audio' for x in info['streams']); actual=float(info['format']['duration']); qa={'width':vs['width'],'height':vs['height'],'audio':audio,'actual_seconds':actual,'planned_seconds':offset,'duration_ok':abs(actual-offset)<max(.3,len(segments)*.035),'resolution_ok':[vs['width'],vs['height']]==[w,h],'estimated_caption_scenes':[x['id'] for x in timeline if x['timing']=='estimated']}
    json_write(out/'report.json',{'version':VERSION,'timeline':timeline,'qa':qa,'output':'final.mp4','captions':'captions.srt','sha256':digest(final)})
    if not (qa['duration_ok'] and qa['resolution_ok'] and audio): raise RuntimeError('Output QA failed; inspect report')
    return final
