"""Switchable browser backends for the live browser and the browser agent.

The engine can drive any of these, and the user switches between them live:
  local        Chromium on this engine (home computer / Oracle / Hugging Face / Codespaces / Docker), persistent profile.
  steel        Steel.dev hosted Chromium            (REST: POST /v1/sessions, header steel-api-key)
  browserbase  Browserbase hosted Chromium          (REST: POST /v1/sessions, header X-BB-API-Key)
  hyperbrowser Hyperbrowser hosted Chromium         (REST: POST /api/session, header x-api-key)
  anchor       Anchor Browser hosted Chromium       (REST: POST /v1/sessions, header anchor-api-key)
  browserless  Browserless hosted Chromium          (CDP wss with ?token=, live view via Browserless.liveURL)
  cdp          Any Chrome DevTools endpoint (wss://…) you run yourself

Request shapes come from each provider's official SDK typings (steel-sdk 0.24, @browserbasehq/sdk 2.30,
@hyperbrowser/sdk 1.6, anchorbrowser 1.0) and the Browserless docs. Keys are stored only on the engine
(providers/secrets.local.json, mode 600) and are never returned to the UI, put in our URLs, or logged.
"""
import json, os, re, urllib.request, urllib.error
from . import connections

BACKENDS = {
    'local': dict(name='המנוע שלכם (Chromium)', icon='🖥️', env=[], persist='פרופיל קבוע בדיסק של המנוע',
                  free='חינם — רץ במחשב, ב-Oracle, ב-Hugging Face, ב-Codespaces או ב-Docker', signup='', phone=False),
    'steel': dict(name='Steel', icon='⚙️', env=['STEEL_API_KEY'], persist='פרופיל קבוע (persistProfile)',
                  free='שכבה חינמית (לפי האתר: כ-100 שעות בחודש, עד 15 דקות לסשן)', signup='https://app.steel.dev', phone=True),
    'browserbase': dict(name='Browserbase', icon='🅱️', env=['BROWSERBASE_API_KEY', 'BROWSERBASE_PROJECT_ID'], persist='Context קבוע (persist)',
                        free='שכבה חינמית (לפי האתר: כשעה בחודש, עד 15 דקות לסשן)', signup='https://www.browserbase.com', phone=True),
    'hyperbrowser': dict(name='Hyperbrowser', icon='⚡', env=['HYPERBROWSER_API_KEY'], persist='פרופיל קבוע (persistChanges)',
                         free='קרדיטים חינמיים בהרשמה', signup='https://app.hyperbrowser.ai', phone=True),
    'anchor': dict(name='Anchor Browser', icon='⚓', env=['ANCHOR_API_KEY'], persist='פרופיל קבוע לפי שם (persist)',
                   free='קרדיט חינמי בהרשמה', signup='https://app.anchorbrowser.io', phone=True),
    'browserless': dict(name='Browserless', icon='🌀', env=['BROWSERLESS_TOKEN'], persist='בלי פרופיל קבוע בתוכנית החינמית',
                        free='תוכנית חינמית (לפי האתר: 1,000 יחידות בחודש, סשנים קצרים)', signup='https://www.browserless.io', phone=False),
    'cdp': dict(name='CDP משלכם (wss)', icon='🔌', env=['MV_CDP_URL'], persist='לפי השרת שלכם',
                free='כל Chrome עם --remote-debugging-port מאחורי wss', signup='', phone=False),
}
ORDER = ['local', 'steel', 'browserbase', 'hyperbrowser', 'anchor', 'browserless', 'cdp']
SECRET_ENVS = {e for b in BACKENDS.values() for e in b['env']}
API = {   # overridable by tests only
    'steel': 'https://api.steel.dev', 'browserbase': 'https://api.browserbase.com',
    'hyperbrowser': 'https://api.hyperbrowser.ai/api', 'anchor': 'https://api.anchorbrowser.io',
    'browserless': 'wss://production-sfo.browserless.io',
}
TIMEOUT_MIN = max(2, min(240, int(os.getenv('MV_REMOTE_MINUTES', '15') or 15)))
VIEW = {'width': 1280, 'height': 860}

class BackendError(RuntimeError): pass

def _key(env):
    return (os.environ.get(env) or '').strip()

def configured(bid):
    b = BACKENDS.get(bid)
    if not b: return False
    if bid == 'browserbase': return bool(_key('BROWSERBASE_API_KEY'))   # project id is optional for single-project keys
    return all(_key(e) for e in b['env'])

def _cfg():
    return connections.get().get('browser_backend', {}) or {}

def _save_cfg(**changes):
    c = _cfg(); c.update(changes); connections.update(browser_backend=c); return c

def active():
    a = _cfg().get('active') or os.getenv('MV_BROWSER_BACKEND') or 'local'
    return a if a in BACKENDS else 'local'

def profile_id(bid):
    return (_cfg().get('profiles') or {}).get(bid)

def _set_profile(bid, pid):
    p = dict(_cfg().get('profiles') or {}); p[bid] = pid; _save_cfg(profiles=p)

def listing(current=None, live=None):
    """Public status for the UI — never contains a key, only whether one is set."""
    cur = current or active()
    return {'active': cur, 'timeout_minutes': TIMEOUT_MIN, 'live': live or {},
            'backends': [dict(id=i, name=BACKENDS[i]['name'], icon=BACKENDS[i]['icon'], configured=configured(i), needs=BACKENDS[i]['env'],
                              persist=BACKENDS[i]['persist'], free=BACKENDS[i]['free'], signup=BACKENDS[i]['signup'], phone=BACKENDS[i]['phone'],
                              profile=bool(profile_id(i))) for i in ORDER]}

def set_keys(bid, values):
    b = BACKENDS.get(bid)
    if not b or not b['env']: raise ValueError('לדפדפן הזה אין מפתח')
    for env, v in (values or {}).items():
        if env not in b['env']: raise ValueError('שדה לא מוכר')
        v = (v or '').strip()
        if not v: continue
        if env == 'MV_CDP_URL':
            if not re.fullmatch(r'wss?://[\x21-\x7e]{3,600}', v): raise ValueError('נדרשת כתובת wss://')
        elif len(v) > 500 or not re.fullmatch(r'[\x21-\x7e]+', v): raise ValueError('מפתח לא תקין')
        connections.set_env_secret(env, v)

def remove_keys(bid):
    for env in BACKENDS.get(bid, {}).get('env', []): connections.remove_env_secret(env)

def select(bid):
    if bid not in BACKENDS: raise ValueError('דפדפן לא מוכר')
    if not configured(bid): raise ValueError(f'חסר מפתח ל-{BACKENDS[bid]["name"]}')
    _save_cfg(active=bid); return bid

# ---------------- REST ----------------
def _http(method, url, headers, body=None, timeout=40):
    data = None if body is None else json.dumps(body).encode()
    h = {'Accept': 'application/json', 'User-Agent': 'majestic-view-engine', **headers}
    if data is not None: h['Content-Type'] = 'application/json'
    req = urllib.request.Request(url, data=data, method=method, headers=h)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            txt = r.read().decode('utf-8', 'replace'); return json.loads(txt) if txt.strip() else {}
    except urllib.error.HTTPError as e:
        detail = ''
        try: j = json.loads(e.read().decode('utf-8', 'replace')); detail = str(j.get('message') or j.get('error') or j.get('detail') or '')[:200]
        except Exception: pass
        if e.code in (401, 403): raise BackendError('הספק דחה את המפתח (401/403) — בדקו אותו') from None
        if e.code == 402: raise BackendError('נגמרה המכסה החינמית אצל הספק (402)') from None
        if e.code == 429: raise BackendError('יותר מדי סשנים במקביל אצל הספק (429) — נסו שוב בעוד דקה') from None
        raise BackendError(f'הספק השיב HTTP {e.code} {detail}'.strip()) from None
    except urllib.error.URLError as e:
        raise BackendError(f'אין חיבור לספק: {e.reason}') from None

def _with_param(url, name, value):
    if f'{name}=' in url: return url
    return url + ('&' if '?' in url else '?') + f'{name}={urllib.request.quote(value, safe="")}'

def start(bid):
    """Create a hosted session. Returns {'id','ws','live','bid'}; 'ws' and 'live' may embed a provider token and stay on the engine."""
    if bid == 'steel':
        k = _key('STEEL_API_KEY'); h = {'steel-api-key': k}
        body = {'dimensions': VIEW, 'timeout': TIMEOUT_MIN * 60_000, 'blockAds': True, 'debugConfig': {'interactive': True}}
        pid = profile_id('steel'); body.update({'profileId': pid, 'persistProfile': True} if pid else {'persistProfile': True})
        try: s = _http('POST', API['steel'] + '/v1/sessions', h, body)
        except BackendError:
            if not pid: raise
            body.pop('profileId'); s = _http('POST', API['steel'] + '/v1/sessions', h, body)   # stale profile id
        if s.get('profileId') and s.get('profileId') != pid: _set_profile('steel', s['profileId'])
        ws = s.get('websocketUrl') or ''
        if not ws: raise BackendError('Steel לא החזיר websocketUrl')
        return dict(bid=bid, id=s.get('id'), ws=_with_param(ws, 'apiKey', k), live=s.get('debugUrl') or s.get('sessionViewerUrl') or '')
    if bid == 'browserbase':
        h = {'X-BB-API-Key': _key('BROWSERBASE_API_KEY')}; proj = _key('BROWSERBASE_PROJECT_ID')
        cid = profile_id('browserbase')
        if not cid:
            try:
                c = _http('POST', API['browserbase'] + '/v1/contexts', h, {'projectId': proj} if proj else {})
                cid = c.get('id'); cid and _set_profile('browserbase', cid)
            except BackendError: cid = None
        bs = {'viewport': VIEW}
        if cid: bs['context'] = {'id': cid, 'persist': True}
        body = {'browserSettings': bs, 'timeout': TIMEOUT_MIN * 60}
        if proj: body['projectId'] = proj
        s = _http('POST', API['browserbase'] + '/v1/sessions', h, body)
        live = ''
        try:
            d = _http('GET', API['browserbase'] + f'/v1/sessions/{s["id"]}/debug', h)
            live = d.get('debuggerFullscreenUrl') or d.get('debuggerUrl') or ''
        except Exception: pass
        if not s.get('connectUrl'): raise BackendError('Browserbase לא החזיר connectUrl')
        return dict(bid=bid, id=s.get('id'), ws=s['connectUrl'], live=live)
    if bid == 'hyperbrowser':
        h = {'x-api-key': _key('HYPERBROWSER_API_KEY')}
        pid = profile_id('hyperbrowser')
        if not pid:
            try: pid = _http('POST', API['hyperbrowser'] + '/profile', h, {'name': 'majestic-view'}).get('id'); pid and _set_profile('hyperbrowser', pid)
            except BackendError: pid = None
        body = {'screen': VIEW, 'timeoutMinutes': TIMEOUT_MIN}
        if pid: body['profile'] = {'id': pid, 'persistChanges': True}
        s = _http('POST', API['hyperbrowser'] + '/session', h, body)
        if not s.get('wsEndpoint'): raise BackendError('Hyperbrowser לא החזיר wsEndpoint')
        return dict(bid=bid, id=s.get('id'), ws=s['wsEndpoint'], live=s.get('liveUrl') or '')
    if bid == 'anchor':
        h = {'anchor-api-key': _key('ANCHOR_API_KEY')}
        body = {'session': {'timeout': {'max_duration': TIMEOUT_MIN, 'idle_timeout': 5}},
                'browser': {'profile': {'name': 'majestic-view', 'persist': True}, 'viewport': VIEW}}
        s = (_http('POST', API['anchor'] + '/v1/sessions', h, body) or {}).get('data') or {}
        if not s.get('cdp_url'): raise BackendError('Anchor לא החזיר cdp_url')
        return dict(bid=bid, id=s.get('id'), ws=s['cdp_url'], live=s.get('live_view_url') or '')
    if bid == 'browserless':
        ws = _with_param(API['browserless'], 'token', _key('BROWSERLESS_TOKEN'))
        return dict(bid=bid, id='', ws=_with_param(ws, 'timeout', str(TIMEOUT_MIN * 60_000)), live='')
    if bid == 'cdp':
        return dict(bid=bid, id='', ws=_key('MV_CDP_URL'), live='')
    raise BackendError('דפדפן לא מוכר')

def release(sess):
    """End a hosted session so it stops using the free quota (and the profile is saved)."""
    if not sess or not sess.get('id'): return
    bid, sid = sess['bid'], sess['id']
    try:
        if bid == 'steel': _http('POST', API['steel'] + f'/v1/sessions/{sid}/release', {'steel-api-key': _key('STEEL_API_KEY')}, {}, timeout=20)
        elif bid == 'browserbase':
            body = {'status': 'REQUEST_RELEASE'}; proj = _key('BROWSERBASE_PROJECT_ID')
            if proj: body['projectId'] = proj
            _http('POST', API['browserbase'] + f'/v1/sessions/{sid}', {'X-BB-API-Key': _key('BROWSERBASE_API_KEY')}, body, timeout=20)
        elif bid == 'hyperbrowser': _http('PUT', API['hyperbrowser'] + f'/session/{sid}/stop', {'x-api-key': _key('HYPERBROWSER_API_KEY')}, timeout=20)
        elif bid == 'anchor': _http('DELETE', API['anchor'] + f'/v1/sessions/{sid}', {'anchor-api-key': _key('ANCHOR_API_KEY')}, timeout=20)
    except Exception: pass

def redact(text):
    """Strip anything token-like from an error message before it can reach the UI or a log."""
    t = re.sub(r'(?i)(apiKey|token|signingKey|key)=[^&\s"\']+', r'\1=***', str(text))
    for env in SECRET_ENVS:
        v = _key(env)
        if v and len(v) >= 6: t = t.replace(v, '***')
    return t
