"""Non-destructive audio lab. Local DSP and optional model workers."""
import sys, math, subprocess, wave, json
from pathlib import Path
import numpy as np
from .core import ff,run,duration,json_write,safe_name
STEMS=('vocals','drums','bass','other','guitar','piano')

def write_wav(path,x,sr=24000):
    x=np.asarray(x); x=np.clip(x,-.999,.999)
    with wave.open(str(path),'wb') as w:
        w.setnchannels(1 if x.ndim==1 else x.shape[1]); w.setsampwidth(2);w.setframerate(sr);w.writeframes((x*32767).astype('<i2').tobytes())
    return Path(path)

def split(source,out,model='htdemucs',device='cpu'):
    if model not in ('htdemucs','htdemucs_ft','htdemucs_6s'):raise ValueError('Unknown Demucs model')
    if device not in ('cpu','cuda','mps'):raise ValueError('Unknown device')
    source=Path(source).resolve();out=Path(out).resolve();out.mkdir(parents=True,exist_ok=True)
    # Demucs requires a separately installed model and may download weights on first run.
    normalized=out/'source.wav';ff('-i',source,'-vn','-ar','44100','-ac','2',normalized);source=normalized
    import torch, soundfile as sf
    from demucs.pretrained import get_model
    from demucs.apply import apply_model
    net=get_model(model).to(device).eval()
    data,sr=sf.read(str(source),dtype='float32',always_2d=True)
    x=torch.from_numpy(data.T).to(device); ref=x.mean(0); mean=ref.mean(); std=ref.std().clamp_min(1e-8)
    with torch.inference_mode(): separated=apply_model(net,((x-mean)/std)[None],device=device,shifts=0,split=True,overlap=.25,progress=False)[0]*std+mean
    stems={}
    for name,y in zip(net.sources,separated):
        dest=out/(name+'.wav'); sf.write(str(dest),y.detach().cpu().numpy().T,sr,subtype='FLOAT');stems[name]=str(dest)
    if not all(n in stems for n in STEMS[:4]):raise RuntimeError('Missing separated stems')
    json_write(out/'stems.json',{'method':model,'stems':stems,'source':str(source)});return stems

def combine(stems,gains,target):
    if not stems or len(stems)!=len(gains) or len(stems)>16:raise ValueError('Select 1–16 tracks')
    if any(not math.isfinite(float(g)) or not 0<=float(g)<=2 for g in gains):raise ValueError('Gain 0–2')
    args=[];filters=[]
    for i,(p,g) in enumerate(zip(stems,gains)):
        args+=['-i',str(p)];filters.append(f'[{i}:a]aresample=48000,aformat=channel_layouts=stereo,volume={float(g)}[s{i}]')
    filters.append(''.join(f'[s{i}]' for i in range(len(stems)))+f'amix=inputs={len(stems)}:duration=longest:normalize=0,alimiter=limit=0.98:latency=1:level=0[a]')
    ff(*args,'-filter_complex',';'.join(filters),'-map','[a]','-c:a','pcm_s24le',target);return Path(target)

def midi_from_audio(source,target,engine='mono'):
    import pretty_midi as pm
    if engine=='basic_pitch':
        from basic_pitch.inference import predict
        _,midi,_=predict(str(source));midi.write(str(target));return Path(target)
    if engine!='mono':raise ValueError('Unknown transcription engine')
    sr=16000;n=2048;hop=320
    x=np.frombuffer(run(['ffmpeg','-v','error','-i',source,'-vn','-ac','1','-ar',str(sr),'-f','f32le','-']),dtype='<f4');win=np.hanning(n)
    midi=pm.PrettyMIDI();ins=pm.Instrument(0);active=None;start=0;last=0
    def close(end):
        if active is not None and end-start>=.07:ins.notes.append(pm.Note(85,active,start,end))
    for i in range(0,max(0,len(x)-n+1),hop):
        a=x[i:i+n];t=i/sr;note=None
        if np.sqrt(np.mean(a*a))>.008:
            spec=np.abs(np.fft.rfft(a*win,n=8192));lo=math.ceil(55*8192/sr);hi=math.floor(1800*8192/sr);k=lo+int(np.argmax(spec[lo:hi]));
            v=np.log(np.maximum(spec[k-1:k+2],1e-12));den=v[0]-2*v[1]+v[2];delta=.5*(v[0]-v[2])/den if abs(den)>1e-8 else 0
            f=(k+delta)*sr/8192;note=int(np.clip(round(69+12*math.log2(f/440)),0,127))
        if note!=active:close(t);active=note;start=t
        last=t+hop/sr
    close(min(len(x)/sr,last));midi.instruments.append(ins);midi.write(str(target));return Path(target)

def edit_midi(source,target,transpose=0,tempo=1,program=None,velocity=1,tracks=None):
    import pretty_midi as pm
    if not -24<=transpose<=24 or not .5<=tempo<=2 or not 0<=velocity<=2:raise ValueError('Invalid edit range')
    m=pm.PrettyMIDI(str(source));out=pm.PrettyMIDI(initial_tempo=120*tempo)
    for idx,i in enumerate(m.instruments):
        if tracks is not None and idx not in tracks:continue
        j=pm.Instrument(i.program if program is None else int(program),is_drum=i.is_drum,name=i.name)
        for n in i.notes:j.notes.append(pm.Note(max(1,min(127,round(n.velocity*velocity))),n.pitch if i.is_drum else max(0,min(127,n.pitch+transpose)),n.start/tempo,n.end/tempo))
        for b in i.pitch_bends:j.pitch_bends.append(pm.PitchBend(b.pitch,b.time/tempo))
        for c in i.control_changes:j.control_changes.append(pm.ControlChange(c.number,c.value,c.time/tempo))
        out.instruments.append(j)
    out.write(str(target));return Path(target)

def midi_audio(source,target,engine='local'):
    import pretty_midi as pm
    m=pm.PrettyMIDI(str(source));sr=24000
    if engine=='soundfont':
        import os
        sf=os.environ.get('MV_SOUNDFONT');
        if not sf:raise ValueError('Set MV_SOUNDFONT to licensed local SF2 file')
        subprocess.run(['fluidsynth','-ni',sf,str(source),'-F',str(target),'-r',str(sr)],check=True);return Path(target)
    if engine!='local':raise ValueError('Unknown synth')
    end=m.get_end_time();
    if not 0<end<=7200:raise ValueError('MIDI empty or too long')
    x=np.zeros(int((end+.3)*sr),np.float32);rng=np.random.default_rng(42)
    for i in m.instruments:
        for n in i.notes:
            a=int(n.start*sr);b=min(len(x),int((n.end+.06)*sr));t=np.arange(b-a)/sr;length=n.end-n.start
            env=np.minimum(1,t/.015)*np.minimum(1,np.maximum(0,length+.06-t)/.06);f=440*2**((n.pitch-69)/12);p=i.program//8
            if i.is_drum:y=rng.normal(0,.4,len(t))*np.exp(-t*20)
            else:
                y=np.sin(2*np.pi*f*t)+(.12+.04*(p%5))*np.sin(4*np.pi*f*t)+(.05*(p%4))*np.sin(6*np.pi*f*t)
                if p%3==0:y*=np.exp(-t*.8)
            x[a:b]+=(.15*n.velocity/127*y*env).astype(np.float32)
    peak=np.max(np.abs(x));return write_wav(target,x/max(1,peak/.95),sr)

def info_midi(path):
    import pretty_midi as pm
    m=pm.PrettyMIDI(str(path));return {'seconds':float(m.get_end_time()),'tracks':[{'index':i,'name':x.name,'program':int(x.program),'drums':x.is_drum,'notes':len(x.notes)} for i,x in enumerate(m.instruments)]}
