"""Autonomous browser — the studio drives a real Chromium window with a persistent profile.

Connect once: "התחבר" opens the service's sign-in page in the studio's own browser window; you sign in
(Google / email) yourself. Cookies stay in workspace/browser-profile, so later the agent can open the
service, type the prompt, start the generation, wait and download the result — without you.

How a generation runs:
 1. Generic recipe: find the prompt box, type the prompt, press the create button, wait for a new
    <video>/<audio>/<img> result or a download, save it.
 2. If that fails and an AI model is connected, an LLM-guided loop reads the page's interactive elements
    and decides the next step (fill / click / wait / download), up to N steps.
Safety: never types passwords or payment data, never clicks buy/upgrade/subscribe, stops and asks you
when a sign-in, CAPTCHA or human check appears (it never tries to bypass them). Each prompt is submitted
once — no automatic resubmission. Some services' terms forbid automation; that is shown in the UI.
"""
import glob, json, os, queue, re, threading, time
from pathlib import Path
from . import connections

ROOT = Path(__file__).resolve().parents[1]
PROFILE = Path(os.getenv('MV_BROWSER_PROFILE', str(ROOT / 'workspace' / 'browser-profile')))
FORBIDDEN = re.compile(r'(buy|purchase|subscribe|upgrade|checkout|payment|pay now|billing|credit card|delete account|רכישה|רכוש|קנה|שדרג|מנוי|תשלום|לתשלום|כרטיס אשראי|מחק חשבון)', re.I)
HUMAN_CHECK = re.compile(r'(captcha|i\'?m not a robot|verify you are human|unusual traffic|אני לא רובוט|אימות אנושי)', re.I)
CREATE_WORDS = re.compile(r'^(create|generate|make|imagine|run|go|submit|send|צור|יצירה|הפק|שלח|הפעל)\b', re.I)
LOGGED_OUT = re.compile(r'^(sign in|log in|login|sign up|continue with google|התחבר|התחברות|כניסה|הירשם)$', re.I)

SNAPSHOT_JS = """() => {
  const vis = e => { const r = e.getBoundingClientRect(); const s = getComputedStyle(e); return r.width > 4 && r.height > 4 && s.visibility !== 'hidden' && s.display !== 'none'; };
  const els = [...document.querySelectorAll('button, a[href], input, textarea, select, [role=button], [contenteditable=true], [contenteditable=""]')].filter(vis).slice(0, 150);
  window.__mv = els;
  const items = els.map((e, i) => ({i, tag: e.tagName.toLowerCase(), type: e.type || '', text: (e.innerText || e.value || '').trim().slice(0, 80),
     label: (e.getAttribute('aria-label') || e.getAttribute('placeholder') || e.getAttribute('title') || '').slice(0, 80), disabled: !!e.disabled}));
  const media = [...document.querySelectorAll('video, audio, img')].filter(e => (e.currentSrc || e.src) && (e.tagName !== 'IMG' || e.naturalWidth >= 384)).map((e, i) => ({i, tag: e.tagName.toLowerCase(), src: (e.currentSrc || e.src).slice(0, 300)}));
  return {url: location.href, title: document.title, text: document.body.innerText.slice(0, 1500), items, media};
}"""

class NeedUser(RuntimeError): pass
class NotSubmitted(RuntimeError): pass

def chromium_path():
    env = os.getenv('MV_CHROMIUM')
    if env: return env
    found = glob.glob('/opt/pw-browsers/chromium-*/chrome-linux*/chrome')
    return found[0] if found else None

def has_display():
    import sys
    return sys.platform in ('darwin', 'win32') or bool(os.getenv('DISPLAY') or os.getenv('WAYLAND_DISPLAY'))

class BrowserAgent:
    """One worker thread owns Playwright (it is not thread-safe); callers submit jobs and wait."""
    def __init__(self):
        self.q = queue.Queue(); self.thread = None; self.ctx = None; self.pw = None; self.status_msg = ''

    def _ensure_thread(self):
        if self.thread and self.thread.is_alive(): return
        self.thread = threading.Thread(target=self._loop, daemon=True); self.thread.start()

    def _loop(self):
        while True:
            fn, args, box, done = self.q.get()
            try: box['result'] = fn(*args)
            except BaseException as e: box['error'] = e
            done.set()

    def call(self, fn, *args, timeout=1800):
        self._ensure_thread(); box = {}; done = threading.Event(); self.q.put((fn, args, box, done))
        if not done.wait(timeout): raise TimeoutError('הדפדפן לא הגיב בזמן')
        if 'error' in box: raise box['error']
        return box.get('result')

    # ---- inside worker thread ----
    def _context(self, headless=None):
        if self.ctx:
            try: self.ctx.pages; return self.ctx
            except Exception: self.ctx = None
        from playwright.sync_api import sync_playwright
        self.pw = self.pw or sync_playwright().start(); PROFILE.mkdir(parents=True, exist_ok=True)
        headless = (not has_display()) if headless is None else headless
        opts = dict(headless=headless, accept_downloads=True, viewport={'width': 1280, 'height': 860}, locale='he-IL')
        if os.getenv('MV_BROWSER_CHANNEL'): opts['channel'] = os.environ['MV_BROWSER_CHANNEL']  # e.g. "chrome" for the installed Google Chrome
        elif chromium_path(): opts['executable_path'] = chromium_path()
        self.ctx = self.pw.chromium.launch_persistent_context(str(PROFILE), **opts); return self.ctx

    def _open_login(self, service):
        s = connections.SERVICES[service]; ctx = self._context(); page = ctx.new_page(); page.goto(s.get('login') or s['site'], wait_until='domcontentloaded', timeout=60000)
        try: page.bring_to_front()
        except Exception: pass
        connections.set_service(service, browser_opened=time.time())
        return {'opened': True, 'headless': not has_display(), 'url': page.url}

    def _check(self, service):
        s = connections.SERVICES[service]; ctx = self._context(); domain = s.get('domain', '')
        cookies = [c for c in ctx.cookies() if domain and domain in c.get('domain', '')]
        page = ctx.new_page()
        try:
            page.goto(s.get('create') or s['site'], wait_until='domcontentloaded', timeout=60000); page.wait_for_timeout(2500)
            snap = page.evaluate(SNAPSHOT_JS)
            logged_out = any(LOGGED_OUT.match((it['text'] or it['label']).strip()) for it in snap['items'])
        finally: page.close()
        connected = bool(cookies) and not logged_out
        connections.set_service(service, browser_connected=connected, browser_checked=time.time(), browser_cookies=len(cookies))
        return {'connected': connected, 'cookies': len(cookies), 'logged_out_button': logged_out}

    def _generate(self, service, prompt, out_path, kind, max_wait, use_llm):
        s = connections.SERVICES[service]; ctx = self._context(); page = ctx.new_page(); log = []
        try:
            page.goto(s.get('create') or s['site'], wait_until='domcontentloaded', timeout=60000); page.wait_for_timeout(2500)
            before = {m['src'] for m in page.evaluate(SNAPSHOT_JS)['media']}
            try:
                self._recipe(page, prompt, log)
            except NeedUser: raise
            except Exception as e:
                log.append(f'recipe: {str(e)[:120]}')
                from . import llm
                if not (use_llm and llm.available()): raise RuntimeError('המתכון הכללי לא הצליח באתר הזה, ואין מודל AI מחובר שיוביל את הדפדפן. ' + '; '.join(log[-3:]))
                return self._llm_loop(page, prompt, before, out_path, kind, max_wait, log, service)
            # the prompt was submitted once: only wait for the result, never resubmit
            return self._await_media(page, before, out_path, kind, max_wait, log)
        finally:
            try: page.close()
            except Exception: pass

    def _guard(self, page):
        snap = page.evaluate(SNAPSHOT_JS)
        if HUMAN_CHECK.search(snap['text']): raise NeedUser('האתר מבקש אימות אנושי (CAPTCHA). השלימו אותו בחלון הדפדפן ונסו שוב.')
        if any(LOGGED_OUT.match((it['text'] or it['label']).strip()) for it in snap['items']) and not any(it['tag'] in ('textarea',) for it in snap['items']):
            raise NeedUser('צריך להתחבר לשירות בדפדפן של האולפן (כפתור "התחבר" במרכז החיבורים).')
        return snap

    def _recipe(self, page, prompt, log):
        snap = self._guard(page)
        boxes = [it for it in snap['items'] if (it['tag'] == 'textarea' or it['type'] in ('text', 'search') or it['tag'] == 'div') and not it['disabled']]
        if not boxes: raise RuntimeError('לא נמצאה תיבת פרומפט')
        box = max(boxes, key=lambda it: (it['tag'] == 'textarea', 'prompt' in (it['label'] + it['text']).lower() or 'describe' in it['label'].lower() or 'תאר' in it['label']))
        el = page.evaluate_handle(f'() => window.__mv[{box["i"]}]').as_element(); el.click(); el.fill(prompt) if box['tag'] != 'div' else page.keyboard.type(prompt, delay=5)
        log.append(f'filled #{box["i"]}'); page.wait_for_timeout(600)
        snap = page.evaluate(SNAPSHOT_JS)
        buttons = [it for it in snap['items'] if it['tag'] in ('button', 'div', 'a') and not it['disabled'] and CREATE_WORDS.search((it['text'] or it['label']).strip()) and not FORBIDDEN.search(it['text'] + it['label'])]
        if not buttons: raise NotSubmitted('לא נמצא כפתור יצירה ודאי')   # nothing submitted yet -> safe to hand over
        page.evaluate(f'() => window.__mv[{buttons[0]["i"]}].click()'); log.append(f'clicked "{buttons[0]["text"] or buttons[0]["label"]}"')

    def _await_media(self, page, before, out_path, kind, max_wait, log):
        deadline = time.time() + max_wait; tags = {'video': ('video',), 'music': ('audio', 'video'), 'image': ('img',)}.get(kind, ('video', 'audio', 'img'))
        while time.time() < deadline:
            page.wait_for_timeout(3000)
            snap = page.evaluate(SNAPSHOT_JS)
            if HUMAN_CHECK.search(snap['text']): raise NeedUser('האתר מבקש אימות אנושי. השלימו אותו בחלון הדפדפן ונסו שוב.')
            new = [m for m in snap['media'] if m['src'] not in before and m['tag'] in tags and not m['src'].startswith('data:')]
            if new: return self._save(page, new[-1]['src'], out_path, log)
        raise TimeoutError('לא התקבלה תוצאה בזמן שהוקצב')

    def _save(self, page, src, out_path, log):
        out_path = Path(out_path); out_path.parent.mkdir(parents=True, exist_ok=True)
        if src.startswith('blob:'):
            b64 = page.evaluate("async u => { const b = await (await fetch(u)).blob(); return await new Promise(r => { const f = new FileReader(); f.onload = () => r(f.result.split(',')[1]); f.readAsDataURL(b); }); }", src)
            import base64; out_path.write_bytes(base64.b64decode(b64))
        else:
            r = page.request.get(src, timeout=300000)
            if not r.ok: raise RuntimeError(f'הורדה נכשלה ({r.status})')
            data = r.body()
            if len(data) > 1_000_000_000: raise ValueError('קובץ גדול מדי')
            out_path.write_bytes(data)
        log.append(f'saved {out_path.name}'); return {'path': str(out_path), 'source': src[:300], 'log': log}

    def _llm_loop(self, page, prompt, before, out_path, kind, max_wait, log, service, steps=25):
        from . import llm
        schema = {'type': 'object', 'additionalProperties': False, 'required': ['action', 'index', 'text', 'reason'],
                  'properties': {'action': {'type': 'string', 'enum': ['fill', 'click', 'press_enter', 'wait', 'download', 'need_user', 'fail']},
                                 'index': {'type': 'integer'}, 'text': {'type': 'string'}, 'reason': {'type': 'string'}}}
        system = ('You operate a web page for the user to generate media. Goal: submit the prompt once and download the resulting ' + kind +
                  '. Choose ONE next action. Rules: never type passwords or payment data; never click buy/upgrade/subscribe/billing; '
                  'if a sign-in, CAPTCHA or payment wall appears use need_user; do not submit the same prompt twice; '
                  'use download with index = media index when the result media is visible; use wait while generating.')
        submitted = False; deadline = time.time() + max_wait
        for step in range(steps):
            snap = self._guard(page)
            new = [m for m in snap['media'] if m['src'] not in before and not m['src'].startswith('data:')]
            act = llm.complete_json(system, json.dumps({'prompt': prompt, 'already_submitted': submitted, 'page': snap, 'new_media': new}, ensure_ascii=False)[:60000], schema, max_tokens=4000)
            a = act.get('action'); i = int(act.get('index', -1)); log.append(f'llm:{a}:{i}')
            if a == 'need_user': raise NeedUser('הסוכן צריך אותך בחלון הדפדפן: ' + str(act.get('reason', ''))[:200])
            if a == 'fail': raise RuntimeError('הסוכן לא הצליח: ' + str(act.get('reason', ''))[:200])
            if a == 'download':
                pool = new or snap['media']
                if 0 <= i < len(snap['media']): return self._save(page, snap['media'][i]['src'], out_path, log)
                if pool: return self._save(page, pool[-1]['src'], out_path, log)
                continue
            if a == 'wait':
                if time.time() > deadline: raise TimeoutError('לא התקבלה תוצאה בזמן');
                page.wait_for_timeout(5000); continue
            if not (0 <= i < len(snap['items'])): continue
            it = snap['items'][i]
            if FORBIDDEN.search(it['text'] + ' ' + it['label']): log.append('blocked forbidden click'); continue
            if it['type'] == 'password': raise NeedUser('נדרשת סיסמה — התחברו בעצמכם בחלון הדפדפן.')
            el = page.evaluate_handle(f'() => window.__mv[{i}]').as_element()
            if a == 'fill':
                text = act.get('text') or prompt
                if submitted and text.strip() == prompt.strip(): log.append('skip duplicate fill'); continue
                el.click(); (el.fill(text) if it['tag'] in ('input', 'textarea') else page.keyboard.type(text, delay=5))
            elif a == 'click':
                if submitted and CREATE_WORDS.search(it['text'] or it['label'] or ''): log.append('skip duplicate submit'); page.wait_for_timeout(4000); continue
                el.click(); submitted = submitted or bool(CREATE_WORDS.search(it['text'] or it['label'] or ''))
            elif a == 'press_enter':
                el.press('Enter'); submitted = True
            page.wait_for_timeout(1500)
        raise RuntimeError('הסוכן הגיע למספר הצעדים המרבי בלי תוצאה')

    def _close(self):
        if self.ctx:
            try: self.ctx.close()
            except Exception: pass
        self.ctx = None; return True

    # ---- public API (any thread) ----
    def connect(self, service): return self.call(self._open_login, service, timeout=120)
    def check(self, service): return self.call(self._check, service, timeout=120)
    def generate(self, service, prompt, out_path, kind='video', max_wait=900, use_llm=True):
        return self.call(self._generate, service, prompt, out_path, kind, max_wait, use_llm, timeout=max_wait + 300)
    def close(self): return self.call(self._close, timeout=30)

    def status(self):
        st = connections.get().get('services', {})
        return {sid: {'connected': bool(v.get('browser_connected')), 'checked': v.get('browser_checked')} for sid, v in st.items()}

AGENT = BrowserAgent()

def installed():
    import importlib.util
    return importlib.util.find_spec('playwright') is not None
