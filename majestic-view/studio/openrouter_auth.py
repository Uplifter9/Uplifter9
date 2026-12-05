"""Sign in with OpenRouter (documented OAuth PKCE): one sign-in on OpenRouter's own page gives a user key for
Claude, Gemini, Grok, Perplexity (sonar), GPT, DeepSeek… The key is stored like any other secret (mode-600 file),
never shown back to the page. Flow: /auth?callback_url&code_challenge(S256) -> ?code -> POST /api/v1/auth/keys -> {key}."""
import base64, hashlib, secrets, threading, time

import requests

AUTH = 'https://openrouter.ai/auth'
KEYS = 'https://openrouter.ai/api/v1/auth/keys'
PENDING = {}            # nonce -> {'verifier', 'callback', 't'}
STATE = {'state': 'idle', 'error': ''}
_lock = threading.Lock()


def begin(callback_base):
    """callback_base: http://127.0.0.1:<port> (this computer) or https://<paired host>. Returns the URL to open."""
    verifier = secrets.token_urlsafe(48); nonce = secrets.token_urlsafe(12)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b'=').decode()
    cb = f'{callback_base.rstrip("/")}/api/brain/openrouter/callback/{nonce}'
    with _lock:
        for k in [k for k, v in PENDING.items() if time.time() - v['t'] > 900]: PENDING.pop(k)
        PENDING[nonce] = {'verifier': verifier, 'callback': cb, 't': time.time()}; STATE.update(state='waiting', error='')
    return requests.Request('GET', AUTH, params={'callback_url': cb, 'code_challenge': challenge, 'code_challenge_method': 'S256'}).prepare().url


def callback(nonce, code):
    from . import connections
    with _lock: p = PENDING.pop(nonce, None)
    if not p or time.time() - p['t'] > 900: raise ValueError('בקשת התחברות לא מוכרת או שפג תוקפה — נסו שוב')
    if not code: STATE.update(state='error', error='OpenRouter לא החזיר קוד'); raise ValueError(STATE['error'])
    r = requests.post(KEYS, json={'code': code, 'code_verifier': p['verifier'], 'code_challenge_method': 'S256'}, timeout=30)
    if r.status_code >= 300: STATE.update(state='error', error=f'OpenRouter לא אישר את הקוד ({r.status_code})'); raise ValueError(STATE['error'])
    key = r.json().get('key')
    if not key: STATE.update(state='error', error='OpenRouter לא החזיר מפתח'); raise ValueError(STATE['error'])
    connections.set_env_secret('OPENROUTER_API_KEY', key); STATE.update(state='done', error='')
