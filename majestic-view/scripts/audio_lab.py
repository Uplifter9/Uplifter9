import argparse,sys,json
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from studio.audio_lab import *
p=argparse.ArgumentParser();s=p.add_subparsers(dest='cmd',required=True)
a=s.add_parser('split');a.add_argument('source');a.add_argument('out');a.add_argument('--model',default='htdemucs');a.add_argument('--device',default='cpu')
a=s.add_parser('mix');a.add_argument('out');a.add_argument('tracks',nargs='+');a.add_argument('--gains',nargs='+',type=float)
a=s.add_parser('to-midi');a.add_argument('source');a.add_argument('out');a.add_argument('--engine',default='mono')
a=s.add_parser('edit-midi');a.add_argument('source');a.add_argument('out');a.add_argument('--transpose',type=int,default=0);a.add_argument('--tempo',type=float,default=1);a.add_argument('--program',type=int);a.add_argument('--velocity',type=float,default=1)
a=s.add_parser('to-audio');a.add_argument('source');a.add_argument('out');a.add_argument('--engine',default='local')
a=p.parse_args();v=vars(a).copy();v.pop('cmd');c=a.cmd
if c=='split':r=split(a.source,a.out,a.model,a.device)
elif c=='mix':r=combine(a.tracks,a.gains or [1]*len(a.tracks),a.out)
elif c=='to-midi':r=midi_from_audio(a.source,a.out,a.engine)
elif c=='edit-midi':r=edit_midi(a.source,a.out,a.transpose,a.tempo,a.program,a.velocity)
else:r=midi_audio(a.source,a.out,a.engine)
print(json.dumps(r,default=str))
