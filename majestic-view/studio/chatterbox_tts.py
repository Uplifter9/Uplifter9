"""Built-in, offline, realistic voice: Chatterbox Multilingual (Resemble AI, open source, MIT) — Hebrew included (language_id "he").
* Runs on the engine's own computer (GPU if there is one, otherwise CPU — slower, but works). No internet after the first model download.
* Optional "your own voice": a short clean sample (5–15 s) of the user's own voice for zero-shot cloning — only their own voice,
  confirmed by them (never someone else's voice without consent).
* Install from the app (one button): pip install chatterbox-tts. The weights (~2 GB) download once from Hugging Face.
API used (from the project's model card): ChatterboxMultilingualTTS.from_pretrained(device=...) and
model.generate(text, language_id=..., audio_prompt_path=..., exaggeration=..., cfg_weight=...) -> waveform tensor, model.sr.
Note: Resemble retired Chatterbox commercially in 2026; it stays available as open source.
"""
import importlib.util, json, os, re, subprocess, sys, threading, time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STATE_FILE = Path(os.getenv('MV_CHATTERBOX_STATE', str(ROOT / 'providers' / 'chatterbox.json')))
LANGS = {'ar', 'da', 'de', 'el', 'en', 'es', 'fi', 'fr', 'he', 'hi', 'it', 'ja', 'ko', 'ms', 'nl', 'no', 'pl', 'pt', 'ru', 'sv', 'sw', 'tr', 'zh'}
_model = None; _lock = threading.Lock()
INSTALL = {'state': 'idle', 'error': '', 't': 0}


def installed():
    return importlib.util.find_spec('chatterbox') is not None


def settings():
    try: return json.loads(STATE_FILE.read_text()) if STATE_FILE.is_file() else {}
    except Exception: return {}


def save_settings(**kw):
    d = {**settings(), **{k: v for k, v in kw.items() if v is not None}}
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True); STATE_FILE.write_text(json.dumps(d, ensure_ascii=False)); return d


def enabled():
    """Used for narration when installed and not switched off by the user."""
    return installed() and settings().get('enabled', True)


def cache_key():
    s = settings(); return [enabled(), bool(s.get('use_own_voice')), s.get('ref') and os.path.getmtime(s['ref']) if s.get('ref') and os.path.isfile(s['ref']) else None, s.get('exaggeration'), s.get('cfg_weight')]


def status():
    s = settings(); dev = None
    if installed():
        try:
            import torch
            dev = 'cuda' if torch.cuda.is_available() else 'mps' if getattr(torch.backends, 'mps', None) and torch.backends.mps.is_available() else 'cpu'
        except Exception: dev = 'cpu'
    return {'installed': installed(), 'enabled': enabled(), 'device': dev, 'loaded': _model is not None, 'install': dict(INSTALL),
            'own_voice': bool(s.get('ref') and Path(s['ref']).is_file()), 'exaggeration': s.get('exaggeration', 0.5)}


def install():
    """pip install chatterbox-tts in the background (several GB with PyTorch). Engine computer only."""
    if INSTALL['state'] == 'running': return INSTALL
    def run():
        INSTALL.update(state='running', error='', t=time.time())
        r = subprocess.run([sys.executable, '-m', 'pip', 'install', '-q', 'chatterbox-tts'], capture_output=True, text=True, timeout=7200)
        if r.returncode: INSTALL.update(state='error', error=((r.stderr or r.stdout).strip().splitlines() or ['ההתקנה נכשלה'])[-1][:300])
        else: importlib.invalidate_caches(); INSTALL.update(state='done')
    threading.Thread(target=run, daemon=True).start(); return INSTALL


def _device():
    import torch
    if torch.cuda.is_available(): return 'cuda'
    if getattr(torch.backends, 'mps', None) and torch.backends.mps.is_available(): return 'mps'
    return 'cpu'


def model():
    global _model
    with _lock:
        if _model is None:
            if not installed(): raise RuntimeError('הקול המובנה (Chatterbox) לא מותקן. בחיבורים ← "קול עברי מובנה" ← התקן.')
            from chatterbox.mtl_tts import ChatterboxMultilingualTTS
            _model = ChatterboxMultilingualTTS.from_pretrained(device=_device())
        return _model


def chunks(text, limit=240):
    """Short sentences sound best; split on sentence ends, then on commas, never mid-word."""
    parts = [p.strip() for p in re.split(r'(?<=[.!?…׃])\s+|\n+', text or '') if p.strip()]; out = []
    for p in parts:
        while len(p) > limit:
            cut = max(p.rfind(',', 0, limit), p.rfind(' ', 0, limit)); cut = cut if cut > 40 else limit
            out.append(p[:cut + 1].strip()); p = p[cut + 1:].strip()
        if p: out.append(p)
    return out


def synthesize(text, language, target, ref=None, exaggeration=None, cfg_weight=None):
    """Writes a WAV to target. ref: path of the user's own voice sample (optional)."""
    lang = (language or 'he')[:2].lower()
    if lang not in LANGS: raise ValueError(f'הקול המובנה לא תומך בשפה {lang}')
    s = settings(); ref = ref or (s.get('ref') if s.get('use_own_voice') else None)
    if ref and not Path(ref).is_file(): ref = None
    ex = float(exaggeration if exaggeration is not None else s.get('exaggeration', 0.5)); cw = float(cfg_weight if cfg_weight is not None else s.get('cfg_weight', 0.5))
    m = model(); import torch, torchaudio
    pieces = []; gap = torch.zeros(1, int(m.sr * 0.18))
    for part in chunks(text):
        kw = {'language_id': lang, 'exaggeration': max(0.25, min(1.5, ex)), 'cfg_weight': max(0.0, min(1.0, cw))}
        if ref: kw['audio_prompt_path'] = str(ref)
        wav = m.generate(part, **kw)
        wav = wav if wav.dim() == 2 else wav.unsqueeze(0)
        pieces += [wav.cpu(), gap]
    if not pieces: raise ValueError('אין טקסט לקריינות')
    torchaudio.save(str(target), torch.cat(pieces[:-1], dim=1), m.sr)
    return target


def set_own_voice(src, consent):
    """The user's own voice sample (5–30 s). consent must be True: it is their own voice."""
    if consent is not True: raise PermissionError('אפשר להשתמש רק בקול שלכם, באישורכם')
    from .core import probe
    d = float(probe(src)['format'].get('duration') or 0)
    if not 4 <= d <= 40: raise ValueError('דגימת קול צריכה להיות באורך 5–30 שניות')
    dest = STATE_FILE.parent / 'own_voice.wav'; dest.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-y', '-i', str(src), '-t', '30', '-ac', '1', '-ar', '24000', str(dest)], check=True, timeout=120)
    os.chmod(dest, 0o600); save_settings(ref=str(dest), use_own_voice=True); return status()
