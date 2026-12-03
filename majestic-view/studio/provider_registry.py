"""Provider Registry: every service button (phone, PC, engine) comes from provider_registry.json.
Connection state is checked for real, from the live browser's own cookies — never assumed from "the page opened"."""
import json, time
from pathlib import Path
DATA = json.loads((Path(__file__).with_name('provider_registry.json')).read_text(encoding='utf-8'))
PROVIDERS = {p['id']: p for p in DATA['providers']}
def sites(): return {k: p['url'] for k, p in PROVIDERS.items()}
def public(): return {'groups': DATA['groups'], 'providers': [{k: v for k, v in p.items() if k != 'login_cookie'} | {'checkable': bool(p.get('login_cookie'))} for p in DATA['providers']]}

def states(cookies, now=None):
    """cookies = Playwright context.cookies(). Returns {id: connected | expired | not_connected | unknown}."""
    now = time.time() if now is None else now; out = {}
    for pid, p in PROVIDERS.items():
        spec = p.get('login_cookie')
        if not spec: out[pid] = 'unknown'; continue
        dom, names = spec
        hits = [c for c in cookies if c.get('name') in names and (c.get('domain', '').lstrip('.') == dom or c.get('domain', '').lstrip('.').endswith('.' + dom)) and c.get('value')]
        if not hits: out[pid] = 'not_connected'
        elif any(c.get('expires', -1) in (-1, None) or c['expires'] > now for c in hits): out[pid] = 'connected'
        else: out[pid] = 'expired'
    return out
