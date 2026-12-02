"""Free factual script source: Wikipedia (CC BY-SA). Used when there is no user script and no AI model.

Finds the article for the topic (Hebrew first, then English), takes the plain-text extract, splits it
into short narration sentences and records attribution for the description/credits.
"""
import re
from urllib.parse import quote
from .photos import _get

def _clean(t):
    t = re.sub(r'\([^()]*\)', '', t); t = re.sub(r'\[[^\]]*\]', '', t); t = re.sub(r'\s+', ' ', t)
    return t.strip()

def article(topic, lang='he'):
    for lg in [lang or 'he']:  # same language as the video only
        try:
            hits = _get(f'https://{lg}.wikipedia.org/w/api.php?action=query&format=json&list=search&srlimit=1&srsearch={quote(topic)}').json().get('query', {}).get('search', [])
            if not hits: continue
            title = hits[0]['title']
            pages = _get(f'https://{lg}.wikipedia.org/w/api.php?action=query&format=json&prop=extracts&explaintext=1&exsectionformat=plain&titles={quote(title)}').json()['query']['pages']
            text = next(iter(pages.values())).get('extract', '')
            if len(text) > 200: return {'title': title, 'lang': lg, 'text': text, 'url': f'https://{lg}.wikipedia.org/wiki/{quote(title.replace(" ", "_"))}'}
        except Exception:
            continue
    return None

def script(topic, n_sentences, lang='he'):
    """Return (lines, source) or (None, None)."""
    a = article(topic, lang)
    if not a: return None, None
    body = re.split(r'\n\s*(?:ראו גם|הערות שוליים|קישורים חיצוניים|לקריאה נוספת|See also|References|External links|Notes|Further reading)\s*\n', a['text'])[0]
    sents = []
    for para in body.split('\n'):
        para = _clean(para)
        if len(para) < 40: continue
        for s_ in re.split(r'(?<=[.!?])\s+', para):
            s_ = s_.strip()
            if 25 <= len(s_) <= 220 and not s_.endswith(':'): sents.append(s_)
    if len(sents) < 2: return None, None
    if len(sents) > n_sentences:
        if n_sentences <= 14: sents = sents[:n_sentences]   # short video: the opening, in order
        else:  # long video: consecutive blocks of 4 spread over the article, so each block reads coherently
            blocks = [sents[i:i + 4] for i in range(0, len(sents), 4)]; k = max(1, n_sentences // 4); step = len(blocks) / k
            sents = [x for i in range(k) for x in blocks[min(len(blocks) - 1, int(i * step))]][:n_sentences]
    return sents, {'title': a['title'], 'url': a['url'], 'license': 'CC BY-SA 4.0', 'lang': a['lang']}
