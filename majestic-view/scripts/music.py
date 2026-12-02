import argparse,json,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from studio.majestic import *
from studio.pipeline import render
p=argparse.ArgumentParser();p.add_argument('--audio');p.add_argument('--topic',default='Majestic View');p.add_argument('--lyrics',default='');p.add_argument('--genre',default='uplifting psychedelic trance');p.add_argument('--out',required=True);p.add_argument('--ratio',default='9:16');p.add_argument('--resolution',type=int,default=480);p.add_argument('--style',default='cinema3d');p.add_argument('--route',choices=['mcp','api','browser']);p.add_argument('--config');p.add_argument('--allow-paid',action='store_true');a=p.parse_args(); out=Path(a.out).resolve();out.mkdir(parents=True,exist_ok=True);c=creative(a.topic,a.genre,a.lyrics);json_write(out/'creative.json',c);print(json.dumps(c,ensure_ascii=False),flush=True)
if a.route:
    if not a.config: p.error('--config required for external route')
    audio=provider_media(json.loads(Path(a.config).read_text()),'suno',a.route,{**c,'prompt':c['concept']},out/'suno.media',a.allow_paid)
elif a.audio: audio=a.audio
else: p.error('Provide --audio or configured --route; no fake Suno generation')
project=music_project(audio,out,a.ratio,a.resolution,24,5,a.style,c['title']); master=render(project,out);json_write(out/'hook.json',export_hook(master,out/'hook.mp4'));print(master)
