"""Original deterministic ambient loop and RMS analysis, no third-party audio."""
import math, wave, array, sys
from .core import run

def make_music(path,seconds=12,sr=24000):
    out=array.array('h'); chords=[(130.81,164.81,196.0),(110.0,130.81,164.81),(87.31,130.81,174.61),(98.0,146.83,196.0)]
    for i in range(int(seconds*sr)):
        t=i/sr; phase=(t%3)/3; c=chords[int(t/3)%4]; fade=min(1,phase*15,(1-phase)*15); pad=sum(math.sin(math.tau*f*t)*.045+math.sin(math.tau*f*2*t)*.012 for f in c)*fade
        beat=t%.5; kick=.12*math.exp(-beat*18)*math.sin(math.tau*(55*beat+3*(1-math.exp(-beat*30))))
        out.append(round(32767*(pad+kick)))
    if sys.byteorder!='little': out.byteswap()
    with wave.open(str(path),'wb') as w: w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr); w.writeframes(out.tobytes())

def envelope(path):
    raw=run(['ffmpeg','-v','error','-i',path,'-vn','-ac','1','-ar','4000','-f','s16le','-']); a=array.array('h'); a.frombytes(raw)
    if sys.byteorder!='little': a.byteswap()
    step=200; values=[math.sqrt(sum(x*x for x in a[i:i+step])/max(1,len(a[i:i+step]))) for i in range(0,len(a),step)]
    peak=max(values or [1]) or 1
    return lambda t: values[int(t*20)%len(values)]/peak if values else 0
