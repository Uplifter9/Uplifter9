#!/usr/bin/env python3
import argparse, json, os, shutil, sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from studio.core import json_write, probe, run

def main():
    p=argparse.ArgumentParser(description='Universal AI Video Studio'); sub=p.add_subparsers(dest='cmd',required=True)
    sub.add_parser('doctor')
    x=sub.add_parser('plan'); x.add_argument('project')
    x=sub.add_parser('render'); x.add_argument('project'); x.add_argument('--out',required=True); x.add_argument('--allow-paid',action='store_true'); x.add_argument('--refresh-media',action='store_true')
    x=sub.add_parser('import-media'); x.add_argument('spec'); x.add_argument('--out',required=True); x.add_argument('--allow-paid',action='store_true')
    x=sub.add_parser('inspect'); x.add_argument('media')
    x=sub.add_parser('puppet-build'); x.add_argument('zip'); x.add_argument('--out',required=True)
    a=p.parse_args()
    if a.cmd=='doctor':
        import importlib.util
        print(json.dumps({'executables':{k:shutil.which(k) for k in ['ffmpeg','ffprobe','espeak','espeak-ng','fluidsynth','node','chromium','blender']},'python_modules':{k:bool(importlib.util.find_spec(k)) for k in ['PIL','requests','playwright','mcp','faster_whisper']},'configured_keys':{k:bool(os.getenv(k)) for k in ['ELEVENLABS_API_KEY','ELEVENLABS_VOICE_ID','CARTESIA_API_KEY','CARTESIA_VOICE_ID']}},indent=2)); return
    if a.cmd=='puppet-build':
        from studio.puppet import build_original
        print(build_original(Path(a.zip),Path(a.out))); return
    if a.cmd=='inspect': print(json.dumps(probe(a.media),indent=2)); return
    if a.cmd=='import-media':
        from studio.media import acquire
        spec=Path(a.spec).resolve(); print(acquire(json.loads(spec.read_text()),Path(a.out).resolve(),spec.parent,a.allow_paid)); return
    from studio.pipeline import render,make_plan
    if a.cmd=='plan': print(json.dumps(make_plan(json.loads(Path(a.project).read_text(encoding='utf-8'))),ensure_ascii=False,indent=2))
    else: print(render(a.project,a.out,a.allow_paid,a.refresh_media))
if __name__=='__main__':
    try: main()
    except Exception as e: print(f'ERROR: {e}',file=sys.stderr); sys.exit(1)
