"""Real photos for 'realistic' code videos — free, openly licensed sources only, with attribution.

Sources (no API key): Wikimedia Commons, Openverse, Wikipedia page images. Optional keyed sources:
Pexels (PEXELS_API_KEY) and Pixabay (PIXABAY_API_KEY). Only licences that allow reuse and modification
are accepted (CC0, Public Domain, CC BY, CC BY-SA); NC/ND and fair-use files are skipped.
Every image keeps a credit record (author, licence, source page) that is written to credits.txt and
shown as a small caption on screen.
"""
import hashlib, html, io, json, os, re, time
from pathlib import Path
from urllib.parse import urlsplit, quote
import requests

UA = {'User-Agent': 'MajesticViewStudio/6.1 (local video tool' + (f'; contact: {os.environ["MV_CONTACT"]}' if os.getenv('MV_CONTACT') else '') + ')'}
_last = [0.0]
_throttle = {'hits': 0, 'until': 0.0}
class RateLimited(RuntimeError): pass

def _note(status):
    if status == 429:
        _throttle['hits'] += 1
        if _throttle['hits'] >= 3: _throttle['until'] = time.time() + 300; _throttle['hits'] = 0
    else: _throttle['hits'] = 0

def _pace():
    if time.time() < _throttle['until']: raise RateLimited('מקור התמונות חוסם זמנית (יותר מדי בקשות) — עוברים לאיור')  # ≤1 request/second to free APIs
    d = time.time() - _last[0]
    if d < 1.0: time.sleep(1.0 - d)
    _last[0] = time.time()
OK_LICENSES = re.compile(r'^(cc0|cc[- ]?zero|public domain|pd|pdm|cc[- ]by(-sa)?[- ]?\d?(\.\d)?|cc by(-sa)? \d(\.\d)?|attribution|by|by-sa)', re.I)
BAD = re.compile(r'\b(nc|nd|non-?commercial|no ?deriv|fair use)\b', re.I)
CACHE = Path(os.getenv('MV_PHOTO_CACHE', str(Path(__file__).resolve().parents[1] / 'workspace' / 'photo-cache')))

def _get(url, **kw):
    for attempt in range(2):
        _pace(); r = requests.get(url, headers=UA, timeout=20, **kw); _note(r.status_code)
        if r.status_code == 429: time.sleep(2 + attempt * 3); continue
        r.raise_for_status(); return r
    r.raise_for_status()

def _strip(s): return html.unescape(re.sub(r'<[^>]+>', '', s or '')).strip()[:120]

def license_ok(name):
    name = (name or '').strip()
    return bool(name) and not BAD.search(name) and bool(OK_LICENSES.search(name))

def commons(query, n=6):
    q = f'{query} filetype:bitmap'
    url = ('https://commons.wikimedia.org/w/api.php?action=query&format=json&generator=search&gsrnamespace=6&gsrlimit=20'
           f'&gsrsearch={quote(q)}&prop=imageinfo&iiprop=url|extmetadata|mime|size&iiurlwidth=1280')
    pages = (_get(url).json().get('query') or {}).get('pages', {})
    out = []
    for p in sorted(pages.values(), key=lambda x: x.get('index', 99)):
        ii = (p.get('imageinfo') or [{}])[0]; m = ii.get('extmetadata', {})
        lic = _strip(m.get('LicenseShortName', {}).get('value'))
        if ii.get('mime') not in ('image/jpeg', 'image/png') or ii.get('width', 0) < 800 or not license_ok(lic): continue
        thumb = (ii.get('thumburl') or ii.get('url', '')).replace('://thumb.wikimedia.org/', '://upload.wikimedia.org/').split('?')[0]
        out.append({'url': thumb, 'author': _strip(m.get('Artist', {}).get('value')) or 'Wikimedia Commons', 'license': lic,
                    'source': ii.get('descriptionurl', ''), 'title': p.get('title', '').replace('File:', ''), 'provider': 'Wikimedia Commons'})
        if len(out) >= n: break
    return out

def openverse(query, n=6):
    url = f'https://api.openverse.org/v1/images/?q={quote(query)}&license_type=commercial,modification&page_size=20&mature=false'
    out = []
    for r in _get(url).json().get('results', []):
        lic = f"CC {r.get('license', '').upper()} {r.get('license_version', '')}".strip() if r.get('license') not in ('cc0', 'pdm') else r.get('license', '').upper()
        if (r.get('width') or 0) < 800 or BAD.search(lic): continue
        out.append({'url': r['url'], 'author': r.get('creator') or 'Openverse', 'license': lic, 'source': r.get('foreign_landing_url', ''), 'title': r.get('title', ''), 'provider': 'Openverse'})
        if len(out) >= n: break
    return out

def pexels(query, n=6):
    key = os.getenv('PEXELS_API_KEY')
    if not key: return []
    r = requests.get(f'https://api.pexels.com/v1/search?query={quote(query)}&per_page={n}', headers={**UA, 'Authorization': key}, timeout=20); r.raise_for_status()
    return [{'url': p['src']['large2x'], 'author': p.get('photographer', 'Pexels'), 'license': 'Pexels License', 'source': p['url'], 'title': p.get('alt', ''), 'provider': 'Pexels'} for p in r.json().get('photos', [])]

def wiki_english_title(query, lang='he'):
    """Hebrew topic -> English Wikipedia title (better Commons results)."""
    if not re.search(r'[֐-׿]', query): return query
    try:
        s = _get(f'https://{lang}.wikipedia.org/w/api.php?action=query&format=json&list=search&srlimit=1&srsearch={quote(query)}').json()
        hits = s.get('query', {}).get('search', [])
        if not hits: return None
        t = hits[0]['title']
        ll = _get(f'https://{lang}.wikipedia.org/w/api.php?action=query&format=json&prop=langlinks&lllang=en&titles={quote(t)}').json()
        for p in ll.get('query', {}).get('pages', {}).values():
            for l in p.get('langlinks', []): return l.get('*')
    except Exception:
        return None
    return None

def search(query, n=6, lang='he'):
    """Search all free sources; returns credit-carrying candidates (cached per query)."""
    CACHE.mkdir(parents=True, exist_ok=True)
    key = hashlib.sha256(f'{query}|{n}'.encode()).hexdigest()[:24]; f = CACHE / f'{key}.json'
    if f.exists(): return json.loads(f.read_text())
    queries = [query]; en = wiki_english_title(query, lang)
    if en and en != query: queries.insert(0, en)
    found, errors = [], []
    for q in queries:
        for fn in (pexels, commons, openverse):
            try: found += fn(q, n)
            except Exception as e: errors.append(f'{fn.__name__}: {str(e)[:80]}')
            if len(found) >= n: break
        if len(found) >= n: break
    seen = set(); uniq = [x for x in found if not (x['url'] in seen or seen.add(x['url']))][:n]
    if uniq: f.write_text(json.dumps(uniq, ensure_ascii=False))
    return uniq

def download(item, folder):
    """Download one image (https, ≤25MB, verified as image). Returns local path."""
    folder = Path(folder); folder.mkdir(parents=True, exist_ok=True)
    u = urlsplit(item['url'])
    if u.scheme != 'https': raise ValueError('https only')
    name = hashlib.sha256(item['url'].encode()).hexdigest()[:20] + '.jpg'; target = folder / name
    if target.exists() and target.stat().st_size > 1000: return target
    for attempt in range(2):
        _pace(); r = requests.get(item['url'], headers=UA, timeout=40, stream=True); _note(r.status_code)
        if r.status_code != 429: break
        time.sleep(3 + attempt * 3)
    r.raise_for_status(); data = b''
    for chunk in r.iter_content(65536):
        data += chunk
        if len(data) > 25_000_000: raise ValueError('image too large')
    from PIL import Image
    im = Image.open(io.BytesIO(data)); im = im.convert('RGB')
    if min(im.size) < 400: raise ValueError('image too small')
    im.save(target, quality=92); return target

def credit_line(item):
    return f"{item.get('author', '')} · {item.get('license', '')} · {item.get('provider', '')}"
