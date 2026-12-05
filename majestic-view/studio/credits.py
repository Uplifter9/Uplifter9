"""Credits: what each service has left, what a shot is expected to cost, and a traffic light.

Honest by design:
  * A balance is either 'live' (read from the provider's own balance endpoint / MCP tool, via balances.py),
    'manual' (typed in by the user from the provider's dashboard) or unknown. Nothing is guessed.
  * After a shot is generated the expected cost is subtracted and the balance is marked 'estimated'
    until the next live read or manual update.
  * Costs per shot are the user's numbers when given; otherwise a rough default per 5-second clip,
    always labelled as an estimate.
Stored in providers/credits.local.json (no secrets in it).
"""
import json, os, threading, time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FILE = Path(os.getenv('MV_CREDITS', str(ROOT / 'providers' / 'credits.local.json')))
_lock = threading.Lock()

# Rough credits per ~5 s shot, in each provider's own unit. Estimates only; the user can override.
DEFAULT_COST = {'veo': 20, 'kling': 20, 'runway': 25, 'minimax': 15, 'luma': 20, 'pika': 15, 'sora': 20, 'meta': 0,
                'grok_imagine': 0, 'midjourney': 1, 'ideogram': 1, 'leonardo': 10, 'suno': 10, 'udio': 10,
                'elevenlabs': 1000, 'cartesia': 1000, 'higgsfield': 20, 'fal': 1, 'replicate': 1, 'heygen': 1}
# How good each service is at each kind of shot (0-3). Used by the autonomous agent; editable in one place.
FIT = {
    'veo':     {'realistic': 3, 'people': 3, 'nature': 3, 'product': 2, 'abstract': 2, 'motion': 2},
    'kling':   {'realistic': 3, 'people': 3, 'nature': 2, 'product': 2, 'abstract': 2, 'motion': 3},
    'runway':  {'realistic': 2, 'people': 2, 'nature': 2, 'product': 3, 'abstract': 3, 'motion': 3},
    'minimax': {'realistic': 2, 'people': 3, 'nature': 2, 'product': 2, 'abstract': 2, 'motion': 3},
    'sora':    {'realistic': 3, 'people': 2, 'nature': 3, 'product': 2, 'abstract': 3, 'motion': 2},
    'luma':    {'realistic': 2, 'people': 2, 'nature': 3, 'product': 2, 'abstract': 2, 'motion': 2},
    'pika':    {'realistic': 1, 'people': 1, 'nature': 2, 'product': 1, 'abstract': 3, 'motion': 2},
    'meta':    {'realistic': 2, 'people': 2, 'nature': 2, 'product': 1, 'abstract': 2, 'motion': 1},
    'grok_imagine': {'realistic': 2, 'people': 2, 'nature': 2, 'product': 1, 'abstract': 2, 'motion': 1},
    'higgsfield': {'realistic': 2, 'people': 3, 'nature': 2, 'product': 2, 'abstract': 2, 'motion': 3},
}


def _read():
    try: return json.loads(FILE.read_text(encoding='utf-8')) if FILE.is_file() else {}
    except Exception: return {}


def _write(d):
    FILE.parent.mkdir(parents=True, exist_ok=True); tmp = FILE.with_suffix('.tmp')
    tmp.write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding='utf-8'); tmp.replace(FILE)


def cost(provider, seconds=5):
    d = _read().get(provider, {})
    per = d.get('cost_per_clip')
    if per is None: per = DEFAULT_COST.get(provider, 10)
    return round(float(per) * max(1, round((seconds or 5) / 5)), 2)


def level(balance, full, per_clip):
    """green / yellow / red / unknown. Uses the share of the full allowance when known, otherwise clips left."""
    if balance is None: return 'unknown'
    if balance <= 0: return 'red'
    if full:
        r = balance / full
        return 'green' if r >= .5 else ('yellow' if r >= .15 else 'red')
    clips = balance / per_clip if per_clip else 99
    return 'green' if clips >= 6 else ('yellow' if clips >= 2 else 'red')


def snapshot(providers=None, live=None):
    """One row per provider: balance, unit, source, light, clips left. live = balances.balances(...) rows (optional)."""
    data = _read(); live = {r['provider']: r for r in (live or []) if r.get('state') == 'live'}
    names = providers or sorted(set(DEFAULT_COST) | set(data))
    out = []
    for p in names:
        d = data.get(p, {}); per = cost(p)
        bal, src, full, unit = d.get('balance'), d.get('source'), d.get('full'), d.get('unit', 'קרדיטים')
        if p in live and (not d.get('updated') or live[p].get('checked_at', '') >= d.get('updated_iso', '')):
            bal, src, unit = live[p]['remaining'], 'live', live[p].get('unit', unit); full = full or live[p].get('limit')
        free = per == 0
        from .connections import SERVICES
        out.append({'provider': p, 'name': (SERVICES.get(p) or {}).get('name', p).split(' (')[0], 'balance': bal, 'full': full, 'unit': unit, 'source': src or ('free' if free else None),
                    'cost_per_clip': per, 'clips_left': (None if bal is None or not per else int(bal // per)),
                    'light': 'green' if free else level(bal, full, per), 'spent': d.get('spent', 0), 'updated': d.get('updated')})
    return out


def row(provider):
    return next((r for r in snapshot([provider])), None)


def set_balance(provider, balance=None, full=None, cost_per_clip=None, unit=None):
    if not provider or len(provider) > 40: raise ValueError('ספק לא תקין')
    with _lock:
        data = _read(); d = data.setdefault(provider, {})
        if balance is not None: d.update(balance=max(0.0, float(balance)), source='manual', updated=time.time())
        if full is not None: d['full'] = max(0.0, float(full)) or None
        if cost_per_clip is not None: d['cost_per_clip'] = max(0.0, float(cost_per_clip))
        if unit: d['unit'] = str(unit)[:30]
        _write(data); return d


def spend(provider, amount, note=''):
    """Record an expected spend after a successful generation. Balance becomes an estimate."""
    with _lock:
        data = _read(); d = data.setdefault(provider, {})
        d['spent'] = round(d.get('spent', 0) + amount, 2)
        if d.get('balance') is not None: d['balance'] = max(0.0, round(d['balance'] - amount, 2)); d['source'] = 'estimated'
        d.setdefault('log', []).append({'t': time.time(), 'amount': amount, 'note': note[:80]}); d['log'] = d['log'][-50:]
        _write(data)


def affordable(provider, seconds=5):
    """None = unknown balance (allowed, the user approved spending); True/False when a balance is known."""
    r = row(provider)
    if not r or r['balance'] is None: return None
    return r['balance'] >= cost(provider, seconds)


class Budget:
    """A per-production cap on expected credits (sum over services, in their own units). None = no cap."""
    def __init__(self, cap=None):
        self.cap = float(cap) if cap not in (None, '', 0) else None; self.used = 0.0; self.lock = threading.Lock()
    def take(self, amount):
        with self.lock:
            if self.cap is not None and self.used + amount > self.cap: return False
            self.used += amount; return True
    def give_back(self, amount):
        with self.lock: self.used = max(0.0, self.used - amount)
    def state(self):
        return {'cap': self.cap, 'used': round(self.used, 2), 'left': None if self.cap is None else round(self.cap - self.used, 2)}
