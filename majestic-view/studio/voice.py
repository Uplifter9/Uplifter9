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

EDGE_VOICES={'he':('he-IL-HilaNeural','he-IL-AvriNeural'),'en':('en-US-AriaNeural','en-US-GuyNeural'),'ar':('ar-SA-ZariyahNeural','ar-SA-HamedNeural'),
             'es':('es-ES-ElviraNeural','es-ES-AlvaroNeural'),'fr':('fr-FR-DeniseNeural','fr-FR-HenriNeural'),'de':('de-DE-KatjaNeural','de-DE-ConradNeural'),'ru':('ru-RU-SvetlanaNeural','ru-RU-DmitryNeural')}

def edge_tts_words(text,v,project,target):
    """Free Microsoft neural voices (Edge read-aloud service, unofficial; needs internet). Returns exact word timings."""
    import asyncio, ssl
    import edge_tts, edge_tts.communicate as ec
    ca=os.getenv('SSL_CERT_FILE')
    if ca and os.path.isfile(ca): ec.SSL_CTX=ssl.create_default_context(cafile=ca)
    lang=v.get('language',project.get('language','he'))[:2]; pair=EDGE_VOICES.get(lang,EDGE_VOICES['en'])
    voice=v.get('voice_name') or pair[1 if v.get('gender')=='male' else 0]
    if not re.fullmatch(r'[a-z]{2}-[A-Z]{2}-[A-Za-z]+Neural',voice): raise ValueError('Invalid voice name')
    rate=v.get('rate','+0%')
    if not re.fullmatch(r'[+-]\d{1,2}%',rate): rate='+0%'
    async def go():
        words=[]; c=edge_tts.Communicate(text,voice,rate=rate,boundary='WordBoundary')
        with open(target,'wb') as f:
            async for ch in c.stream():
                if ch['type']=='audio': f.write(ch['data'])
                elif ch['type']=='WordBoundary': words.append({'text':ch['text'],'start':ch['offset']/1e7,'end':(ch['offset']+ch['duration'])/1e7})
        return words
    return asyncio.run(asyncio.wait_for(go(),120))

def synthesize(scene,project,base,work,allow_paid=False):
    v={**project.get('voice',{}),**scene.get('voice',{})}; text=scene.get('narration',''); provider=v.get('provider','none'); target=work/'voice.wav'; words=[]; timing='none'; source=None
    if scene.get('voice_file'):
        source=resolve(base,scene['voice_file']); provider='file'
    elif not text or provider=='none': return None,[], 'none',0
    if provider in ('edge','chatterbox'):   # the built-in realistic voice first when it is installed (offline), else the free online voice
        from . import chatterbox_tts
        if provider=='chatterbox' or chatterbox_tts.enabled():
            try:
                source=chatterbox_tts.synthesize(text,v.get('language',project.get('language','he')),work/'raw.wav'); provider='chatterbox'
            except Exception as e:
                if v.get('provider')=='chatterbox' and not chatterbox_tts.installed(): raise
                provider='edge'
    if provider=='edge':
        source=work/'raw.mp3'
        try:
            words=edge_tts_words(text,v,project,source); timing='provider' if words else 'none'
        except Exception as e:
            if not (shutil.which('espeak') or shutil.which('espeak-ng')): raise RuntimeError('Natural voice unavailable (network) and no eSpeak: '+str(e)[:200])
            v={**v,'provider':'local'}; provider='local'
    if provider=='local':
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
    elif provider not in ('edge','chatterbox','file'): raise ValueError(f'Unsupported voice provider: {provider}')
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
