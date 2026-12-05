"""Local connection store: enter an API key / MCP server once, connect a browser account once — it stays.

* Secrets (API keys) live in providers/secrets.local.json (file mode 600, git-ignored) and are loaded
  into the process environment at start-up. They are never returned to the browser UI — only "set / not set".
* Non-secret choices (active AI model, MCP servers, preferred route per service) live in
  providers/connections.local.json.
"""
import json, os, re, stat, threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SECRETS = Path(os.getenv('MV_SECRETS', str(ROOT / 'providers' / 'secrets.local.json')))
CONN = Path(os.getenv('MV_CONNECTIONS', str(ROOT / 'providers' / 'connections.local.json')))
_lock = threading.Lock()

# Every service the UI knows: kind, Hebrew label, env var for its key, website / login page, and which routes it can use.
SERVICES = {
    # AI models (script writing, storyboard, chat edits, autonomous browser brain)
    'claude':   {'kind': 'llm', 'name': 'Claude (Anthropic)', 'env': 'ANTHROPIC_API_KEY', 'site': 'https://console.anthropic.com/settings/keys', 'routes': ['api', 'mcp']},
    'openai':   {'kind': 'llm', 'name': 'ChatGPT (OpenAI)', 'env': 'OPENAI_API_KEY', 'site': 'https://platform.openai.com/api-keys', 'routes': ['api']},
    'gemini':   {'kind': 'llm', 'name': 'Gemini (Google)', 'env': 'GEMINI_API_KEY', 'site': 'https://aistudio.google.com/apikey', 'routes': ['api']},
    'grok':     {'kind': 'llm', 'name': 'Grok (xAI)', 'env': 'XAI_API_KEY', 'site': 'https://console.x.ai/', 'routes': ['api']},
    'openrouter': {'kind': 'llm', 'name': 'OpenRouter (מודלים רבים)', 'env': 'OPENROUTER_API_KEY', 'site': 'https://openrouter.ai/keys', 'routes': ['api']},
    'ollama':   {'kind': 'llm', 'name': 'Ollama (מקומי, חינם)', 'env': None, 'site': 'https://ollama.com/download', 'routes': ['api']},
    # Video generators
    'veo':      {'kind': 'video', 'name': 'Google Veo / Flow', 'env': 'GEMINI_API_KEY', 'site': 'https://labs.google/fx/tools/flow', 'login': 'https://labs.google/fx/tools/flow', 'domain': 'labs.google', 'routes': ['browser', 'mcp', 'api']},
    'kling':    {'kind': 'video', 'name': 'Kling', 'env': 'KLING_API_KEY', 'site': 'https://klingai.com/', 'login': 'https://klingai.com/', 'domain': 'klingai.com', 'routes': ['browser', 'mcp', 'api']},
    'runway':   {'kind': 'video', 'name': 'Runway', 'env': 'RUNWAY_API_KEY', 'site': 'https://app.runwayml.com/', 'login': 'https://app.runwayml.com/login', 'domain': 'runwayml.com', 'routes': ['browser', 'mcp', 'api']},
    'minimax':  {'kind': 'video', 'name': 'MiniMax Hailuo', 'env': 'MINIMAX_API_KEY', 'site': 'https://hailuoai.video/', 'login': 'https://hailuoai.video/', 'domain': 'hailuoai.video', 'routes': ['browser', 'mcp', 'api']},
    'luma':     {'kind': 'video', 'name': 'Luma Dream Machine', 'env': 'LUMA_API_KEY', 'site': 'https://dream-machine.lumalabs.ai/', 'login': 'https://dream-machine.lumalabs.ai/', 'domain': 'lumalabs.ai', 'routes': ['browser', 'mcp', 'api']},
    'pika':     {'kind': 'video', 'name': 'Pika', 'env': 'PIKA_API_KEY', 'site': 'https://pika.art/', 'login': 'https://pika.art/login', 'domain': 'pika.art', 'routes': ['browser', 'mcp']},
    'meta':     {'kind': 'video', 'name': 'Meta AI', 'env': None, 'site': 'https://www.meta.ai/', 'login': 'https://www.meta.ai/', 'domain': 'meta.ai', 'routes': ['browser', 'mcp']},
    'sora':     {'kind': 'video', 'name': 'Sora (OpenAI)', 'env': 'OPENAI_API_KEY', 'site': 'https://sora.com/', 'login': 'https://sora.com/', 'domain': 'sora.com', 'routes': ['browser', 'mcp', 'api']},
    'grok_imagine': {'kind': 'video', 'name': 'Grok Imagine', 'env': 'XAI_API_KEY', 'site': 'https://grok.com/imagine', 'login': 'https://grok.com/', 'domain': 'grok.com', 'routes': ['browser', 'mcp']},
    # Model hubs / more video services, reached through their official MCP servers (sign in with your own account)
    'fal':      {'kind': 'video', 'name': 'fal (Kling, Veo, MiniMax, Luma ועוד)', 'env': 'FAL_KEY', 'site': 'https://fal.ai/', 'routes': ['mcp']},
    'replicate': {'kind': 'video', 'name': 'Replicate (מודלים רבים)', 'env': 'REPLICATE_API_TOKEN', 'site': 'https://replicate.com/', 'routes': ['mcp']},
    'heygen':   {'kind': 'video', 'name': 'HeyGen (אווטארים)', 'env': None, 'site': 'https://www.heygen.com/', 'routes': ['mcp']},
    'higgsfield': {'kind': 'video', 'name': 'Higgsfield', 'env': None, 'site': 'https://higgsfield.ai/', 'routes': ['mcp']},
    # Images
    'midjourney': {'kind': 'image', 'name': 'Midjourney', 'env': None, 'site': 'https://www.midjourney.com/', 'login': 'https://www.midjourney.com/', 'domain': 'midjourney.com', 'routes': ['browser'],
                   'warning': 'תנאי השימוש של Midjourney אוסרים אוטומציה של החשבון. השימוש בדפדפן האוטונומי כאן באחריותך.'},
    'ideogram': {'kind': 'image', 'name': 'Ideogram', 'env': 'IDEOGRAM_API_KEY', 'site': 'https://ideogram.ai/', 'login': 'https://ideogram.ai/login', 'domain': 'ideogram.ai', 'routes': ['browser', 'api', 'mcp']},
    'leonardo': {'kind': 'image', 'name': 'Leonardo', 'env': 'LEONARDO_API_KEY', 'site': 'https://app.leonardo.ai/', 'login': 'https://app.leonardo.ai/', 'domain': 'leonardo.ai', 'routes': ['browser', 'api', 'mcp']},
    # Music / voice / sound
    'suno':     {'kind': 'music', 'name': 'Suno', 'env': None, 'site': 'https://suno.com/create', 'login': 'https://suno.com/create', 'domain': 'suno.com', 'routes': ['browser', 'mcp']},
    'udio':     {'kind': 'music', 'name': 'Udio', 'env': None, 'site': 'https://www.udio.com/', 'login': 'https://www.udio.com/', 'domain': 'udio.com', 'routes': ['browser']},
    'elevenlabs': {'kind': 'voice', 'name': 'ElevenLabs (קול, מוזיקה, אפקטים)', 'env': 'ELEVENLABS_API_KEY', 'site': 'https://elevenlabs.io/app/settings/api-keys', 'login': 'https://elevenlabs.io/app', 'domain': 'elevenlabs.io', 'routes': ['api', 'browser', 'mcp']},
    'cartesia': {'kind': 'voice', 'name': 'Cartesia', 'env': 'CARTESIA_API_KEY', 'site': 'https://play.cartesia.ai/keys', 'login': 'https://play.cartesia.ai/', 'domain': 'cartesia.ai', 'routes': ['api', 'mcp']},
    # Free stock
    'pexels':   {'kind': 'stock', 'name': 'Pexels (תמונות/וידאו חינם)', 'env': 'PEXELS_API_KEY', 'site': 'https://www.pexels.com/api/', 'routes': ['api']},
}

def _read(path):
    try: return json.loads(path.read_text(encoding='utf-8')) if path.is_file() else {}
    except Exception: return {}

def _write(path, data, private=False):
    path.parent.mkdir(parents=True, exist_ok=True); tmp = path.with_suffix('.tmp')
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')
    if private: os.chmod(tmp, stat.S_IRUSR | stat.S_IWUSR)
    tmp.replace(path)

def load_into_env():
    """Called once at server start: secrets file -> os.environ (existing env vars win)."""
    for k, v in _read(SECRETS).items():
        if isinstance(v, str) and v and not os.environ.get(k): os.environ[k] = v

def set_secret(service, value):
    s = SERVICES.get(service)
    if not s or not s.get('env'): raise ValueError('לשירות הזה אין מפתח API')
    value = (value or '').strip()
    if not value or len(value) > 500 or not re.fullmatch(r'[\x21-\x7e]+', value): raise ValueError('מפתח לא תקין')
    with _lock:
        data = _read(SECRETS); data[s['env']] = value; _write(SECRETS, data, private=True)
    os.environ[s['env']] = value

def set_env_secret(env, value):
    """Store a secret under its env-var name (used by browser backends). Validation is done by the caller."""
    if not re.fullmatch(r'[A-Z][A-Z0-9_]{2,60}', env or '') or not value: raise ValueError('מפתח לא תקין')
    with _lock:
        data = _read(SECRETS); data[env] = value; _write(SECRETS, data, private=True)
    os.environ[env] = value

def remove_env_secret(env):
    with _lock:
        data = _read(SECRETS); data.pop(env, None); _write(SECRETS, data, private=True)
    os.environ.pop(env, None)

def remove_secret(service):
    s = SERVICES.get(service)
    if not s or not s.get('env'): return
    with _lock:
        data = _read(SECRETS); data.pop(s['env'], None); _write(SECRETS, data, private=True)
    os.environ.pop(s['env'], None)

def get():
    return _read(CONN)

def update(**changes):
    with _lock:
        data = _read(CONN); data.update(changes); _write(CONN, data); return data

def set_service(service, **fields):
    if service not in SERVICES: raise ValueError('שירות לא מוכר')
    with _lock:
        data = _read(CONN); svc = data.setdefault('services', {}).setdefault(service, {}); svc.update(fields); _write(CONN, data); return svc

def service_state(service):
    return get().get('services', {}).get(service, {})

def has_key(service):
    env = SERVICES.get(service, {}).get('env'); return bool(env and os.environ.get(env))

def summary(browser_status=None):
    """Public status (no secrets) for the UI."""
    conn = get(); out = []
    for sid, s in SERVICES.items():
        st = conn.get('services', {}).get(sid, {})
        routes = {}
        if 'api' in s['routes']: routes['api'] = bool(s['env'] is None and sid == 'ollama') or has_key(sid)
        if 'mcp' in s['routes']: routes['mcp'] = bool(st.get('mcp', {}).get('enabled'))
        if 'browser' in s['routes']: routes['browser'] = bool((browser_status or {}).get(sid, {}).get('connected'))
        out.append({'id': sid, 'kind': s['kind'], 'name': s['name'], 'site': s['site'], 'routes': routes, 'preferred': st.get('route'), 'warning': s.get('warning'),
                    'model': st.get('model'), 'can_key': bool(s.get('env')), 'can_browser': 'browser' in s['routes'], 'can_mcp': 'mcp' in s['routes']})
    return {'services': out, 'llm': conn.get('llm'), 'default_route': conn.get('default_route', 'auto'), 'video_provider': conn.get('video_provider')}


def _load_custom_mcp():
    """Custom MCP servers the user added (studio/mcp_hub.add_custom) are services too."""
    f = Path(os.getenv('MV_MCP_CUSTOM', str(ROOT / 'providers' / 'mcp_custom.json')))
    try: data = json.loads(f.read_text(encoding='utf-8')) if f.is_file() else {}
    except Exception: data = {}
    for sid, p in data.items(): SERVICES.setdefault(sid, {'kind': p.get('kind') if p.get('kind') != 'tool' else 'video', 'name': p.get('name', sid), 'routes': ['mcp'], 'custom': True})


_load_custom_mcp()
