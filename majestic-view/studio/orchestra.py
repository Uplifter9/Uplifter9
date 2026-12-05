"""Orchestra — one request, many services working together, each through its own sub-agent.

The plan (from prompt_agent.build) says which scenes are code, photos or generative. The orchestra:
  * spreads the generative scenes over every video service the user named (or every ready one),
    round-robin, each service through its own route (MCP / browser / API);
  * runs one sub-agent per service in parallel threads. Browser sub-agents share the engine's one
    Playwright thread, so their browser steps take turns; API / MCP sub-agents really run side by side;
  * runs the music sub-agent (Suno in the browser, when asked and approved) next to them;
  * leaves narration (edge-tts / ElevenLabs / Cartesia), captions, mixing and assembly to the render
    sub-agent (longform.render_project), which uses everything the others brought back.
Every step reports a real state. A scene whose service fails falls back to its code version and is
reported. After a sign-in / human-check stop, that service's remaining scenes are not retried (no
hammering, no double billing). Nothing is paid for without the user's approval ("authorized").
"""
import re, threading, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .formats import VIDEO_PROVIDERS

NAMES = {**VIDEO_PROVIDERS, 'luma': 'Luma', 'pika': 'Pika', 'grok_imagine': 'Grok Imagine', 'suno': 'Suno', 'edge': 'קול טבעי חינמי',
         'elevenlabs': 'ElevenLabs', 'cartesia': 'Cartesia', 'local': 'eSpeak'}
ICON = {'veo': '🎥', 'kling': '🎞️', 'runway': '🛫', 'meta': '🔵', 'sora': '🌀', 'minimax': '🌊', 'luma': '💡', 'pika': '⚡', 'grok_imagine': '⚫', 'midjourney': '⛵', 'suno': '🎵'}


def providers_in(text, table):
    """Every video service named in the request, in order of first mention."""
    low = (text or '').lower(); hits = []
    for pid, words in table:
        pos = [low.find(w.lower()) for w in words if w.lower() in low]
        if pos: hits.append((min(pos), pid))
    return [p for _, p in sorted(hits)]


def assign(scene_ids, providers, config, route, choose):
    """Round-robin the generative scenes over the services that are ready. Returns (mapping, routes, warnings)."""
    ready, routes, warnings = [], {}, []
    for p in dict.fromkeys(providers):
        try: routes[p] = choose(config or {}, p, route); ready.append(p)
        except ValueError as e: warnings.append(f"{NAMES.get(p, p)} לא מחובר ({route}) — הסצנות שלו יחולקו לשירותים האחרים. {str(e)[:120]}")
    if not ready: return {}, routes, warnings
    return {sid: ready[i % len(ready)] for i, sid in enumerate(scene_ids)}, routes, warnings


def steps_for(project, s):
    """The visible plan: one line per sub-agent / step, before anything runs."""
    gen = [sc for sc in project['scenes'] if sc.get('generate')]
    steps = [{'id': 'script', 'agent': '🧠 מוח', 'title': 'סטוריבורד ותסריט', 'state': 'done'}]
    by = {}
    for sc in gen: by.setdefault(sc['generate']['provider'], []).append(sc['id'])
    for p, ids in by.items():
        steps.append({'id': f'gen_{p}', 'agent': f"{ICON.get(p, '🎬')} סוכן {NAMES.get(p, p)}", 'provider': p, 'route': next((sc['generate'].get('route') or '') for sc in gen if sc['generate']['provider'] == p),
                      'title': f"{len(ids)} שוטים גנרטיביים", 'scenes': ids, 'done': 0, 'state': 'pending'})
    photos = sum(1 for sc in project['scenes'] if sc.get('photo_query'))
    if photos: steps.append({'id': 'photos', 'agent': '🖼️ סוכן תמונות', 'title': f'{photos} תמונות אמיתיות ברישיון חופשי', 'state': 'pending'})
    a = project.get('audio', {})
    if a.get('music'):
        src = 'suno' if s.get('music_source') == 'suno' else ('upload' if a.get('music_file') else 'local')
        steps.append({'id': 'music', 'agent': '🎵 סוכן מוזיקה', 'provider': src, 'title': {'suno': 'שיר מ-Suno (בדפדפן)', 'upload': 'המוזיקה שהעליתם', 'local': 'פסקול מקורי ממנוע המוזיקה המקומי'}[src], 'state': 'pending'})
    v = project.get('voice', {}).get('provider', 'none')
    if v != 'none': steps.append({'id': 'voice', 'agent': '🎙️ סוכן קריינות', 'provider': v, 'title': f"קריינות: {NAMES.get(v, v)}", 'state': 'pending'})
    code = sum(1 for sc in project['scenes'] if not sc.get('generate'))
    steps.append({'id': 'render', 'agent': '🎬 סוכן רינדור', 'title': f'{code} סצנות בקוד + חיבור, כתוביות, מיקס, סימני מים', 'state': 'pending'})
    return steps


class Board:
    """Thread-safe step board; on_change gets a fresh copy after every update."""
    def __init__(self, steps, on_change=None):
        self.steps = steps; self.lock = threading.Lock(); self.on_change = on_change or (lambda st: None)
    def set(self, sid, **kw):
        with self.lock:
            for st in self.steps:
                if st['id'] == sid: st.update(kw); break
            snap = [dict(x) for x in self.steps]
        self.on_change(snap)
    def get(self, sid):
        return next((x for x in self.steps if x['id'] == sid), None)


def _music_prompt(project, s):
    mood = project.get('audio', {}).get('mood') or 'cinematic'
    return f"{mood} instrumental soundtrack for a video about {s.get('topic') or project.get('title')}, no vocals"[:400]


def run(project, out, config, s, gen_one, board, log=print, browser=None, ctl=None, budget=None):
    """Run the media sub-agents in parallel. gen_one(sc, g, route) -> path (raises on failure).
    ctl: jobctl.Control (pause / stop). budget: credits.Budget (cap on expected credits for this production)."""
    from . import credits, jobctl
    ctl = ctl or jobctl.NONE; budget = budget or credits.Budget(s.get('budget'))
    authorized = s.get('authorized') is True
    groups = {}
    for sc in project['scenes']:
        if sc.get('generate'): groups.setdefault(sc['generate']['provider'], []).append(sc)
    report, rlock = [], threading.Lock()

    def service_agent(provider, scenes):
        sid = f'gen_{provider}'; board.set(sid, state='running', started=time.time())
        done = failed = 0; stop_reason = None
        for sc in scenes:
            g = sc.pop('generate'); route = g.get('route') or 'auto'
            if stop_reason:
                with rlock: report.append({'scene': sc['id'], 'provider': provider, 'state': 'fallback_code', 'error': stop_reason})
                failed += 1; continue
            board.set(sid, detail=f"שוט {done + failed + 1}/{len(scenes)} · {route}")
            price = credits.cost(provider, sc.get('duration_seconds', 5)); taken = False
            cached = Path(out) / 'generated' / f"{sc['id']}.media"
            if cached.exists() and cached.stat().st_size > 0:   # made before a pause / stop: reuse, no new charge
                sc['clip'] = str(cached); sc['clip_fit'] = 'cover'; sc['source_provenance'] = {'provider': provider, 'route': route, 'prompt': g['prompt'], 'reused': True}
                done += 1; board.set(sid, done=done)
                with rlock: report.append({'scene': sc['id'], 'provider': provider, 'state': 'generated', 'reused': True})
                continue
            try:
                if not authorized: raise PermissionError('נדרש אישור הוצאה')
                ctl.checkpoint()
                if credits.affordable(provider, sc.get('duration_seconds', 5)) is False: raise PermissionError(f'נגמרו הקרדיטים ב-{NAMES.get(provider, provider)}')
                if not budget.take(price): raise PermissionError('התקציב שהגדרתם להפקה נגמר')
                taken = True
                path = gen_one(sc, g, route)
                credits.spend(provider, price, sc['id'])
                sc['clip'] = str(path); sc['clip_fit'] = 'cover'; sc['source_provenance'] = {'provider': provider, 'route': route, 'prompt': g['prompt']}
                done += 1; board.set(sid, done=done)
                with rlock: report.append({'scene': sc['id'], 'provider': provider, 'state': 'generated'})
                log(f"{sc['id']}: {NAMES.get(provider, provider)} ✓")
            except Exception as e:
                failed += 1; msg = str(e)[:240]
                if taken and not isinstance(e, jobctl.Stopped): budget.give_back(price)   # failed at the provider: nothing (expected) was spent
                if isinstance(e, (PermissionError, jobctl.Stopped)) or type(e).__name__ == 'NeedUser' or re.search(r'התחבר|sign.?in|log.?in|captcha|אנוש', msg, re.I): stop_reason = msg
                with rlock: report.append({'scene': sc['id'], 'provider': provider, 'state': 'fallback_code', 'error': msg})
                log(f"{sc['id']}: {NAMES.get(provider, provider)} נכשל — גרסת קוד ({msg[:100]})")
        board.set(sid, state='done' if not failed else ('partial' if done else 'fallback'), detail=(f'{done} נוצרו' + (f', {failed} בקוד' if failed else '')) + (f' · {stop_reason[:80]}' if stop_reason else ''), ended=time.time())

    def music_agent():
        st = board.get('music')
        if not st or st.get('provider') != 'suno': return
        board.set('music', state='running', started=time.time())
        try:
            if not authorized: raise PermissionError('Suno צורך קרדיטים — נדרש אישור הוצאה')
            ctl.checkpoint()
            if credits.affordable('suno') is False: raise PermissionError('נגמרו הקרדיטים ב-Suno')
            if not budget.take(credits.cost('suno')): raise PermissionError('התקציב שהגדרתם להפקה נגמר')
            ag = browser
            if ag is None:
                from .browser_agent import AGENT as ag
            target = Path(out) / 'music' / 'suno.mp3'; target.parent.mkdir(parents=True, exist_ok=True)
            res = ag.generate('suno', _music_prompt(project, s), target, 'music')
            credits.spend('suno', credits.cost('suno'), 'music')
            project.setdefault('audio', {})['music_file'] = str(res['path']); board.set('music', state='done', detail='השיר מ-Suno נכנס לפסקול', ended=time.time())
            with rlock: report.append({'scene': 'music', 'provider': 'suno', 'state': 'generated'})
        except Exception as e:
            board.set('music', state='fallback', detail=f'פסקול מקומי במקום ({str(e)[:120]})', ended=time.time())
            with rlock: report.append({'scene': 'music', 'provider': 'suno', 'state': 'fallback_local', 'error': str(e)[:240]})

    jobs = [(service_agent, (p, scs)) for p, scs in groups.items()] + [(music_agent, ())]
    with ThreadPoolExecutor(max_workers=max(1, min(6, len(jobs)))) as pool:
        futs = [pool.submit(fn, *a) for fn, a in jobs]
        for f in futs: f.result()
    return report
