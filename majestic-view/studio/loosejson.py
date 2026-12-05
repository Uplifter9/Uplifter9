"""Forgiving JSON reader for what chat apps actually paste back.

Repairs, in one pass, the things that made "JSON לא תקין" appear:
  * Hebrew abbreviations with a plain double quote inside a string: צה"ל, ארה"ב, ש"ח, ד"ר
    (a quote is a closing quote only when the next non-space char is , } ] : or the end)
  * typographic quotes “ ” „ as delimiters, single-quoted strings, unquoted keys
  * trailing commas, missing commas between items, // and /* */ comments
  * raw newlines / tabs inside strings, BOM / zero-width chars / NBSP
  * markdown fences and text around the JSON, True/False/None, and a reply cut off in the middle
The same algorithm runs on the phone (agent.html: looseJson) so both behave alike.
"""
import json
import re

_ZW = re.compile('[﻿​‌‍‎‏‪-‮⁦-⁩]')
OPEN_Q = '"“”„'
WORD = re.compile(r'[A-Za-z_$֐-׿][\w$֐-׿.\-]*')
CONST = {'true': 'true', 'false': 'false', 'null': 'null', 'True': 'true', 'False': 'false', 'None': 'null', 'NaN': 'null', 'undefined': 'null'}


def _body(t):
    t = _ZW.sub('', t).replace(' ', ' ').replace('：', ':')
    blocks = re.findall(r'```[a-zA-Z]*\s*([\s\S]*?)```', t)
    blocks = [b for b in blocks if '{' in b or '[' in b]
    if blocks: t = max(blocks, key=len)
    starts = [i for i in (t.find('{'), t.find('[')) if i >= 0]
    if not starts: raise ValueError('לא נמצא JSON בטקסט שהודבק')
    return t[min(starts):]


def repair(text):
    t = _body(text); n = len(t); out = []; stack = []; i = 0; q = None

    def last():
        k = len(out) - 1
        while k >= 0 and out[k].isspace(): k -= 1
        return out[k] if k >= 0 else ''

    def drop_comma():
        k = len(out) - 1
        while k >= 0 and out[k].isspace(): k -= 1
        if k >= 0 and out[k] == ',': del out[k]

    def need_comma():
        if last() and last()[-1] in '}]"0123456789el' and stack and last() not in ('[', '{', ',', ':'): out.append(',')

    while i < n:
        c = t[i]
        if q:   # inside a string
            if c == '\\':
                out.append(t[i:i + 2]); i += 2; continue
            if (q == '"' and c in OPEN_Q) or (q == "'" and c == "'"):
                j = i + 1
                while j < n and t[j] in ' \t\r\n': j += 1
                nxt = t[j] if j < n else ''
                if nxt in ',}]:' or nxt == '' or (nxt in OPEN_Q and q == '"') or (nxt == '/' and t[j + 1:j + 2] in ('/', '*')):
                    out.append('"'); q = None
                else:
                    out.append('\\"')
                i += 1; continue
            if c == '"': out.append('\\"')
            elif c == '\n': out.append('\\n')
            elif c == '\t': out.append('\\t')
            elif c == '\r' or ord(c) < 0x20: pass
            else: out.append(c)
            i += 1; continue
        if c in OPEN_Q or c == "'":
            need_comma(); q = '"' if c != "'" else "'"; out.append('"'); i += 1; continue
        if c == '/' and t[i + 1:i + 2] == '/':
            while i < n and t[i] != '\n': i += 1
            continue
        if c == '/' and t[i + 1:i + 2] == '*':
            e = t.find('*/', i + 2); i = n if e < 0 else e + 2; continue
        if c in '{[':
            need_comma(); stack.append(c); out.append(c); i += 1; continue
        if c in '}]':
            drop_comma()
            if stack: stack.pop()
            out.append('}' if c == '}' else ']'); i += 1
            if not stack: break
            continue
        if c == ',':
            if last() not in (',', '[', '{'): out.append(',')
            i += 1; continue
        m = WORD.match(t, i)
        if m:
            w = m.group(); j = m.end()
            while j < n and t[j] in ' \t': j += 1
            need_comma()
            if j < n and t[j] == ':': out.append(json.dumps(w))
            elif w in CONST: out.append(CONST[w])
            else:   # a bare word as a value: read to the end of the value
                e = i
                while e < n and t[e] not in ',}]\n': e += 1
                out.append(json.dumps(t[i:e].strip(), ensure_ascii=False)); j = e
            i = j; continue
        if c in '-+.0123456789':
            m2 = re.match(r'[-+]?(\d+\.?\d*|\.\d+)([eE][-+]?\d+)?', t[i:])
            if m2:
                need_comma(); num = m2.group().lstrip('+')
                if num.startswith('.'): num = '0' + num
                if num.endswith('.'): num += '0'
                out.append(num); i += m2.end(); continue
        out.append(c); i += 1
    if q: out.append('"')
    drop_comma()
    if out and last() == ':': out.append('null')
    for s in reversed(stack): drop_comma(); out.append('}' if s == '{' else ']')
    return ''.join(out)


def loads(text):
    """json.loads first; on failure, repair and try again. Raises ValueError with a clear Hebrew message."""
    if not isinstance(text, str): return text
    s = text.strip()
    try:
        return json.loads(_body(s))
    except ValueError:
        pass
    try:
        return json.loads(repair(s))
    except json.JSONDecodeError as e:
        raise ValueError(f'ה-JSON שהודבק פגום גם אחרי תיקון אוטומטי ({e.msg}, תו {e.pos}). נסו להעתיק שוב את כל התשובה, כולל הסוגריים {{ }}.')
