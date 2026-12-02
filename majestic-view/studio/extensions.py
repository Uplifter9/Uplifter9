"""Local media/audio production and explicitly configured provider bridges."""
import os, sys, math, json, shutil, subprocess, importlib.util, wave
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw, ImageFont
from .core import ff, probe, duration, run, json_write
from .audio_lab import write_wav, combine
from .majestic import provider_media
from .voice import synthesize

def readiness():
    root=Path(os.getenv('TORCH_HOME',str(Path.home()/'.cache/torch')))/'hub/checkpoints'
    models={p.name:p.stat().st_size for p in root.glob('*.th') if p.is_file()}
    return {'demucs_installed':importlib.util.find_spec('demucs') is not None,'demucs_checkpoints':models,'htdemucs_cached':models.get('955717e8-8726e21a.th',0)>100000000,'basic_pitch':importlib.util.find_spec('basic_pitch') is not None,'blender':bool(shutil.which('blender')),'musetalk_configured':bool(os.getenv('MV_MUSETALK_ROOT')),'mcp_installed':importlib.util.find_spec('mcp') is not None,'ffmpeg':bool(shutil.which('ffmpeg'))}

def visual_features(src):
    info=probe(src); v=next(s for s in info['streams'] if s['codec_type']=='video')
    raw=run(['ffmpeg','-v','error','-i',src,'-vf','fps=1,scale=64:64','-frames:v','12','-pix_fmt','rgb24','-f','rawvideo','-'])
    if not raw: raw=run(['ffmpeg','-v','error','-i',src,'-vf','scale=64:64','-frames:v','1','-pix_fmt','rgb24','-f','rawvideo','-'])
    x=np.frombuffer(raw,dtype=np.uint8).reshape(-1,64,64,3).astype(np.float32)/255
    avg=x.mean(axis=(0,1,2)); motion=float(np.abs(np.diff(x,axis=0)).mean()) if len(x)>1 else 0.; bright=float(avg.mean()); contrast=float(x.std())
    bpm=int(np.clip(72+bright*48+motion*150,65,160)); mood='bright / energetic' if bright>.50 else 'dark / atmospheric'; key=int(np.argmax(avg))*2+int(bright*5)
    return {'brightness':bright,'contrast':contrast,'motion':motion,'rgb':avg.tolist(),'bpm':bpm,'mood':mood,'key_offset':key,'prompt':f'{mood}, instrumental cinematic soundtrack, {bpm} BPM, evolving melodic textures and rhythmic pulses; visual color and motion analysis'}

def compose_visual(features,target,seconds):
    sr=24000; bpm=features['bpm']; beat=60/bpm; key=48+features['key_offset']; bright=features['brightness']; rng=np.random.default_rng(42); chunks=[]
    for start in range(0,round(seconds*sr),sr):
        t=np.arange(start,min(start+sr,round(seconds*sr)))/sr; b=t/beat; n=np.floor(b).astype(int); phase=b%1; root=np.array([0,5,3,7])[(n//8)%4]+key; f=440*2**((root-69)/12); local=t%(beat*8)
        # continuous chord phases within each 8-beat phrase, short edge fades
        chord=sum(np.sin(2*np.pi*(f*2**(i/12))*local)*.055 for i in (0,3 if bright<.5 else 4,7,12)); melody=440*2**((root+np.array([12,19,15,22,12,17,19,24])[n%8]-69)/12)
        lead=.13*np.sin(2*np.pi*melody*phase*beat)*np.exp(-phase*3); kick=.22*np.sin(2*np.pi*(45*phase*beat+2*(1-np.exp(-phase*18))))*np.exp(-phase*13); hat=.04*rng.uniform(-1,1,len(t))*np.exp(-((b*2)%1)*17); fade=np.minimum(1,np.minimum(t/.10,(seconds-t)/.18)); edge=np.minimum(1,np.minimum(local/.03,(beat*8-local)/.03)); chunks.append((chord*edge+lead+kick+hat)*fade)
    write_wav(target,np.concatenate(chunks),sr);return Path(target)

def media_music(src,out,seconds,provider='local',route='api',config=None,approved=False,extra_prompt=''):
    out=Path(out); features=visual_features(src); features['prompt']+='; '+extra_prompt if extra_prompt else ''; json_write(out/'analysis.json',features); d=seconds
    audio=out/'soundtrack.wav'
    if provider=='local':compose_visual(features,audio,d)
    else:generate_audio(provider,route,'music',features['prompt'],out,audio,config or {},approved,d,'en')
    info=probe(src); still=Path(src).suffix.lower() in ('.png','.jpg','.jpeg','.webp') or info['format']['format_name'] in ('png_pipe','jpeg_pipe','webp_pipe','image2')
    args=['-loop','1','-framerate','24','-i',src] if still else ['-stream_loop','-1','-i',src]
    ff(*args,'-i',audio,'-map','0:v:0','-map','1:a:0','-vf','scale=1280:720:force_original_aspect_ratio=decrease:force_divisible_by=2,pad=1280:720:(ow-iw)/2:(oh-ih)/2,setsar=1','-t',str(min(d,duration(audio))),'-r','24','-c:v','libx264','-threads','2','-preset','fast','-pix_fmt','yuv420p','-c:a','aac','-movflags','+faststart',out/'final.mp4')
    return features

def generate_audio(provider,route,kind,text,out,target,config,approved,seconds=15,language='en'):
    out=Path(out); target=Path(target)
    if provider=='local':
        if kind=='music':compose_visual({'bpm':120,'brightness':.5,'key_offset':0},target,seconds)
        else:
            src,*_=synthesize({'narration':text},{'voice':{'provider':'local','language':language}},out,out,False)
            if src!=target:shutil.copyfile(src,target)
        return target
    if not approved:raise PermissionError('External audio requires explicit authorization')
    if route=='api' and kind=='speech' and provider in ('elevenlabs','cartesia'):
        src,*_=synthesize({'narration':text},{'voice':{'provider':provider,'language':language}},out,out,True)
        if src!=target:shutil.copyfile(src,target)
    elif provider=='elevenlabs' and route=='api' and kind=='music':
        import requests
        r=requests.post('https://api.elevenlabs.io/v1/music',headers={'xi-api-key':os.environ['ELEVENLABS_API_KEY']},json={'prompt':text,'music_length_ms':int(seconds*1000),'force_instrumental':True},timeout=180);r.raise_for_status();raw=out/'provider_audio.mp3';raw.write_bytes(r.content);ff('-i',raw,'-vn','-ar','48000','-ac','2',target)
    else:
        key=provider if kind=='speech' or provider=='suno' else provider+'_music'
        raw=provider_media(config,key,route,{'prompt':text,'title':text[:80],'style':text,'duration':seconds},out/'provider_audio.media',approved);ff('-i',raw,'-vn','-ar','48000','-ac','2',target)
    return target

def voice_mix(voice,music,out,voice_gain=1.,music_gain=.25):
    return combine([voice,music],[voice_gain,music_gain],out)

def avatar_local(audio,out):
    """Stylized synthetic avatar, RMS jaw motion (not phoneme or real face lip-sync)."""
    out=Path(out); sr=8000; raw=run(['ffmpeg','-v','error','-i',audio,'-ac','1','-ar',str(sr),'-f','f32le','-']);x=np.frombuffer(raw,dtype='<f4'); fps=24;d=len(x)/sr;w,h=640,360
    if not 0<d<=300:raise ValueError('Avatar audio must be 0–300 seconds')
    dest=out/'final.mp4'; cmd=['ffmpeg','-v','error','-y','-f','rawvideo','-pix_fmt','rgb24','-s',f'{w}x{h}','-r',str(fps),'-i','-','-i',str(audio),'-c:v','libx264','-threads','2','-preset','fast','-pix_fmt','yuv420p','-c:a','aac','-shortest','-movflags','+faststart',str(dest)]
    p=subprocess.Popen(cmd,stdin=subprocess.PIPE); font=ImageFont.truetype('DejaVuSans.ttf',14); levels=[]
    for i in range(math.ceil(d*fps)):
        a=x[int(i*sr/fps):int((i+1)*sr/fps)];levels.append(float(np.sqrt(np.mean(a*a))) if len(a) else 0)
    peak=max(np.percentile(levels,95),.02); level=0
    try:
        for i,l in enumerate(levels):
            level=.35*level+.65*min(1,l/peak); t=i/fps; im=Image.new('RGB',(w,h),'#101526'); dr=ImageDraw.Draw(im); cx=320+int(4*math.sin(t*2)); cy=174+int(3*math.sin(t*3));
            for r in range(145,30,-4):dr.ellipse((cx-r,cy-r,cx+r,cy+r),fill=(19+(145-r)//8,24+(145-r)//5,47+(145-r)//3))
            dr.rounded_rectangle((cx-96,cy+70,cx+96,h+30),42,fill='#6856c8'); dr.rounded_rectangle((cx-75,cy-90,cx+75,cy+90),42,fill='#a6e4ee',outline='#d2f9fa',width=3); dr.rounded_rectangle((cx-58,cy-47,cx+58,cy+20),20,fill='#172b40'); blink=abs(math.sin(t*.7))<.045
            for a in (-28,28):dr.rounded_rectangle((cx+a-9,cy-26,cx+a+9,cy-26+(3 if blink else 15)),4,fill='#6df5ff')
            mh=3+int(level*29);dr.ellipse((cx-21,cy+43-mh/2,cx+21,cy+43+mh/2),fill='#192b43'); dr.text((18,18),'MAJESTIC VIEW / AUDIO-REACTIVE AVATAR',font=font,fill='#b9c5e2');p.stdin.write(im.tobytes())
    finally:p.stdin.close();rc=p.wait()
    if rc:raise RuntimeError('Avatar encoding failed')
    return dest

def musetalk(face,audio,out):
    root=Path(os.environ['MV_MUSETALK_ROOT']).resolve(); py=os.environ.get('MV_MUSETALK_PYTHON',sys.executable);out=Path(out).resolve(); config=out/'inference.json';
    kind=probe(face)['format']['format_name']; visual=out/('portrait.png' if kind in ('png_pipe','jpeg_pipe','webp_pipe','image2') else 'input.mp4'); wav=out/'input.wav'
    if visual.suffix=='.png':ff('-i',face,'-frames:v','1','-threads','1',visual)
    else:ff('-i',face,'-an','-r','25','-c:v','libx264','-pix_fmt','yuv420p',visual)
    ff('-i',audio,'-vn','-ar','16000','-ac','1',wav);face=visual;audio=wav
    json_write(config,{'task_0':{'video_path':str(Path(face).resolve()),'audio_path':str(Path(audio).resolve()),'bbox_shift':0}})
    result=out/'musetalk-results'; result.mkdir(exist_ok=True)
    subprocess.run([py,'-m','scripts.inference','--inference_config',str(config),'--result_dir',str(result),'--version','v15','--unet_model_path','models/musetalkV15/unet.pth','--unet_config','models/musetalkV15/musetalk.json','--fps','25'],cwd=root,check=True,timeout=3600)
    vids=list(result.rglob('*.mp4'))
    if len(vids)!=1:raise RuntimeError('Expected exactly one MuseTalk output')
    ff('-i',vids[0],'-c:v','libx264','-pix_fmt','yuv420p','-c:a','aac','-movflags','+faststart',out/'final.mp4');return out/'final.mp4'
