"""Autonomous mode: the agent picks the tools by itself.

For every generative shot it weighs, per ready service:
  * fit      — how good the service is at this kind of shot (credits.FIT),
  * credits  — traffic light / clips left (a red or empty service is skipped),
  * cost     — expected credits per shot (cheaper wins a tie),
  * load     — shots already given to it (spreads work so sub-agents run side by side),
  * budget   — the production's cap; once it would be crossed, the shot is done in code.
Services the user named are preferred (they still need to be ready). The brain (script writer) is
chosen the same way: a plan-based or local model before a pay-per-token API key ("token economy").
"""
import re
from . import credits

KINDS = [('people', r'אנש|אדם|ילד|אישה|גבר|פנים|רוקד|person|people|man|woman|face|dancer|crowd'),
         ('nature', r'טבע|ים|יער|הר|שמיים|מים|נהר|שקיעה|nature|ocean|sea|forest|mountain|sky|river|sunset|water'),
         ('product', r'מוצר|בקבוק|טלפון|נעל|מכונית|product|bottle|phone|shoe|car|logo'),
         ('abstract', r'מופשט|חלל|גלקסי|חלקיק|אנרגיה|abstract|space|galaxy|particle|energy|neon'),
         ('motion', r'רץ|טס|מתפוצץ|מהיר|תנועה|פעולה|run|fly|explod|fast|action|chase')]
LIGHT = {'green': 2.0, 'yellow': 0.8, 'unknown': 0.6, 'red': -99}


def shot_kind(prompt):
    low = (prompt or '').lower()
    for k, rx in KINDS:
        if re.search(rx, low): return k
    return 'realistic'


def pick(scenes, candidates, config, route, choose, budget=None, named=()):
    """scenes: [{'id','prompt','seconds'}]. Returns (mapping, routes, notes); a scene missing from mapping stays code."""
    routes, notes, ready = {}, [], []
    for p in dict.fromkeys(list(named) + list(candidates)):
        try: routes[p] = choose(config or {}, p, route); ready.append(p)
        except ValueError: pass
    if not ready: return {}, {}, ['אין עדיין שירות וידאו מחובר — הכול ייעשה בקוד (חינם).']
    rows = {r['provider']: r for r in credits.snapshot(ready)}
    load = {p: 0 for p in ready}; mapping = {}; why = {}
    for sc in scenes:
        kind = shot_kind(sc.get('prompt')); best, best_s = None, -1e9
        for p in ready:
            r = rows.get(p) or {}; c = credits.cost(p, sc.get('seconds', 5))
            if r.get('balance') is not None and r['balance'] < c * (load[p] + 1): continue   # not enough credits left
            s = credits.FIT.get(p, {}).get(kind, 1.5) + LIGHT.get(r.get('light', 'unknown'), 0.6) - min(c, 60) / 60 - 0.9 * load[p] + (1.2 if p in named else 0)
            if s > best_s: best, best_s = p, s
        if best is None:
            notes.append(f"{sc['id']}: אין שירות מחובר עם מספיק קרדיטים — בקוד"); continue
        c = credits.cost(best, sc.get('seconds', 5))
        if budget is not None and not budget.take(c):
            notes.append(f"{sc['id']}: התקציב להפקה נגמר — בקוד"); continue
        mapping[sc['id']] = best; load[best] += 1; why[best] = kind
    used = [p for p in ready if load[p]]
    if used: notes.insert(0, '🤖 בחירה אוטונומית: ' + ', '.join(f"{p}×{load[p]}" for p in used))
    return mapping, {p: routes[p] for p in used}, notes


def brain():
    """The script writer in token-economy order: plan / local first, pay-per-token last. Returns (provider, why)."""
    from . import llm, connections
    p, model = llm.active()
    if p in ('chatgpt', 'ollama') or p in llm.CLI_MAP: return p, 'בלי עלות לפי טוקן (מנוי / מקומי)'
    if p: return p, 'מפתח API — עלות לפי טוקן; ההנחיות נשמרות קצרות'
    return None, 'אין מוח מחובר — תסריט מתבנית מקומית (חינם)'
