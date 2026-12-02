"""Edit a finished video from the chat line: "תקצר את הסצנה השלישית", "מוזיקה אפית", "בלי קריינות",
"תעשה את זה 2 דקות", "תשנה את הכותרת של סצנה 1 ל: …", "תעשה הכל ציורי", "תוסיף סצנה בסוף: …".

With a connected AI model the instruction is turned into operations by the model (any phrasing);
otherwise a Hebrew/English rule parser handles the common commands. Operations are applied to the saved
project; only changed scenes re-render (scene cache).
"""
import re
from .textmatch import find as tm_find, has
from .audio_engine import MOODS, MOOD_WORDS
from .prompt_agent import parse_duration, RATIOS, THEMES, find as table_find

ORD = {'ראשונה': 1, 'הראשונה': 1, 'ראשון': 1, 'שנייה': 2, 'שניה': 2, 'שני': 2, 'שלישית': 3, 'שלישי': 3, 'רביעית': 4, 'רביעי': 4, 'חמישית': 5, 'חמישי': 5,
       'שישית': 6, 'שביעית': 7, 'שמינית': 8, 'תשיעית': 9, 'עשירית': 10, 'first': 1, 'second': 2, 'third': 3, 'fourth': 4, 'fifth': 5}
STYLE_WORDS = [('illustration', ['ציורי', 'מאויר', 'מצויר', 'איור']), ('kenburns', ['ריאליסטי', 'תמונות אמיתיות', 'צילומים']), ('kinetic', ['קינטי', 'טיפוגרפיה']),
               ('aurora', ['מודרני', 'נקי']), ('cardboard', ['קרטון', 'בובות']), ('cinema3d', ['תלת', 'תלת-ממד', '3d'])]

def _scene_index(text, n):
    m = re.search(r'(?:סצנה|סצינה|scene)\s*(?:מספר\s*)?(\d+)', text, re.I)
    if m: return int(m.group(1))
    for w, k in ORD.items():
        if has(text, w): return k
    if tm_find(text, ['האחרונה', 'אחרונה', 'last']): return n
    return None

def scale_to(project, target):
    total = sum(s.get('duration_seconds', 6) for s in project['scenes']) or 1; k = target / total
    for s in project['scenes']: s['duration_seconds'] = round(max(1.0, min(300, s.get('duration_seconds', 6) * k)), 2)
    return k

def rule_edits(text, project):
    ops, n = [], len(project['scenes'])
    idx = _scene_index(text, n)
    if tm_find(text, ['מחק', 'תמחק', 'תוריד', 'הסר', 'תסיר', 'delete', 'remove']) and idx: ops.append({'op': 'delete_scene', 'scene': idx, 'field': '', 'value': ''})
    if tm_find(text, ['תקצר', 'קצר', 'קצרה יותר', 'shorter']) and idx: ops.append({'op': 'set_scene', 'scene': idx, 'field': 'duration_seconds', 'value': 'x0.65'})
    if tm_find(text, ['תאריך', 'הארך', 'ארוכה יותר', 'longer']) and idx: ops.append({'op': 'set_scene', 'scene': idx, 'field': 'duration_seconds', 'value': 'x1.5'})
    m = re.search(r'(כותרת|טקסט|קריינות|title|narration)[^:]*?(?:ל|to)\s*[:：]\s*(.+)$', text, re.S)
    if m:
        field = {'כותרת': 'title', 'title': 'title', 'טקסט': 'title', 'קריינות': 'narration', 'narration': 'narration'}[m.group(1)]
        ops.append({'op': 'set_scene', 'scene': idx or 1, 'field': field, 'value': m.group(2).strip()})
    m = re.search(r'(?:תוסיף|הוסף|add)\s+סצנה(?:\s+(?:אחרי|after)\s+(?:סצנה\s*)?(\d+))?(?:\s+בסוף)?\s*[:：]\s*(.+)$', text, re.S)
    if m: ops.append({'op': 'insert_scene', 'scene': (int(m.group(1)) + 1) if m.group(1) else n + 1, 'field': 'narration', 'value': m.group(2).strip()})
    if tm_find(text, ['בלי מוזיקה', 'ללא מוזיקה', 'תוריד מוזיקה', 'no music']): ops.append({'op': 'set_global', 'scene': 0, 'field': 'music', 'value': 'off'})
    elif tm_find(text, ['עם מוזיקה', 'תוסיף מוזיקה', 'add music']): ops.append({'op': 'set_global', 'scene': 0, 'field': 'music', 'value': 'on'})
    for mood, meta in MOODS.items():
        if tm_find(text, [meta['name'], mood] + MOOD_WORDS.get(mood, [])) and tm_find(text, ['מוזיקה', 'מוזיקת', 'שיר', 'music', 'סגנון', 'אווירה']):
            ops.append({'op': 'set_global', 'scene': 0, 'field': 'mood', 'value': mood}); break
    if tm_find(text, ['מוזיקה חזקה', 'תגביר מוזיקה', 'louder music']): ops.append({'op': 'set_global', 'scene': 0, 'field': 'music_volume', 'value': '+'})
    if tm_find(text, ['מוזיקה שקטה', 'תנמיך מוזיקה', 'quieter music']): ops.append({'op': 'set_global', 'scene': 0, 'field': 'music_volume', 'value': '-'})
    if tm_find(text, ['בלי אפקטים', 'ללא אפקטים']): ops.append({'op': 'set_global', 'scene': 0, 'field': 'sfx', 'value': 'off'})
    elif tm_find(text, ['עם אפקטים', 'תוסיף אפקטים']): ops.append({'op': 'set_global', 'scene': 0, 'field': 'sfx', 'value': 'on'})
    if tm_find(text, ['בלי קריינות', 'ללא קריינות', 'בלי קול']): ops.append({'op': 'set_global', 'scene': 0, 'field': 'voice', 'value': 'none'})
    elif tm_find(text, ['תוסיף קריינות', 'עם קריינות', 'הוסף קריינות', 'add narration']): ops.append({'op': 'set_global', 'scene': 0, 'field': 'voice', 'value': 'edge'})
    if tm_find(text, ['קול גברי', 'קריין גבר']): ops.append({'op': 'set_global', 'scene': 0, 'field': 'voice_gender', 'value': 'male'})
    if tm_find(text, ['קול נשי', 'קריינית']): ops.append({'op': 'set_global', 'scene': 0, 'field': 'voice_gender', 'value': 'female'})
    ratio, _ = table_find(text, RATIOS)
    if ratio and ratio != project.get('ratio'): ops.append({'op': 'set_global', 'scene': 0, 'field': 'ratio', 'value': ratio})
    theme, _ = table_find(text, THEMES)
    if theme: ops.append({'op': 'set_global', 'scene': 0, 'field': 'theme', 'value': theme})
    for style, words in STYLE_WORDS:
        if tm_find(text, words) and tm_find(text, ['הכל', 'כולו', 'את כל', 'כל הסרטון', 'תעשה', 'שנה', 'בסגנון']):
            if idx and not tm_find(text, ['הכל', 'כולו', 'כל הסרטון']): ops.append({'op': 'set_scene', 'scene': idx, 'field': 'style', 'value': style})
            else: ops.append({'op': 'restyle_all', 'scene': 0, 'field': 'style', 'value': style})
            break
    if not idx and tm_find(text, ['תעשה את זה', 'שיהיה', 'באורך', 'אורך', 'make it', 'length']):
        sec, _ = parse_duration(text)
        if sec: ops.append({'op': 'set_length', 'scene': 0, 'field': '', 'value': str(sec)})
    return ops

def apply(project, ops):
    done = []; scenes = project['scenes']
    for op in sorted(ops, key=lambda o: -o.get('scene', 0) if o['op'] == 'delete_scene' else 0):
        k = int(op.get('scene') or 0) - 1; f = op.get('field', ''); v = op.get('value', '')
        if op['op'] == 'delete_scene' and 0 <= k < len(scenes) and len(scenes) > 1:
            scenes.pop(k); done.append(f'נמחקה סצנה {k + 1}')
        elif op['op'] == 'set_scene' and 0 <= k < len(scenes):
            sc = scenes[k]
            if f == 'duration_seconds':
                cur = sc.get('duration_seconds', 6); sc[f] = round(max(1.0, min(300, cur * float(v[1:]) if str(v).startswith('x') else float(v))), 2); done.append(f'סצנה {k + 1}: {sc[f]} שניות')
            elif f == 'style':
                sc['style'] = v; sc.pop('generate', None)
                if v == 'kenburns' and not sc.get('image'): sc['photo_query'] = sc.get('title') or project.get('title')
                done.append(f'סצנה {k + 1}: סגנון {v}')
            elif f in ('title', 'subtitle', 'narration', 'image_query', 'scene_kind'):
                sc['photo_query' if f == 'image_query' else f] = v
                if f == 'narration' and sc.get('style') == 'kinetic': sc.pop('_words', None)
                done.append(f'סצנה {k + 1}: עודכן {f}')
        elif op['op'] == 'insert_scene':
            pos = max(0, min(len(scenes), k)); new = {'id': f'e{len(scenes) + 1:04d}{pos}', 'style': 'aurora', 'title': v[:90], 'narration': v, 'duration_seconds': 5, 'theme': project.get('theme', 'midnight'), 'seed': 500 + pos}
            if scenes and scenes[0].get('chapter'): new['chapter'] = scenes[min(pos, len(scenes) - 1)].get('chapter', 1)
            scenes.insert(pos, new); done.append(f'נוספה סצנה במקום {pos + 1}')
        elif op['op'] == 'restyle_all':
            for sc in scenes[1:-1] if len(scenes) > 2 else scenes:
                if sc.get('style') in ('infographic', 'timeline', 'compare', 'process', 'listicle', 'countdown'): continue
                sc['style'] = v
                if v == 'kenburns' and not sc.get('image'): sc['photo_query'] = f"{project.get('title', '')} {sc.get('title', '')}".strip()
            done.append(f'כל הסצנות בסגנון {v}')
        elif op['op'] == 'set_length':
            scale_to(project, float(v)); done.append(f'אורך כולל ≈ {int(float(v))} שניות')
        elif op['op'] == 'set_global':
            a = project.setdefault('audio', {}); vo = project.setdefault('voice', {'provider': 'none'})
            if f == 'music': a['music'] = v == 'on'; done.append('מוזיקה ' + ('פועלת' if a['music'] else 'כבויה'))
            elif f == 'sfx': a['sfx'] = v == 'on'; done.append('אפקטים ' + ('פועלים' if a['sfx'] else 'כבויים'))
            elif f == 'mood' and v in MOODS: a['mood'] = v; a['music'] = True; done.append(f"מוזיקה {MOODS[v]['name']}")
            elif f == 'music_volume': a['music_volume'] = round(min(1.0, max(.1, a.get('music_volume', .5) + (.15 if v == '+' else -.15))), 2); done.append(f"עוצמת מוזיקה {a['music_volume']}")
            elif f == 'voice': vo['provider'] = v; project['captions'] = v != 'none'; done.append('קריינות ' + ('כבויה' if v == 'none' else 'פועלת'))
            elif f == 'voice_gender': vo['gender'] = v; done.append('קול ' + ('גברי' if v == 'male' else 'נשי'))
            elif f in ('ratio', 'theme', 'resolution', 'language'):
                project[f] = int(v) if f == 'resolution' else v
                if f == 'theme':
                    for sc in scenes: sc['theme'] = v
                done.append(f'{f} = {v}')
    for i, sc in enumerate(scenes):
        if not sc.get('id'): sc['id'] = f'e{i:04d}'
    return done

def edit(project, instruction):
    """Returns (reply, changes). Uses the connected AI model when available."""
    from . import llm
    ops, reply = [], ''
    if llm.available():
        try:
            out = llm.plan_edits(instruction, project); ops = out.get('operations', []); reply = out.get('reply', '')
        except Exception: ops = []
    if not ops: ops = rule_edits(instruction, project)
    changes = apply(project, ops)
    if not changes: return 'לא הבנתי מה לשנות. נסו למשל: "תקצר את סצנה 2", "מוזיקה אפית", "בלי קריינות", "תעשה את זה דקה", "תעשה הכל ציורי".', []
    return reply or ('בוצע: ' + ', '.join(changes)), changes
