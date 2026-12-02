"""Publishing extras: thumbnail image and a ready-to-paste description with chapter timestamps and credits."""
import json
from pathlib import Path
from .core import ff, probe

def _clock(t):
    t = int(t); h, r = divmod(t, 3600); m, s = divmod(r, 60)
    return f'{h}:{m:02d}:{s:02d}' if h else f'{m:02d}:{s:02d}'

def thumbnail(video, out_dir, timeline):
    """Frame from the first title-like scene (after its entrance animation), full resolution."""
    out = Path(out_dir) / 'thumbnail.jpg'; t = 1.4
    for item in timeline[:3]:
        if item['end'] - item['start'] > 2: t = item['start'] + min(1.6, (item['end'] - item['start']) * .6); break
    ff('-ss', f'{t:.2f}', '-i', video, '-frames:v', '1', '-q:v', '2', out); return out

def description(project, report, out_dir):
    title = project.get('title', ''); lines = [title, '']
    marks = report.get('chapter_marks') or []
    if not marks:  # chapters from scene titles for videos longer than 2 minutes
        dur = report.get('qa', {}).get('actual_seconds', 0)
        if dur > 120:
            scenes = {s['id']: s for s in project['scenes']}; step = max(30, dur / 12); last = -step
            for it in report.get('timeline', []):
                if it['start'] - last >= step:
                    sc = scenes.get(it['id'], {}); name = (sc.get('title') or sc.get('narration') or '').strip()[:60]
                    if name: marks.append({'start': it['start'], 'title': name}); last = it['start']
    if marks:
        if marks[0]['start'] > 0: marks.insert(0, {'start': 0, 'title': title})
        lines.append('פרקים:'); lines += [f"{_clock(m['start'])} {m['title']}" for m in marks]; lines.append('')
    src = (project.get('meta') or {}).get('text_source')
    if src: lines += [f"התוכן מבוסס על הערך \"{src['title']}\" בוויקיפדיה ({src['url']}), ברישיון {src['license']}.", '']
    credits = Path(out_dir) / 'credits.txt'
    if credits.exists(): lines += [credits.read_text(encoding='utf-8').strip(), '']
    lines.append('מוזיקה ואפקטים: מקוריים, נוצרו בקוד (Majestic View).')
    path = Path(out_dir) / 'description.txt'; path.write_text('\n'.join(lines) + '\n', encoding='utf-8'); return path
