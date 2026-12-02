"""Run inside supported Python 3.10/3.11 venv; downloads official Demucs model."""
import argparse,subprocess,sys
p=argparse.ArgumentParser();p.add_argument('--models',nargs='+',default=['htdemucs'],choices=['htdemucs','htdemucs_ft','htdemucs_6s']);p.add_argument('--basic-pitch',action='store_true');p.add_argument('--mcp',action='store_true');a=p.parse_args()
subprocess.check_call([sys.executable,'-m','pip','install','demucs==4.0.1','soundfile'])
if a.basic_pitch:subprocess.check_call([sys.executable,'-m','pip','install','basic-pitch'])
if a.mcp:subprocess.check_call([sys.executable,'-m','pip','install','mcp','playwright']);subprocess.check_call([sys.executable,'-m','playwright','install','chromium'])
from demucs.pretrained import get_model
for n in a.models:
 m=get_model(n);print('Loaded',n,m.sources)
