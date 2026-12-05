"""The agent's internet tools: search for information, find reference images, fetch a media file by link.

Search (in order, first that is available):
  * Brave Search API      (BRAVE_API_KEY)  — official web search API, free tier
  * Tavily                 (TAVILY_API_KEY) — search API made for agents
  * Wikipedia              (no key)         — official MediaWiki API, Hebrew then English
Reference images: Wikimedia Commons and Openverse (licensed for reuse, with credit) via studio.photos.
fetch_media: a direct https link to an image / video / audio file. Public hosts only (no private / loopback
addresses, no redirects to them), size limit, and the file is checked with ffprobe / Pillow before use.
Pages of YouTube, TikTok, Instagram, Facebook… go through studio.web_video (opt-in, rights confirmed).
"""
import ipaddress, os, re, socket, uuid
from pathlib import Path
from urllib.parse import urlsplit, quote

import requests

from .photos import UA   # Wikimedia asks for a descriptive User-Agent
MAX = 100_000_000
KINDS = {'image': ('image/',), 'video': ('video/',), 'audio': ('audio/',)}


def _public(url):
    u = urlsplit(url)
    if u.scheme != 'https' or not u.hostname or u.username or u.password or u.port not in (None, 443): raise ValueError('רק קישור https ציבורי')
    h = u.hostname.lower()
    if h == 'localhost' or h.endswith(('.local', '.internal', '.lan')): raise ValueError('כתובת פנימית נחסמה')
    if re.fullmatch(r'[\d.]+|\[?[0-9a-f:]+\]?', h): raise ValueError('השתמשו בשם אתר, לא בכתובת IP')
    try: infos = socket.getaddrinfo(h, 443, proto=socket.IPPROTO_TCP)
    except socket.gaierror:
        if os.getenv('HTTPS_PROXY') or os.getenv('https_proxy'): return url   # resolved by the proxy, which only reaches public hosts
        raise ValueError('האתר לא נמצא')
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast or ip.is_unspecified: raise ValueError('כתובת פנימית נחסמה')
    return url


def search(query, n=6, lang='he'):
    """Web results [{title, url, snippet, source}] and which engine answered."""
    q = (query or '').strip()[:300]
    if not q: raise ValueError('מה לחפש?')
    if os.getenv('BRAVE_API_KEY'):
        r = requests.get('https://api.search.brave.com/res/v1/web/search', params={'q': q, 'count': n, 'search_lang': 'he' if lang == 'he' else 'en'},
                         headers={**UA, 'Accept': 'application/json', 'X-Subscription-Token': os.environ['BRAVE_API_KEY']}, timeout=20)
        r.raise_for_status()
        res = [{'title': x.get('title', ''), 'url': x.get('url', ''), 'snippet': re.sub('<[^>]+>', '', x.get('description', '')), 'source': 'Brave'} for x in (r.json().get('web') or {}).get('results', [])[:n]]
        return {'engine': 'Brave Search', 'results': res}
    if os.getenv('TAVILY_API_KEY'):
        r = requests.post('https://api.tavily.com/search', json={'query': q, 'max_results': n}, headers={**UA, 'Authorization': 'Bearer ' + os.environ['TAVILY_API_KEY']}, timeout=30)
        r.raise_for_status()
        return {'engine': 'Tavily', 'results': [{'title': x.get('title', ''), 'url': x.get('url', ''), 'snippet': x.get('content', '')[:400], 'source': 'Tavily'} for x in r.json().get('results', [])[:n]]}
    out = []
    for lg in ([lang, 'en'] if lang != 'en' else ['en']):
        r = requests.get(f'https://{lg}.wikipedia.org/w/api.php', params={'action': 'query', 'list': 'search', 'srsearch': q, 'srlimit': n, 'format': 'json', 'utf8': 1}, headers=UA, timeout=20)
        r.raise_for_status()
        for x in r.json().get('query', {}).get('search', []):
            out.append({'title': x['title'], 'url': f'https://{lg}.wikipedia.org/wiki/' + quote(x['title'].replace(' ', '_')), 'snippet': re.sub('<[^>]+>', '', x.get('snippet', '')), 'source': 'Wikipedia'})
        if len(out) >= n: break
    return {'engine': 'Wikipedia (בלי מפתח; לחיפוש רשת מלא שמרו מפתח Brave או Tavily)', 'results': out[:n]}


def images(query, n=8):
    """Reference images with licence and credit (Commons, Openverse)."""
    from . import photos
    out = []
    for fn in (photos.commons, photos.openverse):
        try: out += fn(query, n)
        except Exception: pass
        if len(out) >= n: break
    return out[:n]


def fetch_media(url, dest_dir, kind=None):
    """Download a direct media link into dest_dir/<uuid>. Returns {'upload_id', 'kind', 'bytes', 'url'}."""
    _public(url); d = Path(dest_dir); d.mkdir(parents=True, exist_ok=True); uid = uuid.uuid4().hex; f = d / uid
    r = requests.get(url, headers=UA, timeout=(10, 60), stream=True, allow_redirects=False)
    try:
        hops = 0
        while r.is_redirect and hops < 4:   # follow redirects by hand so each hop is checked
            nxt = requests.compat.urljoin(url, r.headers.get('location', '')); _public(nxt); r.close(); url = nxt; hops += 1
            r = requests.get(url, headers=UA, timeout=(10, 60), stream=True, allow_redirects=False)
        if r.is_redirect: raise ValueError('יותר מדי הפניות')
        if r.status_code == 429: raise ValueError('האתר מגביל כרגע הורדות (יותר מדי בקשות). נסו שוב בעוד דקה.')
        if r.status_code >= 400: raise ValueError(f'האתר החזיר שגיאה {r.status_code} — הקישור לא זמין להורדה')
        ctype = (r.headers.get('content-type') or '').split(';')[0].strip().lower()
        if int(r.headers.get('content-length') or 0) > MAX: raise ValueError('הקובץ גדול מ-100MB')
        got = 0
        with f.open('wb') as o:
            for chunk in r.iter_content(65536):
                got += len(chunk)
                if got > MAX: o.close(); f.unlink(missing_ok=True); raise ValueError('הקובץ גדול מ-100MB')
                o.write(chunk)
    finally:
        r.close()
    try:
        k = _kind(f, ctype)
        if kind and k != kind: raise ValueError(f'הקישור הוא {k}, לא {kind}')
    except Exception:
        f.unlink(missing_ok=True); raise
    return {'upload_id': uid, 'kind': k, 'bytes': got, 'url': url}


def _kind(f, ctype=''):
    from .core import probe
    try:
        from PIL import Image
        with Image.open(f) as im: im.verify()
        return 'image'
    except Exception:
        pass
    try: streams = probe(f)['streams']
    except Exception: raise ValueError('הקישור לא מוביל לקובץ תמונה / וידאו / שמע' + (f' ({ctype})' if ctype else ''))
    if any(s.get('codec_type') == 'video' and s.get('disposition', {}).get('attached_pic') != 1 for s in streams): return 'video'
    if any(s.get('codec_type') == 'audio' for s in streams): return 'audio'
    raise ValueError('אין בקובץ וידאו או שמע')
