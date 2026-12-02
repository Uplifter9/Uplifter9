"""Install optional engines in compatible Python venv, report real status."""
import argparse,importlib.util,subprocess,sys,os,json,shutil
from pathlib import Path
p=argparse.ArgumentParser();p.add_argument('--models',nargs='+',default=['htdemucs','htdemucs_6s','htdemucs_ft']);p.add_argument('--skip-pip',action='store_true');a=p.parse_args();root=Path(__file__).resolve().parents[1];results={}
def attempt(name,args):
    try: subprocess.run(args,check=True);results[name]='completed'
    except Exception as e:results[name]='failed: '+str(e)
if not a.skip_pip:
    for package in ['demucs==4.0.1','basic-pitch','mcp','playwright','faster-whisper','soundfile','pretty-midi']:
        attempt(package,[sys.executable,'-m','pip','install','--retries','1','--timeout','15',package])
if importlib.util.find_spec('playwright'):attempt('chromium',[sys.executable,'-m','playwright','install','chromium']) if not a.skip_pip else None
for model in a.models:
    if model not in ('htdemucs','htdemucs_6s','htdemucs_ft'):raise ValueError('Unknown model')
    attempt(model,[sys.executable,'-c',f'from demucs.pretrained import get_model; m=get_model({model!r}); print(m.sources)'])
results['blender']=shutil.which('blender') or 'install Blender separately from official distribution'
results['musetalk']='Use install/MuseTalk_Colab.ipynb on supported GPU; requires separate dependencies/checkpoints'
results['android_sdk']=os.getenv('ANDROID_HOME') or 'Install Android SDK + Gradle 8.9 + JDK17'
print(json.dumps(results,indent=2));sys.exit(1 if any(v.startswith('failed:') for v in results.values()) else 0)
