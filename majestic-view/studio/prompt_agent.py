"""Prompt agent: one line of free text (Hebrew or English) -> production plan -> project JSON.

Deterministic and transparent: every decision is listed in the plan with the reason ("זוהה: ...").
It never invents facts. When no script is supplied it builds a heading outline from the topic and
says so; a configured AI Director (LLM API) or the host agent (MCP) can write the full script.
"""
import re, math, copy
from .formats import FORMATS, VIDEO_PROVIDERS, THEMES_HE

MAX_SECONDS = 10800          # 3 hours, rendered in chapters
CHAPTER_SECONDS = 300        # long videos are split into ~5 minute chapters rendered in parallel
SCENE_SECONDS = {'reel': 3.5, 'kinetic': 4, 'trailer': 3, 'listicle': 6, 'documentary': 8, 'course': 9, 'music': 5, 'lyric': 4, 'news': 6, 'quote': 6, 'event': 5, 'slideshow': 5}
GEN_FRIENDLY = {'aurora', 'kenburns', 'cinema3d', 'painted', 'cardboard', 'title', 'quote', 'lyrics', 'news', 'kinetic'}
DATA_STYLES = {'infographic', 'listicle', 'compare', 'timeline', 'countdown'}

HEB_NUM = {'אחת': 1, 'אחד': 1, 'שתי': 2, 'שתיים': 2, 'שני': 2, 'שניים': 2, 'שלוש': 3, 'שלושה': 3, 'ארבע': 4, 'ארבעה': 4, 'חמש': 5, 'חמישה': 5,
           'שש': 6, 'שישה': 6, 'שבע': 7, 'שבעה': 7, 'שמונה': 8, 'תשע': 9, 'תשעה': 9, 'עשר': 10, 'עשרה': 10, 'עשרים': 20, 'שלושים': 30, 'ארבעים': 40, 'חמישים': 50, 'שישים': 60}

def _num(tok):
    tok = tok.strip()
    if re.fullmatch(r'\d+(?:\.\d+)?', tok): return float(tok)
    return HEB_NUM.get(tok)

def parse_duration(text):
    t = text.lower()
    fixed = [(r'שעתיים', 7200), (r'חצי\s*שעה', 1800), (r'רבע\s*שעה', 900), (r'דקה\s*וחצי', 90), (r'חצי\s*דקה', 30), (r'דקותיים', 120)]
    for pat, sec in fixed:
        if re.search(pat, t): return sec, pat
    m = re.search(r'(\d+(?:\.\d+)?|[א-ת]+)\s*(?:-\s*)?(שעות|שעה|hours?|h\b)', t)
    if m and _num(m.group(1)): return _num(m.group(1)) * 3600, m.group(0)
    m = re.search(r'(\d+(?:\.\d+)?|[א-ת]+)\s*(?:-\s*)?(דקות|דק\'|דק\b|minutes?|mins?\b)', t)
    if m and _num(m.group(1)): return _num(m.group(1)) * 60, m.group(0)
    m = re.search(r'(\d+(?:\.\d+)?|[א-ת]+)\s*(?:-\s*)?(שניות|שנ\'|seconds?|secs?\b|s\b)', t)
    if m and _num(m.group(1)): return _num(m.group(1)), m.group(0)
    if re.search(r'(^|\s)שעה($|[\s,.])', t): return 3600, 'שעה'
    if re.search(r'(^|\s)דקה($|[\s,.])', t): return 60, 'דקה'
    return None, None

def find(text, table):
    low = text.lower()
    for value, words in table:
        for w in words:
            if w in low: return value, w
    return None, None

RATIOS = [('9:16', ['9:16', 'אנכי', 'לאורך', 'ריל', 'טיקטוק', 'tiktok', 'סטורי', 'story', 'shorts', 'שורט', 'vertical']),
          ('1:1', ['1:1', 'ריבועי', 'ריבוע', 'square']), ('4:5', ['4:5', 'פוסט', 'פיד']),
          ('16:9', ['16:9', 'אופקי', 'לרוחב', 'יוטיוב', 'youtube', 'רחב', 'horizontal', 'מסך מלא'])]
MODES = [('generative', ['גנרטיבי בלבד', 'רק גנרטיבי', 'רק ai', 'רק בינה', 'כולו גנרטיבי', 'הכל גנרטיבי', 'generative only', 'fully generative']),
         ('code', ['רק קוד', 'קוד בלבד', 'ללא ai', 'בלי ai', 'בלי בינה', 'ללא בינה', 'חינם', 'בחינם', 'מקומי', 'code only', 'no ai']),
         ('hybrid', ['משולב', 'היברידי', 'שילוב', 'hybrid', 'גם קוד וגם', 'קוד ו-ai', 'קוד ובינה'])]
PROVIDERS = [('veo', ['veo', 'ויאו', 'וו׳או', 'גוגל']), ('kling', ['kling', 'קלינג']), ('runway', ['runway', 'ראנוויי', 'רנוויי']),
             ('meta', ['meta', 'מטא', 'vibes']), ('sora', ['sora', 'סורה']), ('minimax', ['minimax', 'hailuo', 'מינימקס', 'הילואו']),
             ('grok', ['grok', 'גרוק']), ('midjourney', ['midjourney', 'מידג׳רני', "מידג'רני"])]
ROUTES = [('mcp', ['mcp']), ('browser', ['דפדפן', 'browser']), ('api', [' api', 'api '])]
QUALITY = [(2160, ['4k', '2160']), (1080, ['1080', 'full hd', 'fullhd', 'איכות גבוהה', 'hd מלא']), (480, ['480', 'חסכוני']), (360, ['360', 'טיוטה', 'draft', 'מהיר'])]
THEMES = [(k, [v, k]) for k, v in THEMES_HE.items()] + [('candy', ['ורוד', 'צבעוני']), ('mono', ['שחור לבן', 'שחור-לבן']), ('ocean', ['כחול']), ('mint', ['ירוק']), ('sunset', ['כתום', 'חם']), ('gold', ['יוקרתי', 'זהוב'])]
VOICES = [('none', ['בלי קריינות', 'ללא קריינות', 'בלי קול', 'ללא קול', 'no voice', 'no narration']),
          ('elevenlabs', ['elevenlabs', 'אלבן לאבס', 'אילבן']), ('cartesia', ['cartesia', 'קרטזיה']),
          ('local', ['קריינות', 'קריין', 'מדובב', 'עם קול', 'קול', 'narration', 'voiceover', 'voice'])]


def detect_format(text):
    """Earliest keyword in the instruction wins (ties -> longer keyword)."""
    low = text.lower(); best, key, hit = 'explainer', None, None
    for fid, f in FORMATS.items():
        for kw in f['keywords']:
            pos = low.find(kw)
            if pos >= 0 and (key is None or (pos, -len(kw)) < key): best, key, hit = fid, (pos, -len(kw)), kw
    return best, hit

def extract_topic(text):
    first = re.split(r'[\n:]', text, 1)[0]
    m = re.search(r'(?:^|\s)(?:על|בנושא|about|on)\s+(.+)', first)
    topic = m.group(1) if m else first
    topic = re.split(r'[,.;!?]|\s(?:באורך|של\s+\d|ב-?\d|עם\s|אנכי|אופקי|ריבועי|בסגנון|במצב)', topic)[0].strip(' "\'״׳-')
    return topic[:140] or 'Majestic View'

def extract_script(text):
    """Script = text after 'תסריט:'/'script:' or lines after the first one, or quoted text."""
    m = re.search(r'(?:תסריט|טקסט|script|מילים)\s*[:：]\s*(.+)$', text, re.S | re.I)
    body = m.group(1) if m else ('\n'.join(text.split('\n')[1:]) if text.count('\n') >= 1 else '')
    if not body.strip():
        q = re.findall(r'[״"“](.+?)[״"”]', text, re.S)
        body = '\n'.join(q) if q and sum(len(x) for x in q) > 40 else ''
    lines = []
    for raw in re.split(r'\n+', body):
        raw = re.sub(r'^\s*(?:[-*•]|\d+[.)])\s*', '', raw).strip()
        if not raw: continue
        lines += [x.strip() for x in re.split(r'(?<=[.!?。])\s+', raw) if x.strip()]
    return lines[:2000]

OUTLINES = {
    'default': ['{t}', 'מה זה {t}?', 'איך זה עובד', 'הרעיון המרכזי', 'דוגמה מהחיים', 'מה חשוב לזכור', 'טעויות נפוצות', 'הצעד הבא', 'סיכום: {t}'],
    'promo': ['{t}', 'הבעיה שכולם מכירים', 'הפתרון: {t}', 'יתרון ראשון', 'יתרון שני', 'יתרון שלישי', 'נסו עכשיו'],
    'listicle': ['{t}', 'פריט ראשון', 'פריט שני', 'פריט שלישי', 'פריט רביעי', 'פריט חמישי', 'סיכום'],
    'tutorial': ['{t}', 'מה צריך להכין', 'שלב ראשון', 'שלב שני', 'שלב שלישי', 'בדיקה', 'סיום'],
    'news': ['{t}', 'מה קרה', 'מי מעורב', 'מה המשמעות', 'מה הלאה'],
    'story': ['{t}', 'היה היה פעם…', 'יום אחד קרה משהו מפתיע', 'הגיבור יצא לדרך', 'האתגר הגדול', 'והסוף הטוב'],
    'documentary': ['{t}', 'ההתחלה', 'הרקע', 'נקודת המפנה', 'האנשים', 'ההשפעה', 'היום', 'מבט קדימה'],
    'event': ['{t}', 'אתם מוזמנים!', 'התאריך והמקום', 'נתראה שם'],
    'trailer': ['{t}', 'בקרוב', 'הכל עומד להשתנות', '{t}'],
    'quote': ['{t}'],
}

def outline(fmt, topic, n):
    base = OUTLINES.get(fmt, OUTLINES['default']); lines = [x.format(t=topic) for x in base]
    if n <= len(lines): return lines[:max(1, n)]
    out = [lines[0]]; body = lines[1:-1] or lines; k = 0
    while len(out) < n - 1:
        out.append(body[k % len(body)] + ('' if k < len(body) else f' ({k // len(body) + 1})')); k += 1
    return out + [lines[-1]]


def parse(text, overrides=None):
    """Free prompt -> settings + human-readable list of what was detected."""
    if not isinstance(text, str) or not text.strip(): raise ValueError('כתבו מה תרצו ליצור')
    if len(text) > 60000: raise ValueError('הפרומפט ארוך מדי (עד 60,000 תווים)')
    o = overrides or {}; notes = []
    full = text
    m = re.search(r'(?:תסריט|טקסט|script|מילים)\s*[:：]', text, re.I)
    text = text[:m.start()] if m else text.split('\n', 1)[0]   # settings are read from the instruction only
    fmt, hit = detect_format(text)
    if o.get('format') in FORMATS: fmt, hit = o['format'], 'בחירה ידנית'
    F = FORMATS[fmt]; notes.append(f"סוג: {F['name']}" + (f" (זוהה: «{hit}»)" if hit else ' (ברירת מחדל)'))
    sec, why = parse_duration(text)
    if o.get('seconds'): sec, why = float(o['seconds']), 'בחירה ידנית'
    script = o.get('script_lines') or extract_script(full)
    if not sec and script:
        words = sum(len(x.split()) for x in script); sec = max(len(script) * SCENE_SECONDS.get(fmt, 6) * .8, words / 2.3); why = 'לפי אורך התסריט'
    seconds = float(min(MAX_SECONDS, max(3, sec or F['seconds'])))
    notes.append(f"אורך: {fmt_time(seconds)}" + (f" (זוהה: «{why}»)" if why else ' (ברירת מחדל לסוג)'))
    ratio, why = find(text, RATIOS); ratio = o.get('ratio') or ratio or F['ratio']; notes.append(f'יחס: {ratio}' + (f' (זוהה: «{why}»)' if why else ''))
    mode, why = find(text, MODES); mode = o.get('mode') or mode or F.get('default_mode', 'code')
    provider, pwhy = find(text, PROVIDERS); provider = o.get('video_provider') or provider
    if provider and mode == 'code' and not why: mode = 'hybrid'; why = f'אוזכר {VIDEO_PROVIDERS[provider]}'
    notes.append({'code': 'מצב: קוד בלבד (חינם)', 'hybrid': 'מצב: משולב קוד + גנרטיבי', 'generative': 'מצב: גנרטיבי בלבד'}[mode] + (f' (זוהה: «{why}»)' if why else ''))
    route, rwhy = find(' ' + text + ' ', ROUTES); route = o.get('route') or route or 'auto'
    voice, vwhy = find(text, VOICES); voice = o.get('voice') or voice or 'none'
    language = o.get('language') or ('en' if re.search(r'באנגלית|in english', text, re.I) else ('he' if re.search(r'[א-ת]', text) else 'en'))
    music_src = 'suno' if re.search(r'suno|סונו', text, re.I) else None
    music = bool(o.get('music', re.search(r'מוזיק|music|שיר|קליפ|פסקול', text, re.I)))
    quality, qwhy = find(text, QUALITY); quality = int(o.get('resolution') or quality or (480 if seconds > 1800 else 720))
    theme, _ = find(text, THEMES); theme = o.get('theme') or theme or F['theme']
    topic = (o.get('topic') or extract_topic(text)).strip()
    s = {'format': fmt, 'topic': topic, 'seconds': seconds, 'ratio': ratio, 'mode': mode, 'video_provider': provider or 'meta', 'route': route,
         'voice': voice, 'language': language, 'music': music, 'music_source': music_src, 'resolution': quality, 'theme': theme,
         'generated_percent': int(o.get('generated_percent', 40 if mode == 'hybrid' else 100 if mode == 'generative' else 0)),
         'max_generations': int(o.get('max_generations', 12)), 'script': script, 'images': o.get('images', []), 'fps': int(o.get('fps', 30 if quality <= 1080 else 24)),
         'authorized': o.get('authorized') is True}
    notes.append(f'קריינות: ' + {'none': 'ללא', 'local': 'קול מקומי (eSpeak)', 'elevenlabs': 'ElevenLabs', 'cartesia': 'Cartesia'}[voice])
    notes.append(f"איכות: {quality}p, ערכת צבע: {THEMES_HE.get(theme, theme)}")
    if mode != 'code': notes.append(f"ספק וידאו: {VIDEO_PROVIDERS.get(s['video_provider'])}, ערוץ: " + {'auto': 'אוטומטי (MCP ← דפדפן ← API)', 'mcp': 'MCP', 'browser': 'דפדפן', 'api': 'API'}[route])
    return s, notes

def fmt_time(sec):
    sec = int(round(sec))
    if sec < 60: return f'{sec} שניות'
    if sec < 3600: return f'{sec // 60}:{sec % 60:02d} דקות'
    return f'{sec // 3600}:{sec % 3600 // 60:02d} שעות'


def content_style(line):
    """Pick a style from what the line contains (data beats the recipe)."""
    years = re.findall(r'\b(1[5-9]\d\d|20\d\d)\b', line)
    nums = [x for x in re.findall(r'(?<![\w.])\d[\d,]*(?:\.\d+)?%?', line) if not re.fullmatch(r'(1[5-9]\d\d|20\d\d)', x)]
    if len(years) >= 2: return 'timeline'
    if len(nums) >= 3: return 'infographic'
    if any(x.endswith('%') or float(x.rstrip('%').replace(',', '')) >= 100 for x in nums): return 'infographic'
    if re.search(r'\s(?:מול|לעומת|vs\.?|versus)\s', line): return 'compare'
    if re.search(r'\s[—–]\s*[^—–]{2,40}$', line) or re.match(r'^\s*[״"“]', line): return 'quote'
    return None

def _scene_from_line(style, line, i, n, s, img):
    sc = {'style': style, 'narration': line, 'theme': s['theme']}
    short = line if len(line) <= 90 else re.split(r'[,:;—–-]\s', line, 1)[0][:90]
    rest = line[len(short):].strip(' ,:;—–-') if short != line else ''
    nums = [float(x.replace(',', '')) for x in re.findall(r'(?<![\w.])\d[\d,]*(?:\.\d+)?', line)]
    years = re.findall(r'\b(1[5-9]\d\d|20\d\d)\b', line)
    if style == 'infographic':
        if len(nums) >= 2: sc.update(title=re.sub(r'[\d,.%]+', '', short).strip() or s['topic'], values=nums[:8], labels=[str(int(v)) if v.is_integer() else str(v) for v in nums[:8]], unit='%' if '%' in line else '')
        elif len(nums) == 1: sc.update(chart='counter', title=s['topic'], values=nums, labels=[re.sub(r'[\d,.]+%?', '', line).strip()[:80]], unit='%' if '%' in line else '')
        else: sc['style'] = 'aurora'
    elif style == 'timeline':
        items = [x.strip() for x in re.split(r'[,;]', line) if re.search(r'\b(1[5-9]\d\d|20\d\d)\b', x)]
        if len(items) >= 2: sc.update(title=s['topic'], items=items)
        else: sc['style'] = 'aurora'
    elif style == 'compare':
        parts = re.split(r'\s(?:מול|לעומת|vs\.?|versus)\s', line)
        if len(parts) == 2: sc.update(title=line, left_title=parts[0][-40:], right_title=parts[1][:40], left=[], right=[])
        else: sc['style'] = 'listicle'
    elif style == 'kenburns' and not img: sc['style'] = 'aurora'
    elif style == 'countdown': sc.update(number=3, title=short)
    if sc['style'] in ('aurora', 'kenburns', 'news', 'title', 'cardboard', 'painted', 'cinema3d', '3d'):
        sc.update(title=short, subtitle=rest or ('' if i else s['topic'] if short != s['topic'] else ''))
    if sc['style'] == 'listicle': sc.update(title=short, subtitle=rest, number=sc.get('number', str(i)))
    if sc['style'] == 'quote':
        m = re.search(r'\s[—–-]\s*([^—–-]{2,40})$', line); sc.update(narration=line[:m.start()] if m else line, author=m.group(1) if m else '')
    if img: sc['image'] = img
    return sc


def build(s, config=None):
    """Settings -> (project dict, plan dict). Generative scenes are marked, not fetched here."""
    F = FORMATS[s['format']]; topic = s['topic']; seconds = s['seconds']; warnings = []
    per = SCENE_SECONDS.get(s['format'], 6.0)
    if s['script']:
        lines = list(s['script']); source = 'script'
        if lines[0] != topic and F['intro'] in ('title', 'countdown'): lines = [topic] + lines
    else:
        n = max(2, min(2000, round(seconds / per))); lines = outline(s['format'], topic, n); source = 'outline'
        warnings.append('לא סופק תסריט — נבנה שלד כותרות מהנושא (בלי עובדות מומצאות). להפקה מלאה הדביקו תסריט אחרי "תסריט:" או חברו AI Director / סוכן MCP.')
    n = len(lines); dur = max(1.5, min(300, seconds / n))
    long_form = seconds > 480 or n > 60
    chapters = max(1, math.ceil(seconds / CHAPTER_SECONDS)) if long_form else 1
    body = F['body']; scenes = []; imgs = s.get('images') or []; numbered = F.get('numbered')
    for i, line in enumerate(lines):
        if i == 0: style = F['intro']
        elif i == n - 1 and n > 2: style = F['outro']
        else: style = body[(i - 1) % len(body)]
        if 0 < i < n - 1 and s['format'] not in ('music', 'lyric', 'podcast', 'kinetic') and source == 'script': style = content_style(line) or style
        img = imgs[(i - 1) % len(imgs)] if imgs and style in ('kenburns', 'aurora', 'title') else None
        sc = _scene_from_line(style, line, i if numbered or style == 'listicle' else i, n, s, img)
        if numbered and sc['style'] == 'listicle': sc['number'] = str(i)
        sc.update(id=f's{i + 1:04d}', duration_seconds=round(dur, 2), seed=42 + i)
        on_screen = (sc.get('title') or '') + ' ' + (sc.get('subtitle') or '')
        if sc['style'] in ('kinetic', 'lyrics', 'quote') or (sc.get('narration') and sc['narration'].strip() in on_screen): sc['captions'] = False
        if long_form: sc['chapter'] = min(chapters, int(i * chapters / n) + 1)
        scenes.append(sc)
    # Chapter title cards for long videos
    if long_form and chapters > 1:
        seen = set(); out = []
        for sc in scenes:
            c = sc['chapter']
            if c not in seen and c > 1:
                seen.add(c); out.append({'id': f'c{c:03d}', 'style': 'title', 'title': f'פרק {c}', 'subtitle': sc.get('title') or sc.get('narration', '')[:60], 'duration_seconds': 3, 'chapter': c, 'theme': s['theme'], 'captions': False, 'seed': 900 + c})
            seen.add(c); out.append(sc)
        scenes = out
    # Generative selection
    gen = []
    if s['mode'] in ('hybrid', 'generative'):
        cand = [i for i, sc in enumerate(scenes) if s['mode'] == 'generative' or (sc['style'] in GEN_FRIENDLY and sc['style'] not in DATA_STYLES and i not in (0, len(scenes) - 1))]
        k = len(cand) if s['mode'] == 'generative' else min(len(cand), max(1, round(len(cand) * s['generated_percent'] / 100)))
        k = min(k, s['max_generations'])
        if k < len(cand) and s['mode'] == 'generative': warnings.append(f"מגבלת תקציב: רק {k} מתוך {len(cand)} סצנות יופקו גנרטיבית; השאר בקוד. הגדילו 'מקסימום בקשות' כדי להפיק את כולן.")
        pick = sorted({cand[min(len(cand) - 1, int((j + .5) * len(cand) / k))] for j in range(k)}) if k else []
        for i in pick:
            sc = scenes[i]; sc['generate'] = {'provider': s['video_provider'], 'prompt': gen_prompt(s, sc)}; gen.append(sc['id'])
    voice = {'provider': s['voice'], 'language': s['language'], 'route': 'api'}
    project = {'title': topic, 'brand': 'MAJESTIC VIEW', 'language': s['language'], 'ratio': s['ratio'], 'resolution': s['resolution'], 'fps': s['fps'],
               'theme': s['theme'], 'voice': voice, 'captions': s['voice'] != 'none', 'procedural_music': bool(s['music']), 'scenes': scenes,
               'meta': {'format': s['format'], 'mode': s['mode'], 'agent': 'prompt_agent', 'script_source': source}}
    routes_info = None
    if gen:
        from . import agent
        try:
            r = agent.choose(config or {}, s['video_provider'], s['route']); routes_info = {'provider': s['video_provider'], 'route': r, 'ready': True}
        except ValueError as e:
            routes_info = {'provider': s['video_provider'], 'route': s['route'], 'ready': False, 'error': str(e)}
            warnings.append(f"הספק {VIDEO_PROVIDERS.get(s['video_provider'])} עדיין לא מחובר ({s['route']}). חברו אותו במרכז החיבורים (MCP / דפדפן / API), או עברו למצב 'קוד בלבד'.")
        if not s.get('authorized'): warnings.append('הפקה גנרטיבית צורכת קרדיטים אצל הספק — יש לסמן אישור הוצאה לפני ההפקה.')
    if s['voice'] in ('elevenlabs', 'cartesia') and not s.get('authorized'): warnings.append('קריינות בספק חיצוני דורשת אישור הוצאה.')
    if s['format'] == 'music': warnings.append('קליפ מוזיקלי משתמש במסלול המאסטרקליפ: שיר מקומי, קובץ שהועלה או Suno.')
    plan = {'format': s['format'], 'format_name': F['name'], 'mode': s['mode'], 'seconds': seconds, 'duration_text': fmt_time(seconds), 'scenes': len(scenes),
            'chapters': chapters, 'long_form': long_form, 'generative_scenes': len(gen), 'code_scenes': len(scenes) - len(gen),
            'script_source': source, 'routes': routes_info, 'warnings': warnings,
            'storyboard': [{'id': sc['id'], 'style': sc['style'], 'text': (sc.get('title') or sc.get('narration') or '')[:120], 'seconds': sc['duration_seconds'],
                            'generative': bool(sc.get('generate')), 'chapter': sc.get('chapter', 1)} for sc in scenes[:400]]}
    blocking = [w for w in warnings if 'לא מחובר' in w or 'אישור הוצאה' in w]
    plan['can_render'] = not blocking
    return project, plan

def gen_prompt(s, sc):
    base = sc.get('title') or sc.get('narration') or s['topic']
    look = {'documentary': 'documentary, natural light, 35mm', 'promo': 'clean commercial product shot, studio light', 'trailer': 'dramatic cinematic trailer shot',
            'story': 'storybook illustration, warm colors', 'music': 'music video, neon, dynamic camera', 'realistic': 'photorealistic, cinematic'}.get(s['format'], 'cinematic, modern, smooth camera motion')
    return f"{s['topic']} — {base}. {look}. aspect {s['ratio']}. no text, no logos."
