"""Prompt agent v7: free text or speech (Hebrew/English) -> settings -> storyboard -> project JSON.

* Settings are read from the instruction (not from the script), with whole-word Hebrew matching.
* No length limit: long videos are split into chapters (≈5 min) rendered in parallel.
* Storyboard source, in order: the user's own script ("תסריט:") → the connected AI model (Claude, ChatGPT,
  Gemini, Grok, Ollama…) → a rule-based outline (headings only, clearly flagged — no invented facts).
* Sound is on by default: original procedural music (mood from the request) + transition SFX; narration
  with a free natural voice when asked (or automatically for narrated types when a script exists).
* Every decision is listed for the user ("זוהה: …").
"""
import re, math
from .formats import FORMATS, VIDEO_PROVIDERS, THEMES_HE
from .textmatch import has, find as tm_find, position
from .audio_engine import pick_mood, MOODS

MAX_SECONDS = None           # no limit (chapters keep every render job small)
CHAPTER_SECONDS = 300
SCENE_SECONDS = {'reel': 3.5, 'kinetic': 4, 'trailer': 3, 'listicle': 6, 'documentary': 8, 'course': 9, 'music': 5, 'lyric': 4, 'news': 6, 'quote': 6, 'event': 5,
                 'slideshow': 5, 'motivation': 3.5, 'meditation': 10, 'history': 8, 'science': 7, 'travel': 5, 'recipe': 5, 'illustrated': 6, 'photo': 6, 'kids': 6, 'business': 7}
NARRATED = {'explainer', 'documentary', 'course', 'tutorial', 'news', 'story', 'science', 'history', 'kids', 'meditation', 'business', 'review', 'travel', 'recipe', 'photo', 'illustrated'}
GEN_FRIENDLY = {'aurora', 'kenburns', 'cinema3d', 'painted', 'cardboard', 'title', 'quote', 'lyrics', 'news', 'kinetic', 'illustration'}
WIKI_FORMATS = {'explainer', 'documentary', 'history', 'science', 'photo', 'travel', 'course', 'illustrated', 'kids', 'news', 'business'}
NUM = r"(?<![\w.])(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?"
DATA_STYLES = {'infographic', 'listicle', 'compare', 'timeline', 'countdown', 'process'}

HEB_NUM = {'אחת': 1, 'אחד': 1, 'שתי': 2, 'שתיים': 2, 'שני': 2, 'שניים': 2, 'שלוש': 3, 'שלושה': 3, 'ארבע': 4, 'ארבעה': 4, 'חמש': 5, 'חמישה': 5,
           'שש': 6, 'שישה': 6, 'שבע': 7, 'שבעה': 7, 'שמונה': 8, 'תשע': 9, 'תשעה': 9, 'עשר': 10, 'עשרה': 10, 'עשרים': 20, 'שלושים': 30, 'ארבעים': 40, 'חמישים': 50, 'שישים': 60, 'תשעים': 90, 'מאה': 100}

def _num(tok):
    tok = tok.strip()
    if re.fullmatch(r'\d+(?:\.\d+)?', tok): return float(tok)
    return HEB_NUM.get(tok)

def parse_duration(text):
    """'דקה וחצי', 'שעה וחצי', '3 דקות', 'שלוש שעות', '2:30', '1:15:00', '90 seconds' -> seconds."""
    t = (text or '').lower().strip()
    m = re.search(r'(?<![\d:])(\d{1,3}):([0-5]\d)(?::([0-5]\d))?(?![\d:])', t)
    if m:
        a, b, c = int(m.group(1)), int(m.group(2)), m.group(3)
        return (a * 3600 + b * 60 + int(c) if c is not None else a * 60 + b), m.group(0)
    fixed = [(r'שעה\s*וחצי', 5400), (r'שעתיים\s*וחצי', 9000), (r'שעתיים', 7200), (r'חצי\s*שעה', 1800), (r'רבע\s*שעה', 900), (r'דקה\s*וחצי', 90), (r'חצי\s*דקה', 30), (r'דקותיים', 120)]
    for pat, sec in fixed:
        if re.search(pat, t): return sec, pat
    m = re.search(r'(\d+(?:\.\d+)?|[א-ת]+)\s*(?:-\s*)?(שעות|שעה|hours?|hrs?\b|h\b)', t)
    if m and _num(m.group(1)): return _num(m.group(1)) * 3600, m.group(0)
    m = re.search(r'(\d+(?:\.\d+)?|[א-ת]+)\s*(?:-\s*)?(דקות|דק\'|דק\b|minutes?|mins?\b)', t)
    if m and _num(m.group(1)): return _num(m.group(1)) * 60, m.group(0)
    m = re.search(r'(\d+(?:\.\d+)?|[א-ת]+)\s*(?:-\s*)?(שניות|שנ\'|seconds?|secs?\b|s\b)', t)
    if m and _num(m.group(1)): return _num(m.group(1)), m.group(0)
    if has(t, 'שעה'): return 3600, 'שעה'
    if has(t, 'דקה'): return 60, 'דקה'
    if re.fullmatch(r'\d+(?:\.\d+)?', t): return float(t), 'שניות'
    return None, None

def find(text, table):
    for value, words in table:
        w = tm_find(text, words)
        if w: return value, w
    return None, None

RATIOS = [('9:16', ['9:16', 'אנכי', 'לאורך', 'ריל', 'רילס', 'טיקטוק', 'tiktok', 'סטורי', 'story', 'shorts', 'שורט', 'vertical']),
          ('1:1', ['1:1', 'ריבועי', 'ריבוע', 'square']), ('4:5', ['4:5', 'פוסט', 'פיד']),
          ('16:9', ['16:9', 'אופקי', 'לרוחב', 'יוטיוב', 'youtube', 'רחב', 'horizontal', 'מסך מלא'])]
MODES = [('generative', ['גנרטיבי בלבד', 'רק גנרטיבי', 'רק ai', 'רק בינה', 'כולו גנרטיבי', 'הכל גנרטיבי', 'generative only', 'fully generative']),
         ('code', ['רק קוד', 'קוד בלבד', 'ללא ai', 'בלי ai', 'בלי בינה', 'ללא בינה', 'חינם', 'בחינם', 'code only', 'no ai']),
         ('hybrid', ['משולב', 'היברידי', 'שילוב', 'hybrid', 'גם קוד וגם', 'קוד ו-ai', 'קוד ובינה'])]
PROVIDERS = [('veo', ['veo', 'ויאו', 'flow']), ('kling', ['kling', 'קלינג']), ('runway', ['runway', 'ראנוויי', 'רנוויי']),
             ('meta', ['meta ai', 'meta', 'מטא', 'vibes']), ('sora', ['sora', 'סורה']), ('minimax', ['minimax', 'hailuo', 'מינימקס', 'הילואו']),
             ('luma', ['luma', 'לומה']), ('pika', ['pika', 'פיקה']), ('grok_imagine', ['grok imagine', 'grok', 'גרוק']), ('midjourney', ['midjourney', 'מידג׳רני', "מידג'רני"]),
             ('fal', ['fal.ai', 'fal ', 'פאל']), ('replicate', ['replicate', 'רפליקייט']), ('heygen', ['heygen', 'הייגן']), ('higgsfield', ['higgsfield', 'היגספילד'])]
ROUTES = [('mcp', ['mcp']), ('browser', ['דפדפן', 'browser', 'בדפדפן']), ('api', ['api'])]
QUALITY = [(2160, ['4k', '2160']), (1080, ['1080', 'full hd', 'fullhd', 'איכות גבוהה', 'hd מלא']), (480, ['480', 'חסכוני']), (360, ['360', 'טיוטה', 'draft'])]
THEMES = [(k, [v, k]) for k, v in THEMES_HE.items()] + [('candy', ['ורוד', 'צבעוני']), ('mono', ['שחור לבן', 'שחור-לבן']), ('ocean', ['כחול']), ('mint', ['ירוק']), ('sunset', ['כתום', 'חם']), ('gold', ['יוקרתי', 'זהוב'])]
VOICES = [('none', ['בלי קריינות', 'ללא קריינות', 'בלי קול', 'ללא קול', 'בלי דיבור', 'no voice', 'no narration']),
          ('elevenlabs', ['elevenlabs', 'אלבן לאבס', 'אילבן']), ('cartesia', ['cartesia', 'קרטזיה']),
          ('local', ['קול רובוטי', 'espeak']), ('chatterbox', ['chatterbox', "צ'אטרבוקס", 'צאטרבוקס', 'קול מובנה', 'קול מקומי ריאליסטי', 'בקול שלי']),
          ('edge', ['קריינות', 'קריין', 'קריינית', 'מדובב', 'עם קול', 'דיבור', 'narration', 'voiceover', 'voice over', 'narrator'])]
MOOD_TABLE = [(m, [MOODS[m]['name']]) for m in MOODS]
FORMAT_MOOD_HINT = {}

def detect_format(text):
    """Earliest whole-word keyword in the instruction wins (ties -> longer keyword)."""
    best, key, hit = 'explainer', None, None
    for fid, f in FORMATS.items():
        for kw in f['keywords']:
            pos = position(text, kw)
            if pos >= 0 and (key is None or (pos, -len(kw)) < key): best, key, hit = fid, (pos, -len(kw)), kw
    if best == 'realistic':  # "ריאליסטי מתמונות אמיתיות" = real photos in code, not generative video
        w = tm_find(text, FORMATS['photo']['keywords'] + ['תמונות', 'צילומים', 'photos'])
        if w: best, hit = 'photo', w
    return best, hit

def extract_topic(text):
    first = re.split(r'[\n:]', text, maxsplit=1)[0]
    m = re.search(r'(?:^|\s)(?:על|בנושא|about|on)\s+(.+)', first)
    topic = m.group(1) if m else first
    topic = re.split(r'[,.;!?]|\s(?:באורך|של\s+\d|ב-?\d|עם\s|אנכי|אופקי|ריבועי|בסגנון|במצב|בלי\s)', topic)[0].strip(' "\'״׳-')
    return topic[:140] or 'Majestic View'

def extract_script(text):
    """Script = text after 'תסריט:'/'script:' or lines after the first one, or long quoted text."""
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
    return lines

OUTLINES = {
    'default': ['{t}', 'מה זה {t}?', 'איך זה עובד', 'הרעיון המרכזי', 'דוגמה מהחיים', 'מה חשוב לזכור', 'טעויות נפוצות', 'הצעד הבא', 'סיכום: {t}'],
    'promo': ['{t}', 'הבעיה שכולם מכירים', 'הפתרון: {t}', 'יתרון ראשון', 'יתרון שני', 'יתרון שלישי', 'נסו עכשיו'],
    'listicle': ['{t}', 'פריט ראשון', 'פריט שני', 'פריט שלישי', 'פריט רביעי', 'פריט חמישי', 'סיכום'],
    'tutorial': ['{t}', 'מה צריך להכין', 'שלב ראשון', 'שלב שני', 'שלב שלישי', 'בדיקה', 'סיום'],
    'recipe': ['{t}', 'המצרכים', 'הכנה: שלב ראשון', 'שלב שני', 'שלב שלישי', 'הגשה', 'בתיאבון!'],
    'news': ['{t}', 'מה קרה', 'מי מעורב', 'מה המשמעות', 'מה הלאה'],
    'story': ['{t}', 'היה היה פעם…', 'יום אחד קרה משהו מפתיע', 'הגיבור יצא לדרך', 'האתגר הגדול', 'והסוף הטוב'],
    'documentary': ['{t}', 'ההתחלה', 'הרקע', 'נקודת המפנה', 'האנשים', 'ההשפעה', 'היום', 'מבט קדימה'],
    'history': ['{t}', 'הרקע', 'ההתחלה', 'נקודת המפנה', 'הדמויות', 'מה השתנה', 'המורשת'],
    'travel': ['{t}', 'למה לנסוע לשם', 'המקומות היפים', 'מה לאכול', 'טיפים לדרך', 'נתראה שם'],
    'event': ['{t}', 'אתם מוזמנים!', 'התאריך והמקום', 'נתראה שם'],
    'trailer': ['{t}', 'בקרוב', 'הכל עומד להשתנות', '{t}'],
    'meditation': ['{t}', 'נושמים עמוק', 'משחררים את הכתפיים', 'מקשיבים לשקט', 'נשארים כאן ועכשיו', 'חוזרים לאט'],
    'motivation': ['{t}', 'זה מתחיל בצעד אחד', 'כל יום קצת יותר', 'אל תעצור עכשיו', 'אתה יכול'],
    'quote': ['{t}'],
}

def outline(fmt, topic, n):
    base = OUTLINES.get(fmt, OUTLINES['default']); lines = [x.format(t=topic) for x in base]
    if n <= len(lines): return lines[:max(1, n)]
    out = [lines[0]]; body = lines[1:-1] or lines; k = 0
    while len(out) < n - 1:
        out.append(body[k % len(body)] + ('' if k < len(body) else f' ({k // len(body) + 1})')); k += 1
    return out + [lines[-1]]

def fmt_time(sec):
    sec = int(round(sec))
    if sec < 60: return f'{sec} שניות'
    if sec < 3600: return f'{sec // 60}:{sec % 60:02d} דקות'
    return f'{sec // 3600}:{sec % 3600 // 60:02d}:{sec % 60:02d} שעות'


def parse(text, overrides=None):
    """Free prompt -> settings + human-readable list of what was detected."""
    if not isinstance(text, str) or not text.strip(): raise ValueError('כתבו או הקליטו מה תרצו ליצור')
    if len(text) > 200000: raise ValueError('הפרומפט ארוך מדי')
    o = overrides or {}; notes = []; full = text
    m = re.search(r'(?:תסריט|טקסט|script|מילים)\s*[:：]', text, re.I)
    text = text[:m.start()] if m else text.split('\n', 1)[0]   # settings come from the instruction only
    fmt, hit = detect_format(text)
    if o.get('format') in FORMATS: fmt, hit = o['format'], 'בחירה ידנית'
    F = FORMATS[fmt]; notes.append(f"סוג: {F['name']}" + (f" (זוהה: «{hit}»)" if hit else ' (ברירת מחדל)'))
    script = o.get('script_lines') or extract_script(full)
    sec, why = parse_duration(text)
    if o.get('seconds'):
        sec, why = (parse_duration(str(o['seconds']))[0] or float(o['seconds'])), 'בחירה ידנית'
    if not sec and script:
        words = sum(len(x.split()) for x in script); sec = max(len(script) * SCENE_SECONDS.get(fmt, 6) * .8, words / 2.3); why = 'לפי אורך התסריט'
    seconds = float(max(3, sec or F['seconds']))
    notes.append(f"אורך: {fmt_time(seconds)}" + (f" (זוהה: «{why}»)" if why else ' (ברירת מחדל לסוג)'))
    ratio, why = find(text, RATIOS); ratio = o.get('ratio') or ratio or F['ratio']; notes.append(f'יחס: {ratio}' + (f' (זוהה: «{why}»)' if why else ''))
    mode, why = find(text, MODES); mode = o.get('mode') or mode or F.get('default_mode', 'code')
    provider, pwhy = find(text, PROVIDERS)
    from .orchestra import providers_in
    named = providers_in(text, PROVIDERS)
    if named: provider = named[0]
    provider = o.get('video_provider') or provider
    providers = list(dict.fromkeys(([o['video_provider']] if o.get('video_provider') else []) + named + list(o.get('video_providers') or [])))
    if provider and mode == 'code' and not why and not o.get('mode'): mode = 'hybrid'; why = f'אוזכר {VIDEO_PROVIDERS.get(provider, provider)}'
    agent_mode = o.get('agent_mode') if o.get('agent_mode') in ('auto', 'custom') else 'custom'
    mode_auto = agent_mode == 'auto' and not why and not o.get('mode')
    if mode_auto: mode = 'hybrid'; why = 'הסוכן האוטונומי יחליט לפי השירותים והקרדיטים'
    notes.append({'code': 'מצב: קוד בלבד (חינם)', 'hybrid': 'מצב: משולב קוד + גנרטיבי', 'generative': 'מצב: גנרטיבי בלבד'}[mode] + (f' (זוהה: «{why}»)' if why else ''))
    route, _ = find(text, ROUTES); route = o.get('route') or route or 'auto'
    voice, vwhy = find(text, VOICES); voice = o.get('voice') or voice or 'auto'
    gender = 'male' if tm_find(text, ['קול גברי', 'קריין גבר', 'גבר', 'male voice']) else o.get('voice_gender', 'female')
    language = o.get('language') or ('en' if re.search(r'באנגלית|in english', text, re.I) else ('he' if re.search(r'[א-ת]', full) else 'en'))
    music = o.get('music', not tm_find(text, ['בלי מוזיקה', 'ללא מוזיקה', 'no music']))
    sfx = o.get('sfx', not tm_find(text, ['בלי אפקטים', 'ללא אפקטים', 'בלי סאונד', 'no sfx', 'no sound effects']))
    mood, mwhy = find(text, MOOD_TABLE)
    if not mood:
        from .audio_engine import MOOD_WORDS
        mood = next((m for m, ws in MOOD_WORDS.items() if tm_find(text, ws) and m != FORMAT_MOOD_HINT.get(fmt)), None) if tm_find(text, ['מוזיקה', 'מוזיקת', 'אווירה', 'music', 'mood']) else None
    mood = o.get('mood') or mood   # None -> the AI model's choice, else a default for the video type (resolved in build)
    music_src = 'suno' if re.search(r'suno|סונו', text, re.I) else None
    quality, _ = find(text, QUALITY); quality = int(o.get('resolution') or quality or (480 if seconds > 1800 else 720))
    theme, _ = find(text, THEMES); theme = o.get('theme') or theme or F['theme']
    topic = (o.get('topic') or extract_topic(text)).strip()
    s = {'format': fmt, 'topic': topic, 'request': full, 'seconds': seconds, 'ratio': ratio, 'mode': mode, 'video_provider': provider or o.get('default_provider') or 'veo', 'video_providers': providers, 'route': route,
         'voice': voice, 'voice_gender': gender, 'language': language, 'music': bool(music), 'sfx': bool(sfx), 'mood': mood, 'music_source': music_src,
         'music_file': o.get('music_file'), 'resolution': quality, 'theme': theme,
         'generated_percent': int(o.get('generated_percent', 40 if mode == 'hybrid' else 100 if mode == 'generative' else 0)),
         'max_generations': int(o.get('max_generations', 12 if mode == 'hybrid' else 60)), 'script': script, 'images': o.get('images', []),
         'fps': int(o.get('fps', 30 if quality <= 1080 else 24)),
         'watermark': o.get('watermark') is True or bool(tm_find(text, ['סימן מים', 'וואטרמרק', 'watermark'])) and not re.search(r'(בלי|ללא|without|no)\s+(סימן מים|וואטרמרק|watermark)', text, re.I), 'authorized': o.get('authorized') is True, 'use_llm': o.get('use_llm', True),
         'agent_mode': agent_mode, 'mode_auto': mode_auto, 'budget': (float(o['budget']) if isinstance(o.get('budget'), (int, float)) and o['budget'] > 0 else None), 'platform': str(o.get('platform') or '')[:30],
         'research': bool(o.get('research')) or bool(re.search(r'(חפש|תחפש|מהאינטרנט|באינטרנט|מידע עדכני|ברשת|research|search the web)', full, re.I)),
         'caption_position': (o.get('caption_position') if o.get('caption_position') in ('top', 'middle', 'bottom', 'off') else ('top' if re.search(r'כתוביות\s*למעלה|captions?\s*(at\s*)?top', full, re.I) else 'middle' if re.search(r'כתוביות\s*באמצע', full) else 'off' if re.search(r'בלי\s*כתוביות|no\s*captions', full, re.I) else 'bottom'))}
    notes.append('קריינות: ' + {'none': 'ללא', 'auto': 'אוטומטי לפי סוג הסרטון', 'local': 'קול מקומי (eSpeak)', 'edge': 'קול טבעי חינמי' + (' (גבר)' if gender == 'male' else ''),
                                'elevenlabs': 'ElevenLabs', 'cartesia': 'Cartesia', 'chatterbox': 'קול מובנה ריאליסטי (Chatterbox, בלי אינטרנט)'}[voice])
    shown = mood or pick_mood(text, fmt)
    notes.append('סאונד: ' + (f"מוזיקה {MOODS.get(shown, {}).get('name', shown)}" if music else 'בלי מוזיקה') + (' + אפקטים' if sfx else ''))
    notes.append(f"איכות: {quality}p, ערכת צבע: {THEMES_HE.get(theme, theme)}")
    if agent_mode == 'auto': notes.append('🤖 מצב אוטונומי: הסוכן בוחר בעצמו כלים לפי התאמה, קרדיטים ותקציב' + (f" (עד {s['budget']:g} קרדיטים)" if s['budget'] else ''))
    if mode != 'code' and len(providers) > 1: notes.append('🎼 אורקסטרה: ' + ' + '.join(VIDEO_PROVIDERS.get(p, p) for p in providers) + ' — כל שירות עם סוכן משלו, הסצנות מתחלקות ביניהם')
    if mode != 'code': notes.append(f"ספק וידאו: {VIDEO_PROVIDERS.get(s['video_provider'], s['video_provider'])}, ערוץ: " + {'auto': 'אוטומטי (MCP ← דפדפן ← API)', 'mcp': 'MCP', 'browser': 'דפדפן אוטונומי', 'api': 'API'}[route])
    return s, notes


def _norm(t): return re.sub(r'[^\w\u0590-\u05FF]+', ' ', t or '').strip()

def content_style(line):
    """Pick a style from what the line contains (data beats the recipe)."""
    years = re.findall(r'\b(1[5-9]\d\d|20\d\d)\b', line)
    nums = [x for x in re.findall(NUM + r'%?', line) if not re.fullmatch(r'(1[5-9]\d\d|20\d\d)', x)]
    if len(years) >= 2: return 'timeline'
    if len(nums) >= 3: return 'infographic'
    if any(x.endswith('%') or float(x.rstrip('%').replace(',', '')) >= 100 for x in nums): return 'infographic'
    if re.search(r'\s(?:מול|לעומת|vs\.?|versus)\s', line): return 'compare'
    if re.search(r'\s[—–]\s*[^—–]{2,40}$', line) or re.match(r'^\s*[״"“]', line): return 'quote'
    if re.search(r'(→|->|ואז|אחר כך|לאחר מכן)', line) and len(re.split(r'→|->|,', line)) >= 3: return 'process'
    return None

def _is_video(path):
    try:
        from .core import probe
        info = probe(path); fmt = info.get('format', {}).get('format_name', '')
        return float(info['format'].get('duration') or 0) > 0.5 and not re.search(r'image2|_pipe|gif', fmt)
    except Exception:
        return False


def _scene_from_line(style, line, i, s, img):
    sc = {'style': style, 'narration': line, 'theme': s['theme']}
    short = line if len(line) <= 90 else re.split(r'[,:;—–-]\s', line, 1)[0][:90]
    rest = line[len(short):].strip(' ,:;—–-') if short != line else ''
    nums = [float(x.replace(',', '')) for x in re.findall(NUM, line) if not re.fullmatch(r'(1[5-9]\d\d|20\d\d)', x.replace(',', ''))]
    if style == 'infographic':
        if len(nums) >= 2: sc.update(title=re.sub(r'[\d,.%]+', '', short).strip(' :') or s['topic'], values=nums[:8], labels=[str(int(v)) if v.is_integer() else str(v) for v in nums[:8]], unit='%' if '%' in line else '')
        elif len(nums) == 1: sc.update(chart='counter', title=s['topic'], values=nums, labels=[line[:110]], unit='%' if '%' in line else '')
        else: sc['style'] = 'aurora'
    elif style == 'timeline':
        items = [x.strip() for x in re.split(r'[,;]', line) if re.search(r'\b(1[5-9]\d\d|20\d\d)\b', x)]
        if len(items) >= 2: sc.update(title=s['topic'], items=items)
        else: sc['style'] = 'aurora'
    elif style == 'compare':
        parts = re.split(r'\s(?:מול|לעומת|vs\.?|versus)\s', line)
        if len(parts) == 2: sc.update(title=line, left_title=parts[0][-40:], right_title=parts[1][:40], left=[], right=[])
        else: sc['style'] = 'listicle'
    elif style == 'process':
        steps = [x.strip() for x in re.split(r'→|->|,|ואז|אחר כך|לאחר מכן', line) if x.strip()]
        if len(steps) >= 2: sc.update(title=s['topic'], items=steps[:6])
        else: sc['style'] = 'aurora'
    elif style == 'kenburns':
        if img: sc['image'] = img
        else: sc['photo_query'] = f"{s['topic']} {short}" if i else s['topic']
    elif style == 'illustration': sc['scene_hint'] = s['topic']
    elif style == 'countdown': sc.update(number=3, title=short)
    if sc['style'] in ('aurora', 'kenburns', 'news', 'title', 'cardboard', 'painted', 'cinema3d', '3d', 'illustration'):
        sc.update(title=short, subtitle=rest or ('' if i else (s['topic'] if short != s['topic'] else '')))
    if sc['style'] == 'listicle': sc.update(title=short, subtitle=rest, number=sc.get('number', str(i)))
    if sc['style'] == 'quote':
        m = re.search(r'\s[—–-]\s*([^—–-]{2,40})$', line); sc.update(narration=line[:m.start()] if m else line, author=m.group(1) if m else '')
    if img and sc['style'] in ('aurora', 'title', 'illustration'): sc['image'] = img
    return sc

def _scene_from_llm(b, i, s):
    st = b.get('style', 'aurora'); sc = {'style': st, 'title': b.get('title', ''), 'subtitle': b.get('subtitle', ''), 'narration': b.get('narration', ''), 'theme': s['theme']}
    if st == 'infographic':
        vals = [float(v) for v in b.get('values', []) if isinstance(v, (int, float))][:8]
        if vals: sc.update(values=vals, labels=[str(x) for x in b.get('labels', [])][:8], unit=b.get('unit', ''), chart='counter' if len(vals) == 1 else 'bar')
        else: sc['style'] = 'aurora'
    elif st in ('timeline', 'process', 'listicle'):
        sc['items'] = [str(x) for x in b.get('items', [])][:8]
        if st == 'listicle': sc['number'] = str(i)
    elif st == 'compare':
        pairs = [str(x).split('|', 1) for x in b.get('items', [])]
        sc.update(left_title=b.get('labels', ['A', 'B'])[0] if b.get('labels') else 'A', right_title=b.get('labels', ['A', 'B'])[1] if len(b.get('labels', [])) > 1 else 'B',
                  left=[p[0].strip() for p in pairs if p], right=[p[1].strip() for p in pairs if len(p) > 1])
    elif st == 'kenburns': sc['photo_query'] = b.get('image_query') or s['topic']
    elif st == 'illustration': sc.update(scene_kind=b.get('scene_kind') or None, scene_hint=s['topic'])
    elif st == 'countdown': sc['number'] = 3
    elif st == 'quote': sc['author'] = b.get('subtitle', '')
    if b.get('generate_prompt'): sc['generate_prompt'] = b['generate_prompt']
    return sc


def build(s, config=None, use_llm=False, log=None, board_override=None):
    """Settings -> (project dict, plan dict). use_llm=True lets the connected model write the storyboard."""
    F = FORMATS[s['format']]; topic = s['topic']; seconds = s['seconds']; warnings = []; log = log or (lambda *a: None)
    per = SCENE_SECONDS.get(s['format'], 6.0); n_wanted = max(2, round(seconds / per))
    long_form = seconds > 480 or n_wanted > 60
    chapters = max(1, math.ceil(seconds / CHAPTER_SECONDS)) if long_form else 1
    board, source, title, mood_llm = None, 'outline', topic, None
    from . import llm
    if board_override:
        board = board_override['scenes']; title = board_override.get('title') or topic; mood_llm = board_override.get('mood'); source = 'manual'
    elif s['script']:
        source = 'script'
    elif use_llm and s.get('use_llm', True) and llm.available():
        if s.get('research'):   # the agent looks things up first and gives the brain real facts with their sources
            try:
                from . import research
                found = research.search(topic, 6, s['language'])['results']
                if found:
                    s = {**s, 'request': s['request'] + '\n\nFacts found on the web (use only what is relevant; never invent beyond them):\n' + '\n'.join(f"- {x['title']}: {x['snippet'][:300]} ({x['url']})" for x in found)}
                    log('🔎 חיפוש ברשת: ' + ', '.join(x['title'] for x in found[:3]))
            except Exception as e: warnings.append(f'החיפוש ברשת לא הצליח ({str(e)[:80]})')
        try:
            if chapters > 1:
                title, heads = llm.chapter_outline(s['request'], s, chapters); board = []
                for c, head in enumerate(heads or [f'פרק {k + 1}' for k in range(chapters)], 1):
                    log(f'AI כותב פרק {c}/{chapters}')
                    part = llm.storyboard(s['request'], s, max(2, round(n_wanted / chapters)), chapter={'number': c, 'of': chapters, 'title': head})
                    for b in part['scenes']: b['_chapter'] = c; b['_chapter_title'] = head
                    board += part['scenes']; mood_llm = mood_llm or part['mood']
            else:
                part = llm.storyboard(s['request'], s, n_wanted); board = part['scenes']; title = part['title'] or topic; mood_llm = part['mood']
            source = 'ai'
        except Exception as e:
            warnings.append(f'המודל לא הצליח לכתוב תסריט ({str(e)[:120]}); נבנה שלד כותרות.'); board = None
    wiki_src = None
    if not board and not s['script'] and use_llm and s.get('use_wiki', True) and s['format'] in WIKI_FORMATS:
        try:
            from . import wiki
            lines_w, wiki_src = wiki.script(topic, max(3, min(n_wanted - 2, 400)), s['language'])
            if lines_w: s = {**s, 'script': lines_w}; source = 'wikipedia'; log('תוכן מוויקיפדיה: ' + wiki_src['title'])
        except Exception as e: warnings.append(f'ויקיפדיה לא זמינה ({str(e)[:80]})')
    scenes = []; imgs = s.get('images') or []; numbered = F.get('numbered')
    if board:
        for i, b in enumerate(board):
            sc = _scene_from_llm(b, i, s); sc['_chapter'] = b.get('_chapter'); sc['_chapter_title'] = b.get('_chapter_title'); scenes.append(sc)
        n = len(scenes); dur = max(1.5, seconds / n)
    else:
        if s['script']:
            lines = list(s['script'])
            if source != 'wikipedia': source = 'script'
            if lines[0] != topic and F['intro'] in ('title', 'countdown', 'kenburns', 'illustration'): lines = [topic] + lines
        else:
            lines = outline(s['format'], topic, min(n_wanted, 4000))
            warnings.append('אין תסריט ואין מודל AI מחובר — נבנה שלד כותרות מהנושא (בלי עובדות מומצאות). בהפקה עצמה הסוכן ינסה להביא תוכן מוויקיפדיה; לתוכן מלא חברו מודל במרכז החיבורים או הדביקו תסריט אחרי "תסריט:".' if s['format'] in WIKI_FORMATS else 'אין תסריט ואין מודל AI מחובר — נבנה שלד כותרות מהנושא. חברו מודל במרכז החיבורים או הדביקו תסריט אחרי "תסריט:".')
        n = len(lines); dur = max(1.5, seconds / n); body = F['body']
        for i, line in enumerate(lines):
            style = F['intro'] if i == 0 else (F['outro'] if i == n - 1 and n > 2 else body[(i - 1) % len(body)])
            if 0 < i < n - 1 and s['format'] not in ('music', 'lyric', 'podcast', 'kinetic', 'meditation') and source in ('script', 'wikipedia'): style = content_style(line) or style
            img = imgs[(i - 1) % len(imgs)] if imgs and style in ('kenburns', 'aurora', 'title', 'illustration') else None
            sc = _scene_from_line(style, line, i, s, img)
            if numbered and sc['style'] == 'listicle': sc['number'] = str(i)
            scenes.append(sc)
    for sc in scenes:   # uploaded or imported video (e.g. web-video import) becomes a real clip, not a still
        if sc.get('image') and _is_video(sc['image']): sc['clip'] = sc.pop('image')
    for i, sc in enumerate(scenes):
        sc.update(id=f's{i + 1:04d}', duration_seconds=round(dur, 2), seed=42 + i)
        on_screen = (sc.get('title') or '') + ' ' + (sc.get('subtitle') or '')
        if sc['style'] in ('kinetic', 'lyrics', 'quote', 'infographic', 'process', 'timeline') or (sc.get('narration') and _norm(sc['narration']) in _norm(on_screen)): sc['captions'] = False
        if long_form: sc['chapter'] = sc.pop('_chapter', None) or min(chapters, int(i * chapters / n) + 1)
        else: sc.pop('_chapter', None)
    if long_form and chapters > 1:
        seen, out = set(), []
        for sc in scenes:
            c = sc['chapter']; head = sc.pop('_chapter_title', None)
            if c not in seen and c > 1:
                out.append({'id': f'c{c:04d}', 'style': 'title', 'title': f'פרק {c}', 'subtitle': head or sc.get('title') or sc.get('narration', '')[:60], 'duration_seconds': 3, 'chapter': c, 'theme': s['theme'], 'captions': False, 'seed': 900 + c})
            seen.add(c); out.append(sc)
        scenes = out
    else:
        for sc in scenes: sc.pop('_chapter_title', None)
    # Generative selection
    gen = []
    if s['mode'] in ('hybrid', 'generative'):
        cand = [i for i, sc in enumerate(scenes) if s['mode'] == 'generative' or (sc['style'] in GEN_FRIENDLY and sc['style'] not in DATA_STYLES and i not in (0, len(scenes) - 1))]
        k = len(cand) if s['mode'] == 'generative' else min(len(cand), max(1, round(len(cand) * s['generated_percent'] / 100)))
        k = min(k, s['max_generations'])
        if k < len(cand) and s['mode'] == 'generative': warnings.append(f"מגבלת תקציב: {k} מתוך {len(cand)} סצנות יופקו גנרטיבית; השאר בקוד. אפשר להגדיל את 'מקסימום בקשות'.")
        pick = sorted({cand[min(len(cand) - 1, int((j + .5) * len(cand) / k))] for j in range(k)}) if k else []
        for i in pick:
            sc = scenes[i]; sc['generate'] = {'provider': s['video_provider'], 'prompt': sc.get('generate_prompt') or gen_prompt(s, sc)}; gen.append(sc['id'])
            if sc.get('title') or sc.get('narration'): sc['overlay_title'] = (sc.get('title') or sc.get('narration'))[:110]
    voice = s['voice']
    if voice == 'auto': voice = 'edge' if (s['format'] in NARRATED and source in ('script', 'ai', 'wikipedia', 'manual')) else 'none'
    if voice != 'none' and source == 'outline' and use_llm:
        voice = 'none'; warnings.append('הקריינות כובתה: אין תוכן לקריינות (רק שלד כותרות). הדביקו תסריט או חברו מודל AI, ואז "תוסיף קריינות".')
    mood = s['mood'] if s.get('mood') else (mood_llm if mood_llm in MOODS else pick_mood(s['request'], s['format']))
    project = {'title': title, 'brand': 'MAJESTIC VIEW', 'language': s['language'], 'ratio': s['ratio'], 'resolution': s['resolution'], 'fps': s['fps'], 'theme': s['theme'],
               'voice': {'provider': voice, 'language': s['language'], 'route': 'api', 'gender': s.get('voice_gender', 'female')}, 'captions': voice != 'none' and s.get('caption_position') != 'off', 'caption_position': s.get('caption_position', 'bottom'), 'procedural_music': False, 'watermark': bool(s.get('watermark')),
               'audio': {'music': s['music'], 'sfx': s['sfx'], 'mood': mood, 'music_file': s.get('music_file')}, 'scenes': scenes,
               'meta': {'format': s['format'], 'mode': s['mode'], 'agent': 'prompt_agent_v7', 'script_source': source, 'request': s['request'][:4000], 'text_source': wiki_src}}
    routes_info = None
    if gen:
        from . import agent, orchestra
        wanted = s.get('video_providers') or [s['video_provider']]
        if s.get('agent_mode') == 'auto':
            from . import autopilot, connections, credits
            cands = [k for k, v in connections.SERVICES.items() if v['kind'] == 'video']
            shots = [{'id': sc['id'], 'prompt': sc['generate']['prompt'], 'seconds': sc['duration_seconds']} for sc in scenes if sc.get('generate')]
            mapping, routes_ok, warn = autopilot.pick(shots, cands, config, s['route'], agent.choose, credits.Budget(s.get('budget')), named=s.get('video_providers') or [])
            warnings.extend(w for w in warn if not w.startswith('🤖')); auto_note = next((w for w in warn if w.startswith('🤖')), None)
            for sc in scenes:
                if sc.get('generate') and sc['id'] not in mapping: sc.pop('generate'); sc.pop('overlay_title', None)
            gen = [g for g in gen if g in mapping]
            if not mapping and s.get('mode_auto'): s['mode'] = 'code'; warnings[:] = [w for w in warnings if 'אין עדיין שירות' not in w]; warnings.append('🤖 אין שירות גנרטיבי מחובר עם קרדיטים — הסוכן בחר הפקה בקוד (חינם).')
        else:
            mapping, routes_ok, warn = orchestra.assign(gen, wanted, config, s['route'], agent.choose); auto_note = None
        if mapping:
            for sc in scenes:
                if sc.get('generate'): p = mapping[sc['id']]; sc['generate'].update(provider=p, route=routes_ok[p])
            if len(wanted) > 1: warnings.extend(warn)
            used = list(dict.fromkeys(mapping.values()))
            routes_info = {'provider': used[0], 'route': routes_ok[used[0]], 'ready': True, 'providers': [{'id': p, 'route': routes_ok[p], 'scenes': sum(1 for v in mapping.values() if v == p)} for p in used]}
            if auto_note: routes_info['auto'] = auto_note
        elif s.get('agent_mode') == 'auto':
            routes_info = None
        else:
            routes_info = {'provider': s['video_provider'], 'route': s['route'], 'ready': False, 'error': '; '.join(warn)[:300]}
            names = ', '.join(VIDEO_PROVIDERS.get(p, p) for p in wanted)
            warnings.append(f"הספק {names} עדיין לא מחובר ({s['route']}). לחצו 'חיבורים' וחברו אותו בדפדפן, ב-MCP או במפתח API — או עברו ל'קוד'.")
        if gen and not s.get('authorized'): warnings.append('הפקה גנרטיבית צורכת קרדיטים אצל הספק — סמנו "אישור הוצאה" לפני ההפקה.')
    if voice in ('elevenlabs', 'cartesia') and not s.get('authorized'): warnings.append('קריינות בספק חיצוני דורשת אישור הוצאה.')
    if s['format'] == 'music': warnings.append('קליפ מוזיקלי משתמש במסלול המאסטרקליפ: שיר מקומי, קובץ שהועלה או Suno.')
    photos = sum(1 for sc in scenes if sc.get('photo_query'))
    plan = {'format': s['format'], 'format_name': F['name'], 'mode': s['mode'], 'seconds': seconds, 'duration_text': fmt_time(seconds), 'scenes': len(scenes),
            'chapters': chapters, 'long_form': long_form, 'generative_scenes': len(gen), 'code_scenes': len(scenes) - len(gen), 'photo_scenes': photos,
            'script_source': source, 'voice': voice, 'mood': mood, 'routes': routes_info, 'warnings': warnings, 'title': title,
            'storyboard': [{'id': sc['id'], 'style': sc['style'], 'text': (sc.get('title') or sc.get('narration') or '')[:120], 'seconds': sc['duration_seconds'],
                            'generative': bool(sc.get('generate')), 'photo': bool(sc.get('photo_query') or sc.get('image')), 'chapter': sc.get('chapter', 1)} for sc in scenes[:400]]}
    plan['can_render'] = not [w for w in warnings if 'לא מחובר' in w or 'אישור הוצאה' in w]
    return project, plan

def gen_prompt(s, sc):
    base = sc.get('title') or sc.get('narration') or s['topic']
    look = {'documentary': 'documentary, natural light, 35mm', 'promo': 'clean commercial product shot, studio light', 'trailer': 'dramatic cinematic trailer shot',
            'story': 'storybook illustration, warm colors', 'music': 'music video, neon, dynamic camera', 'realistic': 'photorealistic, cinematic', 'travel': 'aerial travel footage, golden hour',
            'kids': 'colorful friendly 3D animation', 'illustrated': 'hand-painted illustration, gentle camera move'}.get(s['format'], 'cinematic, modern, smooth camera motion')
    return f"{s['topic']} — {base}. {look}. aspect {s['ratio']}. no text, no logos."


def manual_prompt(s):
    """Text to paste into any chat app (ChatGPT, Claude, Gemini, Grok, Meta AI, Perplexity…) on the user's own plan."""
    from .llm import BOARD_SYSTEM, BOARD_SCHEMA
    import json as _j
    per = SCENE_SECONDS.get(s['format'], 6.0); n = max(2, round(s['seconds'] / per))
    return (BOARD_SYSTEM + "\n\nReturn ONLY one JSON object matching this JSON Schema (no markdown, no comments):\n" + _j.dumps(BOARD_SCHEMA, ensure_ascii=False) +
            "\n\nRequest:\n" + _j.dumps({'request': s['request'], 'video_type': s['format'], 'language': s['language'], 'total_seconds': s['seconds'], 'scene_count': n}, ensure_ascii=False))

def parse_manual_board(text):
    """Accept the JSON the user pasted back (tolerates ```json fences and surrounding text); validate shape."""
    import json as _j
    from .llm import _extract_json, STYLES_FOR_LLM
    data = _extract_json(text) if isinstance(text, str) else text
    if isinstance(data, list): data = {'scenes': data}
    scenes = [x for x in (data.get('scenes') or []) if isinstance(x, dict)][:4000]
    if not scenes: raise ValueError('לא נמצאו סצנות ב-JSON')
    for x in scenes:
        if x.get('style') not in STYLES_FOR_LLM: x['style'] = 'aurora'
        for k in ('title', 'subtitle', 'narration', 'unit', 'image_query', 'scene_kind', 'generate_prompt'): x[k] = str(x.get(k) or '')[:2000]
        for k in ('values', 'labels', 'items'): x[k] = x.get(k) if isinstance(x.get(k), list) else []
    return {'title': str(data.get('title') or '')[:200], 'mood': str(data.get('mood') or ''), 'scenes': scenes}
