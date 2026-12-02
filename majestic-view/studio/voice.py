import base64, os, re, shutil
import requests
from urllib.parse import quote
from .core import ff, duration, run, resolve

def words_from_alignment(a):
    chars=a.get('characters',[]); starts=a.get('character_start_times_seconds',[]); ends=a.get('character_end_times_seconds',[])
    if not (len(chars)==len(starts)==len(ends)): return []
    out=[]; word=''; start=0; end=0
    for c,s,e in zip(chars,starts,ends):
        if c.isspace():
            if word: out.append({'text':word,'start':start,'end':end}); word=''
        else:
            if not word: start=s
            word+=c; end=e
    if word: out.append({'text':word,'start':start,'end':end})
    return out

def estimated(text,d):
    w=text.split(); return [{'text':x,'start':i*d/max(1,len(w)),'end':(i+1)*d/max(1,len(w))} for i,x in enumerate(w)]

def synthesize(scene,project,base,work,allow_paid=False):
    v={**project.get('voice',{}),**scene.get('voice',{})}; text=scene.get('narration',''); provider=v.get('provider','none'); target=work/'voice.wav'; words=[]; timing='none'; source=None
    if scene.get('voice_file'):
        source=resolve(base,scene['voice_file']); provider='file'
    elif not text or provider=='none': return None,[], 'none',0
    elif provider=='local':
        espeak=shutil.which('espeak') or shutil.which('espeak-ng')
        if not espeak: raise RuntimeError('Install eSpeak/eSpeak NG or supply a voice file')
        source=work/'raw.wav'; lang=v.get('language',project.get('language','en'))
        if not re.fullmatch(r'[a-zA-Z0-9+_-]{1,30}',lang): raise ValueError('Invalid local voice')
        run([espeak,'-v',lang,'-s',str(v.get('speed',155)),'-w',source,'--',text])
    elif provider in ('elevenlabs','cartesia') and v.get('route','api')!='api':
        from .majestic import provider_media
        import json
        from pathlib import Path
        cfg=Path(os.getenv('MV_ROUTES',str(Path(__file__).resolve().parents[1]/'providers/routes.local.json')))
        source=provider_media(json.loads(cfg.read_text()),provider,v['route'],{'prompt':text,'title':text[:80]},work/'raw.media',allow_paid)
    elif provider=='elevenlabs':
        if not allow_paid: raise PermissionError('Paid TTS requires --allow-paid')
        key=os.environ['ELEVENLABS_API_KEY']; vid=v.get('voice_id') or os.environ['ELEVENLABS_VOICE_ID']; source=work/'raw.mp3'
        r=requests.post(f'https://api.elevenlabs.io/v1/text-to-speech/{quote(vid,safe="")}/with-timestamps',headers={'xi-api-key':key},json={'text':text,'model_id':v.get('model_id','eleven_multilingual_v2')},timeout=120)
        r.raise_for_status(); data=r.json(); source.write_bytes(base64.b64decode(data['audio_base64'])); words=words_from_alignment(data.get('alignment') or data.get('normalized_alignment') or {}); timing='provider' if words else 'none'
    elif provider=='cartesia':
        if not allow_paid: raise PermissionError('Paid TTS requires --allow-paid')
        key=os.environ['CARTESIA_API_KEY']; vid=v.get('voice_id') or os.environ['CARTESIA_VOICE_ID']; source=work/'raw.wav'
        body={'transcript':text,'model_id':v.get('model_id','sonic-3'),'voice':{'mode':'id','id':vid},'output_format':{'container':'wav','encoding':'pcm_s16le','sample_rate':44100}}
        lang=v.get('language',project.get('language'))
        if lang: body['language']=lang
        r=requests.post('https://api.cartesia.ai/tts/bytes',headers={'Authorization':f'Bearer {key}','Cartesia-Version':v.get('api_version','2025-04-16')},json=body,timeout=120); r.raise_for_status(); source.write_bytes(r.content)
    else: raise ValueError(f'Unsupported voice provider: {provider}')
    ff('-i',source,'-vn','-ac','2','-ar','48000','-c:a','pcm_s16le',target); d=duration(target)
    if scene.get('word_timestamps'):
        import json
        words=json.loads(resolve(base,scene['word_timestamps']).read_text(encoding='utf-8')); timing='supplied'
    elif not words and v.get('align')=='whisper':
        from faster_whisper import WhisperModel
        model=WhisperModel(v.get('whisper_model','small'),device='cpu',compute_type='int8'); segs,_=model.transcribe(str(target),word_timestamps=True,language=v.get('language',project.get('language'))); words=[{'text':w.word.strip(),'start':w.start,'end':w.end} for s in segs for w in (s.words or [])]; timing='whisper'
    elif not words and text: words=estimated(text,d); timing='estimated'
    words=[{'text':str(w['text']),'start':max(0,min(d,float(w['start']))),'end':max(0,min(d,float(w['end'])))} for w in words]; words=[w for w in words if w['end']>w['start']]
    return target,words,timing,d
