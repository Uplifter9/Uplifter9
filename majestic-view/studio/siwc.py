"""Sign in with ChatGPT — ChatGPT plan usage for open-source / locally hosted apps.

Implements the official flow documented at developers.openai.com/siwc/token-sharing-open-source:
* Stable host id (urn:uuid:…) persisted once per host, sent as ext_agent_host_id.
* First sign-in uses client_id=dynamic_agent_client + agent_name_hint; the callback returns the issued
  client_id (oaiapp_…), which is saved and reused for later sign-ins (with id_token_hint / login_hint).
* Loopback callback http://127.0.0.1:<port>/auth/callback (port may vary, path fixed), fresh state, nonce
  and PKCE S256 per attempt; the system browser handles login — the app never sees a password.
* Code exchange at the token endpoint (no client secret), ID token verified against OpenAI's JWKS
  (issuer, audience = issued client_id, expiry, nonce), plan usage only if chatgpt.tokens.use.direct granted.
* Credentials per account in ~/.config/majestic-view/siwc/ (atomic writes, mode 0600). Never logged, never
  sent to the browser UI, never put in URLs.
* Refresh near expiry (serialized with a lock), revoke on sign-out via the discovery revocation_endpoint.
* Inference only via POST https://api.openai.com/v1/responses with store:false, stream:true, input array
  and instructions; success only on response.completed. No automatic retry, no fallback to paid API.
"""
import base64, hashlib, json, os, secrets, socket, stat, threading, time, uuid, webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import urlencode, urlsplit, parse_qs
import requests

ISSUER = 'https://auth.openai.com'
AUTHORIZE_URL = 'https://auth.openai.com/api/accounts/authorize'
TOKEN_URL = 'https://auth.openai.com/api/accounts/oauth/token'
DISCOVERY_URL = 'https://auth.openai.com/.well-known/openid-configuration'
RESOURCE = 'https://api.openai.com/v1'
MODELS_URL = 'https://api.openai.com/v1/models'
RESPONSES_URL = 'https://api.openai.com/v1/responses'
SCOPES = 'openid profile email offline_access resource.invoke chatgpt.tokens.use.direct'
PLAN_SCOPE = 'chatgpt.tokens.use.direct'
APP_NAME = 'Majestic View'
DIR = Path(os.getenv('MV_SIWC_DIR', str(Path.home() / '.config' / 'majestic-view' / 'siwc')))
ERRORS_HE = {
    'subscription_sharing_user_not_eligible': 'שימוש במנוי ChatGPT לא זמין לחשבון/סביבת העבודה הזו.',
    'subscription_sharing_usage_limit_exceeded': 'הגעתם למגבלת השימוש של המנוי (או של האפליקציה). בדקו ב-ChatGPT ← הגדרות ← Usage.',
    'subscription_sharing_usage_unavailable': 'לא ניתן לבדוק זמינות שימוש כרגע. נסו שוב מאוחר יותר.',
    'subscription_sharing_unsupported_capability': 'הבקשה כוללת יכולת שלא נתמכת במסלול המנוי.',
    'subscription_sharing_route_not_supported': 'נקודת קצה לא נתמכת במסלול המנוי.',
    'subscription_sharing_invalid_user': 'לא ניתן לאמת את המנוי. התחברו מחדש.',
    'subscription_sharing_user_unavailable': 'פרטי המשתמש לא זמינים זמנית. נסו שוב מאוחר יותר.',
}
_lock = threading.Lock(); _pending = {}

class SIWCError(RuntimeError): pass

# ---------- storage ----------
def _write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    try: os.chmod(path.parent, stat.S_IRWXU)
    except OSError: pass
    tmp = path.with_suffix('.tmp')
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, 'w', encoding='utf-8') as f: json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)

def _read(path):
    try: return json.loads(path.read_text(encoding='utf-8'))
    except Exception: return None

def host_id():
    """Stable opaque host identifier, created once before the first sign-in."""
    f = DIR / 'host.json'; d = _read(f)
    if d and str(d.get('ext_agent_host_id', '')).startswith('urn:uuid:'): return d['ext_agent_host_id']
    hid = 'urn:uuid:' + str(uuid.uuid4()); _write(f, {'ext_agent_host_id': hid, 'created_at': time.time()}); return hid

def _acct_path(client_id): return DIR / 'accounts' / (hashlib.sha256(client_id.encode()).hexdigest()[:24] + '.json')

def accounts():
    out = []
    for f in sorted((DIR / 'accounts').glob('*.json')) if (DIR / 'accounts').exists() else []:
        d = _read(f)
        if d: out.append(d)
    return out

def active():
    a = _read(DIR / 'active.json') or {}
    if not a.get('client_id'): return None
    return _read(_acct_path(a['client_id']))

def set_active(client_id, model=None):
    cur = _read(DIR / 'active.json') or {}
    _write(DIR / 'active.json', {'client_id': client_id, 'model': model if model is not None else (cur.get('model') if cur.get('client_id') == client_id else None)})

def public_status():
    """Safe for the UI: no tokens."""
    act = active(); conf = _read(DIR / 'active.json') or {}
    return {'signed_in': bool(act and act.get('access_token')), 'plan_enabled': bool(act and PLAN_SCOPE in act.get('scopes', [])),
            'email': act.get('email') if act else None, 'model': conf.get('model'), 'pending': bool(_pending),
            'accounts': [{'email': a.get('email'), 'client_id': a['client_id'][:10] + '…', 'signed_in': bool(a.get('access_token')),
                          'plan_enabled': PLAN_SCOPE in a.get('scopes', []), 'active': bool(act and a['client_id'] == act['client_id'])} for a in accounts()]}

# ---------- PKCE / authorize ----------
def _b64(b): return base64.urlsafe_b64encode(b).rstrip(b'=').decode()

def _free_port():
    for port in [1455] + [0]:
        s = socket.socket()
        try: s.bind(('127.0.0.1', port)); p = s.getsockname()[1]; s.close(); return p
        except OSError: s.close()
    raise SIWCError('אין פורט פנוי')

class _Callback(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self):
        u = urlsplit(self.path)
        if u.path != '/auth/callback': self.send_response(404); self.end_headers(); return
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        try: ok, msg = complete(q)
        except Exception as e: ok, msg = False, str(e)[:300]
        body = (f'<!doctype html><meta charset=utf-8><body style="font-family:system-ui;background:#0b0b1a;color:#fff;text-align:center;padding:60px" dir=rtl>'
                f'<h2>{"✓ התחברתם ל-ChatGPT" if ok else "ההתחברות לא הושלמה"}</h2><p>{msg}</p><p>אפשר לסגור את החלון ולחזור ל-Majestic View.</p></body>').encode()
        self.send_response(200); self.send_header('Content-Type', 'text/html; charset=utf-8'); self.send_header('Content-Length', str(len(body))); self.end_headers(); self.wfile.write(body)
        threading.Thread(target=self.server.shutdown, daemon=True).start()

def start(account_client_id=None, open_browser=True):
    """Begin an authorization attempt; returns the URL opened in the system browser."""
    with _lock:
        for st in list(_pending.values()):
            try: st['server'].shutdown()
            except Exception: pass
        _pending.clear()
        port = _free_port(); redirect = f'http://127.0.0.1:{port}/auth/callback'
        state, nonce, verifier = _b64(secrets.token_bytes(32)), _b64(secrets.token_bytes(32)), _b64(secrets.token_bytes(48))
        challenge = _b64(hashlib.sha256(verifier.encode()).digest())
        prev = _read(_acct_path(account_client_id)) if account_client_id else None
        params = {'response_type': 'code', 'redirect_uri': redirect, 'scope': SCOPES, 'resource': RESOURCE, 'state': state, 'nonce': nonce,
                  'code_challenge_method': 'S256', 'code_challenge': challenge, 'ext_agent_host_id': host_id()}
        if prev:
            params['client_id'] = prev['client_id']
            if prev.get('id_token'): params['id_token_hint'] = prev['id_token']
            if prev.get('email'): params['login_hint'] = prev['email']
        else:
            params.update(client_id='dynamic_agent_client', agent_name_hint=APP_NAME)
        url = AUTHORIZE_URL + '?' + urlencode(params)
        server = HTTPServer(('127.0.0.1', port), _Callback)
        threading.Thread(target=lambda: (server.serve_forever(), server.server_close()), daemon=True).start()
        _pending[state] = {'nonce': nonce, 'verifier': verifier, 'redirect': redirect, 'client_id': prev['client_id'] if prev else None,
                           'prev_sub': prev.get('subject') if prev else None, 'server': server, 'started': time.time()}
    if open_browser:
        try: webbrowser.open(url)
        except Exception: pass
    return {'authorize_url': url, 'redirect_uri': redirect}

def _discovery():
    r = requests.get(DISCOVERY_URL, timeout=20); r.raise_for_status(); return r.json()

def verify_id_token(id_token, client_id, nonce):
    import jwt
    jwks_uri = _discovery()['jwks_uri']
    key = jwt.PyJWKClient(jwks_uri).get_signing_key_from_jwt(id_token).key
    claims = jwt.decode(id_token, key, algorithms=['RS256', 'ES256'], audience=client_id, issuer=ISSUER, options={'require': ['exp', 'iat', 'sub']})
    if claims.get('nonce') != nonce: raise SIWCError('nonce לא תואם')
    return claims

def complete(q):
    """Handle the loopback callback: validate state, exchange code, verify identity and scopes, store."""
    st = _pending.get(q.get('state', ''))
    if not st: raise SIWCError('state לא תואם או שפג תוקף הניסיון')
    _pending.pop(q['state'], None)
    if q.get('error'):
        return False, ('ההרשאה נדחתה. אפשר להפעיל שימוש במנוי מאוחר יותר.' if q['error'] == 'access_denied' else f"שגיאת OAuth: {q['error']}")
    client_id = st['client_id'] or q.get('client_id')
    if st['client_id'] and q.get('client_id') and q['client_id'] != st['client_id']: raise SIWCError('client_id שונה מהחשבון שנבחר — נדחה')
    if not client_id or client_id == 'dynamic_agent_client': raise SIWCError('הרישום לא הושלם (לא התקבל client_id)')
    if not q.get('code'): raise SIWCError('לא התקבל קוד הרשאה')
    r = requests.post(TOKEN_URL, data={'grant_type': 'authorization_code', 'client_id': client_id, 'code': q['code'], 'code_verifier': st['verifier'],
                                       'redirect_uri': st['redirect'], 'resource': RESOURCE}, timeout=30)
    if r.status_code != 200:
        raise SIWCError('החלפת הקוד נכשלה' + (' (invalid_grant — התחילו התחברות חדשה)' if 'invalid_grant' in r.text else f' ({r.status_code})'))
    tok = r.json(); claims = verify_id_token(tok['id_token'], client_id, st['nonce'])
    if st['prev_sub'] and claims['sub'] != st['prev_sub']: raise SIWCError('החשבון שהתחבר שונה מהחשבון שנבחר — לא הוחלפו פרטים')
    scopes = sorted(set(tok.get('scope', q.get('scope', '')).replace('+', ' ').split()))
    rec = {'email': claims.get('email'), 'issuer': ISSUER, 'subject': claims['sub'], 'client_id': client_id, 'ext_agent_host_id': host_id(),
           'id_token': tok['id_token'], 'access_token': tok['access_token'], 'refresh_token': tok.get('refresh_token'), 'token_type': tok.get('token_type', 'Bearer'),
           'expires_in': tok.get('expires_in', 3600), 'earliest_refresh_at': tok.get('earliest_refresh_at'), 'scopes': scopes, 'saved_at': time.time()}
    _write(_acct_path(client_id), rec); set_active(client_id)
    if PLAN_SCOPE not in scopes: return True, 'התחברתם, אבל לא אושר שימוש במנוי ChatGPT. אפשר לאשר מאוחר יותר.'
    return True, 'שימוש במנוי ChatGPT אושר.'

# ---------- tokens ----------
def _token():
    rec = active()
    if not rec or not rec.get('access_token'): raise SIWCError('לא מחוברים ל-ChatGPT')
    if PLAN_SCOPE not in rec.get('scopes', []): raise SIWCError('שימוש במנוי ChatGPT לא אושר בחשבון הזה')
    if time.time() > rec['saved_at'] + rec.get('expires_in', 3600) - 120: rec = refresh(rec)
    return rec

def refresh(rec=None):
    with _lock:  # serialize refreshes: the refresh token rotates
        rec = _read(_acct_path((rec or active())['client_id']))
        if not rec.get('refresh_token'): raise SIWCError('אין refresh token — התחברו מחדש')
        r = requests.post(TOKEN_URL, data={'grant_type': 'refresh_token', 'client_id': rec['client_id'], 'refresh_token': rec['refresh_token'], 'resource': RESOURCE}, timeout=30)
        if r.status_code != 200: raise SIWCError(f'רענון נכשל ({r.status_code}) — התחברו מחדש')
        tok = r.json()
        rec.update(access_token=tok['access_token'], refresh_token=tok.get('refresh_token', rec['refresh_token']), expires_in=tok.get('expires_in', 3600),
                   earliest_refresh_at=tok.get('earliest_refresh_at'), saved_at=time.time())
        if tok.get('scope'): rec['scopes'] = sorted(set(tok['scope'].split()))
        if tok.get('id_token'): rec['id_token'] = tok['id_token']
        _write(_acct_path(rec['client_id']), rec); return rec

def sign_out():
    rec = active()
    if not rec: return {'revoked': False}
    revoked = False
    if rec.get('refresh_token'):
        for attempt in range(3):
            try:
                ep = _discovery()['revocation_endpoint']
                r = requests.post(ep, data={'token': rec['refresh_token'], 'token_type_hint': 'refresh_token', 'client_id': rec['client_id']}, timeout=20)
                if r.status_code == 200: revoked = True; break
                if r.status_code < 500: break
            except Exception: pass
            time.sleep(1 + attempt * 2)
    for k in ('access_token', 'refresh_token', 'id_token'): rec.pop(k, None)   # keep account/client mapping and host id
    _write(_acct_path(rec['client_id']), rec)
    return {'revoked': revoked}

# ---------- models & inference ----------
def models():
    rec = _token()
    r = requests.get(MODELS_URL, headers={'Authorization': f"Bearer {rec['access_token']}"}, timeout=30)
    if r.status_code != 200: raise SIWCError(_err(r))
    return [{'slug': m['slug'], 'display_name': m.get('display_name') or m['slug']} for m in r.json().get('models', []) if m.get('visibility') == 'list']

def set_model(slug): rec = active(); set_active(rec['client_id'], slug) if rec else None

def _err(r):
    try:
        b = r.json(); e = b.get('error') if isinstance(b, dict) else None
        if isinstance(e, dict) and e.get('code'): return ERRORS_HE.get(e['code'], e['code']) + f" [{e['code']}]"
        if isinstance(b, dict) and b.get('detail'): return f"{r.status_code}: {str(b['detail'])[:200]}"
    except Exception: pass
    return f'HTTP {r.status_code}'

def respond(instructions, user_text, model=None, timeout=600):
    """One Responses API call on the user's ChatGPT plan; returns the full output text."""
    rec = _token(); model = model or (_read(DIR / 'active.json') or {}).get('model')
    if not model: raise SIWCError('בחרו מודל ChatGPT במסך החיבורים')
    body = {'model': model, 'instructions': instructions, 'input': [{'role': 'user', 'content': user_text}], 'store': False, 'stream': True}
    r = requests.post(RESPONSES_URL, headers={'Authorization': f"Bearer {rec['access_token']}", 'Content-Type': 'application/json', 'Accept': 'text/event-stream'},
                      json=body, stream=True, timeout=timeout)
    if r.status_code != 200: raise SIWCError(_err(r))
    text, done = [], False
    for line in r.iter_lines(decode_unicode=True):
        if not line or not line.startswith('data:'): continue
        data = line[5:].strip()
        if data == '[DONE]': break
        try: ev = json.loads(data)
        except ValueError: continue
        t = ev.get('type')
        if t == 'response.output_text.delta': text.append(ev.get('delta', ''))
        elif t == 'response.completed': done = True
        elif t in ('response.failed', 'response.incomplete', 'error'):
            err = (ev.get('response') or {}).get('error') or ev.get('error') or {}
            code = err.get('code') if isinstance(err, dict) else None
            raise SIWCError((ERRORS_HE.get(code, code) if code else t) + (f' [{code}]' if code else ''))
    if not done: raise SIWCError('הזרם הסתיים בלי response.completed')
    return ''.join(text)
