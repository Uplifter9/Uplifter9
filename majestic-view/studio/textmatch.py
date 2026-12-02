"""Whole-word keyword matching for Hebrew and English.

Hebrew attaches prefixes (ו ה ב כ ל מ ש) to words, so plain substring search gives false hits
("ים" inside "בהרים", "קול" inside "קולנועי"). A keyword matches only as a whole word, optionally
preceded by up to two prefix letters. Multi-word keywords match as a phrase.
"""
import re
from functools import lru_cache

PREFIX = '[והבכלמש]{0,2}'

@lru_cache(maxsize=4096)
def _rx(word):
    w = re.escape(word.lower().strip())
    if re.search(r'[֐-׿]', word):
        return re.compile(rf'(?<![֐-׿\w]){PREFIX}{w}(?![֐-׿\w])')
    return re.compile(rf'(?<![\w]){w}(?![\w])')

def has(text, word):
    return bool(_rx(word).search((text or '').lower()))

def find(text, words):
    """First keyword (in list order) present in text, else None."""
    for w in words:
        if has(text, w): return w
    return None

def position(text, word):
    m = _rx(word).search((text or '').lower()); return m.start() if m else -1
