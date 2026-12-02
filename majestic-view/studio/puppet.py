"""Use the user's own copy of the source kit; no third-party code redistributed."""
from pathlib import Path
import zipfile,sys,stat
from .core import run

def build_original(zip_path,out):
    out=out.resolve(); out.mkdir(parents=True,exist_ok=True)
    with zipfile.ZipFile(zip_path) as z:
        if sum(x.file_size for x in z.infolist())>100_000_000: raise ValueError('Archive too large')
        for x in z.infolist():
            if not (out/x.filename).resolve().is_relative_to(out) or stat.S_ISLNK(x.external_attr>>16): raise ValueError('Unsafe archive entry')
        z.extractall(out)
    kit=out/'cardboard-puppet-kit'/'06_Edit'/'cardboard_puppet'
    import subprocess
    for mode in ['storyboard','player','vertical']:
        subprocess.run([sys.executable,'build.py',mode],cwd=kit,check=True)
    return str(kit)
