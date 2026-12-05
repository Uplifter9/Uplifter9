"""MCP hub: connect each service through its official MCP server, sign in with the user's own account
(OAuth, in the provider's own page), discover its tools, and use them to generate media.

* Presets: studio/mcp_presets.json (official servers only; services without one say so).
* OAuth: the MCP SDK's OAuthClientProvider (server metadata discovery, dynamic client registration,
  PKCE). The sign-in page is opened for the user; the provider redirects back to this engine at
  /api/mcp/callback. Tokens are kept in providers/mcp_tokens/<service>.json (mode 600), never sent
  to the UI or logged. No password is ever seen by the studio.
* Generation is generic: pick the service's generation tool (or the one the user chose), fill its
  input schema from the shot (prompt / duration / aspect ratio), call it, then find the media URL in
  the result — polling the service's status tool when the first answer is only a job id.
"""
import asyncio, json, os, re, secrets, stat, threading, time
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
PRESETS = json.loads((Path(__file__).with_name('mcp_presets.json')).read_text(encoding='utf-8'))['presets']
TOKENS = Path(os.getenv('MV_MCP_TOKENS', str(ROOT / 'providers' / 'mcp_tokens')))
PENDING = {}            # state -> {'service', 'auth_url', 'loop', 'future', 't'}
FLOWS = {}              # service -> {'state': 'waiting_signin'|'connected'|'error', ...}
_lock = threading.Lock()
MEDIA_RX = re.compile(r'https://[^\s"\'<>]+?\.(?:mp4|mov|webm|m4v|mp3|wav|m4a|ogg|png|jpe?g|webp)(?:\?[^\s"\'<>]*)?', re.I)
ID_KEYS = ('task_id', 'taskId', 'generation_id', 'generationId', 'prediction_id', 'request_id', 'requestId', 'job_id', 'jobId', 'video_id', 'id')


def _schema(t):
    return getattr(t, 'input_schema', None) or getattr(t, 'inputSchema', None) or {}


def preset(service):
    return PRESETS.get(service)


def listing(conn_services=None):
    """Public view for the UI: per service, the official server (or why there is none) and its connection state."""
    out = []
    for sid, p in PRESETS.items():
        st = (conn_services or {}).get(sid, {}).get('mcp', {})
        out.append({'id': sid, 'name': p['name'], 'kind': p['kind'], 'url': p.get('url'), 'transport': p.get('transport'), 'auth': p.get('auth'),
                    'reason': p.get('reason'), 'note': p.get('note'), 'source': p.get('source'), 'stdio': bool(p.get('stdio')),
                    'connected': bool(st.get('enabled') and st.get('hub')), 'tools': len(st.get('tools') or []), 'tool': st.get('tool'),
                    'flow': {k: v for k, v in FLOWS.get(sid, {}).items() if k in ('state', 'error', 't')}})
    return out


# ---------- token storage (mode 600) ----------
class FileStore:
    def __init__(self, service):
        self.path = TOKENS / f'{service}.json'
    def _read(self):
        try: return json.loads(self.path.read_text()) if self.path.is_file() else {}
        except Exception: return {}
    def _write(self, d):
        TOKENS.mkdir(parents=True, exist_ok=True); os.chmod(TOKENS, stat.S_IRWXU)
        tmp = self.path.with_suffix('.tmp'); tmp.write_text(json.dumps(d)); os.chmod(tmp, stat.S_IRUSR | stat.S_IWUSR); tmp.replace(self.path)
    async def get_tokens(self):
        from mcp.shared.auth import OAuthToken
        d = self._read().get('tokens'); return OAuthToken(**d) if d else None
    async def set_tokens(self, tokens):
        d = self._read(); d['tokens'] = tokens.model_dump(mode='json', exclude_none=True); d['saved'] = time.time(); self._write(d)
    async def get_client_info(self):
        from mcp.shared.auth import OAuthClientInformationFull
        d = self._read().get('client'); return OAuthClientInformationFull(**d) if d else None
    async def set_client_info(self, info):
        d = self._read(); d['client'] = info.model_dump(mode='json', exclude_none=True); self._write(d)
    def has_tokens(self):
        return bool(self._read().get('tokens'))
    def clear(self):
        if self.path.exists(): self.path.unlink()


def _oauth(service, url, redirect_uri, interactive):
    from mcp.client.auth import OAuthClientProvider
    from mcp.shared.auth import OAuthClientMetadata, AuthorizationCodeResult
    loop = asyncio.get_running_loop()

    async def redirect_handler(auth_url):
        if not interactive: raise PermissionError('צריך להתחבר מחדש לשירות (חלון ההתחברות לא נפתח באמצע הפקה)')
        state = (re.search(r'[?&]state=([^&]+)', auth_url) or [None, secrets.token_urlsafe(8)])[1]
        fut = loop.create_future()
        with _lock:
            PENDING[state] = {'service': service, 'auth_url': auth_url, 'loop': loop, 'future': fut, 't': time.time()}
            FLOWS[service] = {'state': 'waiting_signin', 'auth_url': auth_url, 't': time.time()}

    async def callback_handler():
        with _lock: mine = [(s, p) for s, p in PENDING.items() if p['service'] == service]
        if not mine: raise RuntimeError('no sign-in in progress')
        state, p = mine[-1]
        try: code, st = await asyncio.wait_for(p['future'], 600)
        finally:
            with _lock: PENDING.pop(state, None)
        return AuthorizationCodeResult(code=code, state=st)

    meta = OAuthClientMetadata(client_name='Majestic View Studio', redirect_uris=[redirect_uri], grant_types=['authorization_code', 'refresh_token'],
                               response_types=['code'], token_endpoint_auth_method='none')
    return OAuthClientProvider(server_url=url, client_metadata=meta, storage=FileStore(service), redirect_handler=redirect_handler, callback_handler=callback_handler)


@asynccontextmanager
async def open_session(spec, service=None, redirect_uri=None, interactive=False):
    """One MCP ClientSession for a stored spec (http / sse / stdio; key header or OAuth)."""
    from mcp import ClientSession
    t = spec.get('transport', 'http')
    if t == 'stdio':
        from mcp import StdioServerParameters
        from mcp.client.stdio import stdio_client
        env = {k: os.environ[k] for k in ['PATH', 'HOME', 'SYSTEMROOT', 'TEMP', 'TMP'] + list(spec.get('env_names', [])) if k in os.environ}
        async with stdio_client(StdioServerParameters(command=spec['command'], args=spec.get('args', []), env=env)) as (r, w):
            async with ClientSession(r, w) as s:
                await s.initialize(); yield s
        return
    from .media import public_url
    host = urlsplit(spec['url']).hostname; public_url(spec['url'], [host] + list(spec.get('allowed_hosts', [])))
    headers = {k: (spec.get('key_prefix', '') + os.environ[v]) for k, v in (spec.get('headers_env') or {}).items() if os.environ.get(v)}
    auth = _oauth(service, spec['url'], redirect_uri or spec.get('redirect_uri') or 'http://127.0.0.1:8765/api/mcp/callback', interactive) if spec.get('auth') == 'oauth' else None
    if t == 'sse':
        from mcp.client.sse import sse_client
        async with sse_client(spec['url'], headers=headers or None, auth=auth) as (r, w):
            async with ClientSession(r, w) as s:
                await s.initialize(); yield s
    else:
        from mcp.client.streamable_http import streamable_http_client, create_mcp_http_client
        async with create_mcp_http_client(headers=headers or None, auth=auth) as client:
            async with streamable_http_client(spec['url'], http_client=client) as streams:
                r, w = streams[0], streams[1]
                async with ClientSession(r, w) as s:
                    await s.initialize(); yield s


def spec_for(service, mode=None):
    """Build the stored spec from the preset. mode: None (preset default) | 'key' | 'stdio'."""
    p = PRESETS.get(service)
    if not p: raise ValueError('אין שרת MCP רשמי מוכר לשירות הזה')
    if mode == 'stdio' or (not p.get('url') and p.get('stdio')):
        sd = p['stdio']; return {'enabled': True, 'hub': True, 'transport': 'stdio', 'command': sd['command'], 'args': sd['args'], 'env_names': sd['env_names'], 'auth': 'stdio'}
    if not p.get('url'): raise ValueError(p.get('reason') or 'אין שרת MCP רשמי לשירות הזה')
    base = p
    if mode == 'key' and p.get('alt', {}).get('auth') == 'key': base = {**p, **p['alt']}
    spec = {'enabled': True, 'hub': True, 'transport': base.get('transport', 'http'), 'url': base['url'], 'allowed_hosts': [urlsplit(base['url']).hostname]}
    if mode == 'key' or base.get('auth') == 'key':
        spec.update(auth='key', headers_env={base.get('key_header', 'Authorization'): base.get('key_env', service.upper() + '_API_KEY')}, key_prefix=base.get('key_prefix', ''))
    else: spec['auth'] = 'oauth'
    return spec


async def _tools(spec, service, redirect_uri, interactive):
    async with open_session(spec, service, redirect_uri, interactive) as s:
        res = await s.list_tools()
        return [{'name': t.name, 'description': (t.description or '')[:600], 'inputSchema': _schema(t)} for t in res.tools][:200]


def connect(service, redirect_uri, mode=None, wait=12):
    """Start connecting. Returns quickly with one of: {'state':'connected', tools} | {'state':'waiting_signin', auth_url} | {'state':'error'}."""
    from . import connections
    spec = spec_for(service, mode); spec['redirect_uri'] = redirect_uri
    done = threading.Event(); box = {}

    def work():
        try:
            tools = asyncio.run(_tools(spec, service, redirect_uri, True))
            spec['tools'] = [t['name'] for t in tools]; spec['tool'] = spec.get('tool') or choose_tool(tools, PRESETS[service]['kind'])
            connections.set_service(service, mcp=spec)
            with _lock: FLOWS[service] = {'state': 'connected', 't': time.time(), 'tools': len(tools)}
            box['r'] = {'state': 'connected', 'tools': spec['tools'], 'tool': spec['tool']}
        except BaseException as e:
            msg = _clean(e)
            with _lock: FLOWS[service] = {'state': 'error', 'error': msg, 't': time.time()}
            box['r'] = {'state': 'error', 'error': msg}
        finally: done.set()

    with _lock: FLOWS[service] = {'state': 'starting', 't': time.time()}
    threading.Thread(target=work, daemon=True).start()
    end = time.time() + wait
    while time.time() < end and not done.is_set():
        f = FLOWS.get(service, {})
        if f.get('state') == 'waiting_signin': return {'state': 'waiting_signin', 'auth_url': f['auth_url']}
        time.sleep(0.1)
    return box.get('r') or {'state': FLOWS.get(service, {}).get('state', 'starting')}


def callback(code, state):
    """The provider redirected back with ?code&state. Only a state we issued is accepted."""
    with _lock: p = PENDING.get(state or '')
    if not p or not code or len(code) > 4096: raise PermissionError('בקשת התחברות לא מוכרת או שפג תוקפה')
    p['loop'].call_soon_threadsafe(lambda: p['future'].done() or p['future'].set_result((code, state)))
    return p['service']


def disconnect(service):
    from . import connections
    FileStore(service).clear(); connections.set_service(service, mcp={})
    with _lock: FLOWS.pop(service, None)


def _clean(e):
    msg = f'{type(e).__name__}: {e}'
    if isinstance(e, BaseExceptionGroup) and e.exceptions: msg = _clean(e.exceptions[0])
    return re.sub(r'(token|code|secret|key)=([^&\s]+)', r'\1=***', msg)[:300]


# ---------- choosing and calling the generation tool ----------
WORDS = {'video': ('video', 'clip', 'animate', 'motion', 'movie'), 'image': ('image', 'picture', 'photo', 'imagine'),
         'music': ('music', 'song', 'track', 'audio', 'compose'), 'voice': ('speech', 'tts', 'voice', 'speak', 'narrat')}
BAD = ('list', 'status', 'get_', 'query', 'search', 'delete', 'cancel', 'account', 'credit', 'balance', 'upload', 'history', 'download')


def choose_tool(tools, kind):
    best, score = None, 0
    for t in tools:
        n = (t['name'] + ' ' + t.get('description', '')[:200]).lower(); nm = t['name'].lower()
        sc = 3 * any(w in nm for w in WORDS.get(kind, ())) + 2 * any(w in nm for w in ('generate', 'create', 'make', 'text_to', 'text-to', 'render')) + any(w in n for w in WORDS.get(kind, ()))
        if any(nm.startswith(b) or b in nm for b in BAD): sc -= 4
        if sc > score: best, score = t['name'], sc
    return best


def fill_args(schema, shot):
    """Map the shot onto the tool's input schema by field name. Unknown required fields stop the call (no guessing)."""
    props = (schema or {}).get('properties', {}); req = set((schema or {}).get('required', [])); a = {}
    for k, v in props.items():
        kl = k.lower(); typ = v.get('type')
        if kl in ('prompt', 'text', 'description', 'input', 'text_prompt', 'prompt_text', 'query', 'lyrics') or kl.endswith('prompt'): a[k] = shot['prompt']
        elif 'duration' in kl or kl in ('seconds', 'length'):
            want = shot.get('seconds', 5); enum = v.get('enum')
            if enum: a[k] = min(enum, key=lambda x: abs(float(re.sub(r'[^\d.]', '', str(x)) or 0) - want))
            else: a[k] = int(round(want)) if typ == 'integer' else (str(int(round(want))) if typ == 'string' else want)
        elif 'aspect' in kl or kl in ('ratio', 'aspect_ratio'):
            enum = v.get('enum'); r = shot.get('ratio', '16:9')
            a[k] = r if not enum or r in enum else next((e for e in enum if str(e).replace('/', ':') == r), enum[0])
        elif kl in ('model',) and v.get('enum') and shot.get('model') in v['enum']: a[k] = shot['model']
    missing = [k for k in req if k not in a and 'default' not in props.get(k, {})]
    if missing: raise ValueError(f"הכלי דורש שדות שהסוכן לא יודע למלא: {', '.join(missing)[:120]} — בחרו כלי אחר בחיבורים")
    return a


def _media_url(result_json):
    m = MEDIA_RX.search(json.dumps(result_json, ensure_ascii=False))
    if m: return m.group(0)
    txt = json.dumps(result_json)
    for u in re.findall(r'https://[^\s"\'<>\\]+', txt):
        if re.search(r'(output|result|download|video|media|cdn|file)', u, re.I): return u
    return None


def _job_id(result_json):
    def walk(o):
        if isinstance(o, dict):
            for k in ID_KEYS:
                if isinstance(o.get(k), (str, int)) and str(o[k]): return str(o[k])
            for v in o.values():
                r = walk(v)
                if r: return r
        elif isinstance(o, list):
            for v in o:
                r = walk(v)
                if r: return r
        elif isinstance(o, str) and o.strip().startswith('{'):
            try: return walk(json.loads(o))
            except Exception: return None
    r = walk(result_json)
    if r: return r
    m = re.search(r'(?:task|generation|prediction|request|job)[ _-]?id["\s:=]+([A-Za-z0-9_-]{6,})', json.dumps(result_json), re.I)
    return m.group(1) if m else None


async def _generate(spec, service, shot, kind, timeout):
    async with open_session(spec, service) as s:
        tools = {t.name: t for t in (await s.list_tools()).tools}
        name = spec.get('tool') if spec.get('tool') in tools else choose_tool([{'name': n, 'description': t.description or ''} for n, t in tools.items()], kind)
        if not name: raise ValueError('לא נמצא בשרת כלי יצירה מתאים')
        res = (await s.call_tool(name, fill_args(_schema(tools[name]), shot))).model_dump(mode='json', by_alias=True)
        if res.get('isError'): raise RuntimeError('השירות החזיר שגיאה: ' + json.dumps(res.get('content'), ensure_ascii=False)[:200])
        url = _media_url(res); jid = None if url else _job_id(res)
        if not url and jid:
            poll = next((n for n in tools if any(w in n.lower() for w in ('status', 'query', 'result', 'retrieve', 'check', 'get_generation', 'get_task', 'get_prediction', 'fetch'))), None)
            if not poll: raise RuntimeError('השירות החזיר מזהה משימה בלי כלי בדיקת מצב')
            props = (_schema(tools[poll]) or {}).get('properties', {}); key = next((k for k in props if 'id' in k.lower()), None) or 'id'
            end = time.time() + timeout
            while time.time() < end and not url:
                await asyncio.sleep(6)
                r2 = (await s.call_tool(poll, {key: jid})).model_dump(mode='json', by_alias=True)
                if re.search(r'"(failed|error|canceled|cancelled)"', json.dumps(r2).lower()) and not _media_url(r2): raise RuntimeError('היצירה נכשלה אצל השירות')
                url = _media_url(r2)
        if not url: raise RuntimeError('השירות לא החזיר קישור למדיה')
        return url, name


def generate(service, spec, shot, target, kind='video', timeout=1500):
    """Run one generation through the service's MCP server; save to target; returns the path."""
    from .media import download
    url, tool = asyncio.run(asyncio.wait_for(_generate(spec, service, shot, kind, timeout), timeout + 120))
    ext = (re.search(r'\.(mp4|mov|webm|m4v|mp3|wav|m4a|ogg|png|jpe?g|webp)(?:\?|$)', url, re.I) or [None, 'mp4'])[1].lower()
    path = Path(target).with_suffix('.' + ext)
    download(url, path, [urlsplit(url).hostname])
    return path


def ready(service, spec):
    if not spec or not spec.get('enabled') or not spec.get('hub'): return False, 'MCP לא מחובר'
    if spec.get('auth') == 'oauth' and not FileStore(service).has_tokens(): return False, 'צריך להתחבר לחשבון בשירות'
    if spec.get('auth') == 'key' and any(not os.environ.get(v) for v in (spec.get('headers_env') or {}).values()): return False, 'חסר מפתח'
    if spec.get('auth') == 'stdio' and any(not os.environ.get(v) for v in spec.get('env_names', [])[:1]): return False, 'חסר מפתח לשרת המקומי'
    return True, 'MCP מחובר'
