"""Production runner for prompt-agent projects: generative acquisition + chapter rendering.

* Generative scenes ('generate' key) are fetched once each through the provider route chosen by
  the agent (MCP → browser → API). No automatic resubmission after a provider call (avoids double
  billing). A failed scene falls back to its code-rendered version and is reported, never hidden.
* Long projects are split by 'chapter' and rendered in parallel processes (each with its own cache),
  then joined losslessly; captions are merged with offsets. Re-running reuses every cached scene.
"""
import json, os, sys, subprocess, shutil, copy, time
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from .core import json_write, probe, clock, ff, digest

ROOT = Path(__file__).resolve().parents[1]

def acquire_photos(project, out, log=print):
    """Scenes with photo_query get a real, openly licensed photo; failures fall back to an illustration."""
    from . import photos
    used, credits, report = set(), [], []
    for sc in project['scenes']:
        q = sc.pop('photo_query', None)
        if not q or sc.get('image') or sc.get('clip'): continue
        got = None
        try:
            for item in photos.search(q, 6):
                if item['url'] in used: continue
                try: path = photos.download(item, out / 'photos'); got = (item, path); break
                except photos.RateLimited: raise
                except Exception as e: log(f"photo skip: {str(e)[:80]}")
        except photos.RateLimited as e: log(str(e))
        except Exception as e: log(f"photo search failed: {str(e)[:100]}")
        if got:
            item, path = got; used.add(item['url']); sc['image'] = str(path); sc['credit'] = photos.credit_line(item)
            sc['source_provenance'] = {'provider': item['provider'], 'license': item['license'], 'author': item['author'], 'source': item['source']}
            credits.append(f"{sc['id']}: {item.get('title', '')} — {item['author']} — {item['license']} — {item['source']}"); report.append({'scene': sc['id'], 'state': 'photo', 'provider': item['provider']})
        else:
            sc['style'] = 'illustration'; sc['scene_hint'] = q; report.append({'scene': sc['id'], 'state': 'illustration_fallback'})
    if credits: (out / 'credits.txt').write_text('קרדיטים לתמונות (רישיונות חופשיים)\n' + '\n'.join(credits) + '\n', encoding='utf-8')
    return report

def generate_scene(sc, g, out, config, route, project):
    """One generative shot through one service/route; returns the saved clip path (raises on failure)."""
    from .majestic import provider_media
    target = Path(out) / 'generated' / f"{sc['id']}.media"; target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists() and target.stat().st_size > 0: return target   # re-run reuses what was already generated
    if route == 'browser':
        from .browser_agent import AGENT
        path = AGENT.generate(g['provider'], g['prompt'], target.with_suffix('.mp4'), 'video')['path']
    elif route == 'mcp' and (config.get(g['provider'], {}).get('mcp') or {}).get('hub'):
        from . import mcp_hub
        path = mcp_hub.generate(g['provider'], config[g['provider']]['mcp'], {'prompt': g['prompt'], 'seconds': sc['duration_seconds'], 'ratio': project['ratio']}, target.with_suffix('.mp4'), 'video')
    else:
        path = provider_media(config, g['provider'], route, {'prompt': g['prompt'], 'title': project['title'], 'duration': sc['duration_seconds'], 'ratio': project['ratio']}, target, True)
    if not any(x['codec_type'] == 'video' for x in probe(path)['streams']): raise ValueError('הספק לא החזיר וידאו')
    if Path(path) != target: shutil.copyfile(path, target)
    return target

def acquire_generative(project, out, config, route, authorized, log=print):
    report = []
    for sc in project['scenes']:
        g = sc.pop('generate', None)
        if not g: continue
        try:
            if not authorized and not (Path(out) / 'generated' / f"{sc['id']}.media").exists(): raise PermissionError('נדרש אישור הוצאה')
            target = generate_scene(sc, g, out, config, g.get('route') or route, project)
            sc['clip'] = str(target); sc['clip_fit'] = 'cover'; sc['source_provenance'] = {'provider': g['provider'], 'route': route, 'prompt': g['prompt']}
            report.append({'scene': sc['id'], 'state': 'generated'}); log(f"{sc['id']}: generated via {g['provider']}/{route}")
        except Exception as e:
            report.append({'scene': sc['id'], 'state': 'fallback_code', 'error': str(e)[:300]}); log(f"{sc['id']}: generative failed, code fallback ({str(e)[:120]})")
    return report

def _render_one(project_path, out_dir, allow_paid, logf):
    args = [sys.executable, str(ROOT / 'scripts/studio.py'), 'render', str(project_path), '--out', str(out_dir)] + (['--allow-paid'] if allow_paid else [])
    with open(logf, 'w') as log:
        r = subprocess.run(args, stdout=log, stderr=subprocess.STDOUT)
    if r.returncode: raise RuntimeError(f'רינדור נכשל ({Path(out_dir).name}): ' + Path(logf).read_text()[-400:])
    return Path(out_dir) / 'final.mp4'

def _parse_srt(text):
    import re
    def sec(x): h, m, s = x.replace(',', '.').split(':'); return int(h) * 3600 + int(m) * 60 + float(s)
    for block in re.split(r'\n\s*\n', text.strip()):
        lines = block.strip().split('\n')
        if len(lines) >= 3 and '-->' in lines[1]:
            a, b = [x.strip() for x in lines[1].split('-->')]; yield sec(a), sec(b), '\n'.join(lines[2:])

def _watermark(path):
    """סימן מים עדין בפינה (כבוי כברירת מחדל). קידוד וידאו מחדש, האודיו והפרקים נשמרים."""
    font = str(ROOT / 'studio/fonts/Rubik-Variable.ttf').replace('\\', '/').replace(':', '\\:')
    tmp = path.with_name('final_wm.mp4')
    vf = (f"drawtext=fontfile='{font}':text='MAJESTIC VIEW':fontsize=max(12\\,min(w\\,h)*0.028):fontcolor=white@0.78:"
          "shadowcolor=black@0.9:shadowx=1:shadowy=1:x=w-tw-min(w\\,h)*0.035:y=min(w\\,h)*0.035")
    try:
        ff('-i', path, '-map', '0', '-vf', vf, '-c:v', 'libx264', '-preset', 'fast', '-crf', '19', '-pix_fmt', 'yuv420p', '-c:a', 'copy', '-map_chapters', '0', '-movflags', '+faststart', tmp)
        tmp.replace(path)
    except Exception:
        tmp.unlink(missing_ok=True); raise


def _finish_audio(project, out, timeline, progress):
    a = project.get('audio') or {}
    if not (a.get('music') or a.get('sfx')): return None
    from .audio_engine import finalize
    progress(stage='quality', chapters_done=1, chapters_total=1)
    has_voice = project.get('voice', {}).get('provider', 'none') != 'none'
    return finalize(out / 'final.mp4', out, timeline, project['scenes'], a.get('mood', 'cinematic'), bool(a.get('music')), bool(a.get('sfx')),
                    float(a.get('music_volume', .5)), has_voice, a.get('music_file'))

def render_project(project, out, allow_paid=False, workers=None, progress=None):
    """Render a (possibly chaptered) project dict into out/final.mp4. Returns report dict."""
    out = Path(out); out.mkdir(parents=True, exist_ok=True); progress = progress or (lambda **k: None)
    chapters = sorted({sc.get('chapter', 1) for sc in project['scenes']})
    if len(chapters) <= 1:
        path = out / 'project.json'; json_write(path, project)
        progress(stage='rendering', chapters_done=0, chapters_total=1)
        _render_one(path, out, allow_paid, out / 'render.log')
        rep = json.loads((out / 'report.json').read_text()); rep['chapters'] = 1
        rep['audio'] = _finish_audio(project, out, rep['timeline'], progress); json_write(out / 'report.json', rep); return rep
    workers = workers or max(1, min(len(chapters), (os.cpu_count() or 2) // 2 + 1, 4))
    jobs = []
    for c in chapters:
        cp = copy.deepcopy(project); cp['scenes'] = [sc for sc in project['scenes'] if sc.get('chapter', 1) == c]
        d = out / 'chapters' / f'ch{c:03d}'; d.mkdir(parents=True, exist_ok=True); json_write(d / 'project.json', cp); jobs.append((c, d))
    json_write(out / 'project.json', project)
    done = [0]
    def run(job):
        c, d = job; f = _render_one(d / 'project.json', d, allow_paid, d / 'render.log'); done[0] += 1
        progress(stage='rendering', chapters_done=done[0], chapters_total=len(jobs)); return c, d, f
    progress(stage='rendering', chapters_done=0, chapters_total=len(jobs))
    with ThreadPoolExecutor(workers) as pool: results = sorted(pool.map(run, jobs))
    # Join chapters (same codec settings -> stream copy) and merge captions
    lst = out / 'chapters.txt'; lst.write_text(''.join(f"file '{f.relative_to(out)}'\n" for _, _, f in results), encoding='utf-8')
    ff('-f', 'concat', '-safe', '0', '-i', lst, '-c', 'copy', '-movflags', '+faststart', out / 'final.mp4')
    cues, offset, timeline, marks = [], 0.0, [], []
    for c, d, f in results:
        dur = float(probe(f)['format']['duration']); marks.append({'chapter': c, 'start': round(offset, 3), 'title': (project.get('title') if c == chapters[0] else None) or next((x for sc in project['scenes'] if sc.get('chapter', 1) == c for x in [sc.get('subtitle') or sc.get('title') or (sc.get('narration') or '')[:60]] if x), f'פרק {c}')})
        srt = d / 'captions.srt'
        if srt.exists(): cues += [(a + offset, b + offset, t) for a, b, t in _parse_srt(srt.read_text(encoding='utf-8'))]
        rep = json.loads((d / 'report.json').read_text())
        timeline += [{**x, 'start': x['start'] + offset, 'end': x['end'] + offset, 'chapter': c} for x in rep['timeline']]
        offset += dur
    (out / 'captions.srt').write_text(''.join(f'{i}\n{clock(a)} --> {clock(b)}\n{t}\n\n' for i, (a, b, t) in enumerate(cues, 1)), encoding='utf-8')
    (out / 'chapters.ffmeta').write_text(';FFMETADATA1\n' + ''.join(f"[CHAPTER]\nTIMEBASE=1/1000\nSTART={int(m['start'] * 1000)}\nEND={int((marks[i + 1]['start'] if i + 1 < len(marks) else offset) * 1000)}\ntitle={m['title']}\n" for i, m in enumerate(marks)), encoding='utf-8')
    tmp = out / 'final_ch.mp4'
    try:
        ff('-i', out / 'final.mp4', '-i', out / 'chapters.ffmeta', '-map_metadata', '1', '-map_chapters', '1', '-c', 'copy', '-movflags', '+faststart', tmp); tmp.replace(out / 'final.mp4')
    except Exception: tmp.unlink(missing_ok=True)
    if project.get('watermark') is True: _watermark(out / 'final.mp4')
    info = probe(out / 'final.mp4'); vs = next(x for x in info['streams'] if x['codec_type'] == 'video'); actual = float(info['format']['duration'])
    qa = {'width': vs['width'], 'height': vs['height'], 'audio': any(x['codec_type'] == 'audio' for x in info['streams']), 'actual_seconds': actual, 'planned_seconds': offset, 'duration_ok': abs(actual - offset) < 1.0}
    rep = {'version': '6.0.0', 'chapters': len(results), 'chapter_marks': marks, 'timeline': timeline, 'qa': qa, 'output': 'final.mp4', 'captions': 'captions.srt', 'sha256': digest(out / 'final.mp4')}
    rep['audio'] = _finish_audio(project, out, timeline, progress)
    json_write(out / 'report.json', rep)
    if not (qa['duration_ok'] and qa['audio']): raise RuntimeError('בדיקת איכות נכשלה; ראו report.json')
    return rep
