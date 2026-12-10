#!/usr/bin/env python3
"""Mechanical gate, not perceptual QA. Python 3 + ffprobe + ffmpeg."""
import argparse, json, hashlib, subprocess, struct
from pathlib import Path
from fractions import Fraction

def digest(p):
    h=hashlib.sha256()
    with open(p,'rb') as f:
        for b in iter(lambda:f.read(1024*1024),b''): h.update(b)
    return h.hexdigest()

def faststart(p):
    with open(p,'rb') as f:
        end=p.stat().st_size
        while f.tell()+8<=end:
            pos=f.tell(); n,t=struct.unpack('>I4s',f.read(8)); header=8
            if n==1:
                n=struct.unpack('>Q',f.read(8))[0]; header=16
            if n==0: n=end-pos
            if n<header or pos+n>end: return False
            if t==b'moov': return True
            if t==b'mdat': return False
            f.seek(pos+n)
    return False

def main():
    ap=argparse.ArgumentParser(); ap.add_argument('video',type=Path); ap.add_argument('--duration',type=float,required=True); ap.add_argument('--timeline',type=Path); ap.add_argument('--profile',default='vertical_hd'); ap.add_argument('--width',type=int); ap.add_argument('--height',type=int); ap.add_argument('--fps',type=Fraction); ap.add_argument('--max-bytes',type=int); ap.add_argument('--allow-intentional-repeat',action='store_true',help='Only for explicitly justified non-music edits'); a=ap.parse_args()
    profiles=json.loads((Path(__file__).resolve().parent.parent/'profiles.json').read_text())['profiles']
    if a.profile not in profiles: ap.error('unknown profile')
    profile=profiles[a.profile]; width=a.width if a.width is not None else profile['width']; height=a.height if a.height is not None else profile['height']; fps=a.fps if a.fps is not None else Fraction(profile['fps']); cap=a.max_bytes if a.max_bytes is not None else profile['max_bytes']
    if min(width,height,cap)<=0 or width%2 or height%2 or fps<=0 or a.duration<=0: ap.error('invalid dimensions, FPS, size or duration')
    p=a.video; errors=[]
    q=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_format','-show_streams','-of','json',str(p)]))
    v=next((s for s in q['streams'] if s['codec_type']=='video'),{}); audio=next((s for s in q['streams'] if s['codec_type']=='audio'),{})
    def need(cond,msg):
        if not cond: errors.append(msg)
    need((v.get('width'),v.get('height'))==(width,height),'resolution'); need(v.get('sample_aspect_ratio')=='1:1','SAR'); need(v.get('codec_name')=='h264' and v.get('pix_fmt')=='yuv420p','video codec/pixel format'); need(audio.get('codec_name')=='aac','audio codec')
    try: need(Fraction(v['avg_frame_rate'])==fps and Fraction(v['r_frame_rate'])==fps,'frame-rate metadata')
    except (KeyError,ValueError,ZeroDivisionError): errors.append('missing frame-rate metadata')
    duration=float(q['format']['duration']); need(abs(duration-a.duration)<=max(0.085,2/float(fps)),'duration (including mux padding)'); need(0<p.stat().st_size<cap,'size'); need(faststart(p),'faststart')
    d=subprocess.run(['ffmpeg','-v','error','-xerror','-i',str(p),'-map','0:v:0','-map','0:a:0','-f','null','-'],capture_output=True); need(d.returncode==0,'full decode')
    # timeline JSON: [{asset_id,path,source_start,source_end,output_start,output_end}, ...]
    if a.timeline:
        shots=json.loads(a.timeline.read_text()); ids=set(); hashes=set()
        for shot in shots:
            k=shot['asset_id']; h=digest(Path(shot['path'])); need(a.allow_intentional_repeat or (k not in ids and h not in hashes),'duplicate clip: '+str(k)); ids.add(k); hashes.add(h)
            need(shot['source_end']>shot['source_start']>=0 and shot['output_end']>shot['output_start']>=0,'invalid interval: '+str(k))
        need(bool(shots),'empty timeline')
        if shots:
            intervals=sorted((x['output_start'],x['output_end']) for x in shots); covered=0.0
            for start,end in intervals:
                need(start<=covered+1/float(fps),'timeline gap'); covered=max(covered,end)
            need(abs(covered-a.duration)<=max(0.085,2/float(fps)),'timeline coverage')
    else: errors.append('timeline not provided: uniqueness/coverage unverified')
    print(json.dumps({'mechanical_pass':not errors,'errors':errors,'profile':{'width':width,'height':height,'fps':str(fps),'max_bytes':cap},'duration':duration,'bytes':p.stat().st_size,'sha256':digest(p),'perceptual_QA':'required separately: actual CFR timestamps, motion, near-duplicates, lip-sync, captions, logos, sound'},indent=2)); return int(bool(errors))
if __name__=='__main__': raise SystemExit(main())
