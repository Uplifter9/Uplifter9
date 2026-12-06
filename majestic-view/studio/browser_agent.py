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
from concurrent.futures import ThreadPoolExecutor
_POOL = ThreadPoolExecutor(max_workers=4)
from pathlib import Path
from . import connections, browser_backends

ROOT = Path(__file__).resolve().parents[1]
PROFILE = Path(os.getenv('MV_BROWSER_PROFILE', str(ROOT / 'workspace' / 'browser-profile')))
DOWNLOADS = Path(os.getenv('MV_WORKSPACE', str(ROOT / 'workspace'))) / 'browser-downloads'
UPLOADS = Path(os.getenv('MV_WORKSPACE', str(ROOT / 'workspace'))) / 'browser-uploads'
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

_XVFB = None
def has_display():
    import sys
    return sys.platform in ('darwin', 'win32') or bool(os.getenv('DISPLAY') or os.getenv('WAYLAND_DISPLAY'))

def ensure_display():
    """On a Linux server without a screen, start a private virtual display (Xvfb) so Chromium runs as a real
    windowed browser. Google and other sign-in pages trust a windowed browser much more than a headless one."""
    global _XVFB
    import shutil, subprocess, sys
    if has_display() or sys.platform != 'linux' or not shutil.which('Xvfb') or os.getenv('MV_NO_XVFB'): return has_display()
    for n in range(99, 110):
        if Path(f'/tmp/.X11-unix/X{n}').exists(): continue
        _XVFB = subprocess.Popen(['Xvfb', f':{n}', '-screen', '0', '1440x1000x24', '-nolisten', 'tcp'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(50):
            if Path(f'/tmp/.X11-unix/X{n}').exists(): os.environ['DISPLAY'] = f':{n}'; return True
            time.sleep(0.1)
        _XVFB.kill(); _XVFB = None
    return has_display()

PRIVATE_HOST = re.compile(r'^(localhost|.*\.local|.*\.internal|127\.\d+\.\d+\.\d+|10\.\d+\.\d+\.\d+|192\.168\.\d+\.\d+|172\.(1[6-9]|2\d|3[01])\.\d+\.\d+|169\.254\.\d+\.\d+|0\.0\.0\.0|\[?::1\]?|100\.(6[4-9]|[7-9]\d|1[01]\d|12[0-7])\.\d+\.\d+|.*\.ts\.net|metadata\.google\.internal)$', re.I)

ALLOW_PRIVATE_FOR_TESTS = False   # unit tests serve mock sites from 127.0.0.1; never set in the app

MAX_TABS = max(1, min(8, int(os.getenv('MV_BROWSER_TABS', '4'))))


class _Task:
    """One browser sub-agent: a generator that yields how long it wants to wait, in its own tab."""
    def __init__(self, gen, box, done, service):
        self.gen, self.box, self.done, self.service = gen, box, done, service
        self.wake = 0.0; self.page = None; self.started = time.time()


class BrowserAgent:
    """One worker thread owns Playwright (it is not thread-safe); callers submit jobs and wait.
    Several generation sub-agents run side by side: each gets its own tab, and the worker switches
    between them whenever one is waiting (typing and clicking stay one at a time; the long waits for
    results overlap). The live view can show one tab or a split grid of all of them."""
    def __init__(self):
        self.q = queue.Queue(); self.thread = None; self.ctx = None; self.pw = None; self.status_msg = ''
        self.live_pages = []; self.live_size = {'width': 430, 'height': 860}; self.frame_lock = threading.Lock()
        self.chooser = None; self.pending_dl = []; self.downloads = []
        self.backend = 'local'; self.remote = None; self.browser = None; self.native_live = ''; self.backend_error = ''
        self.tasks = []; self.waiting = []; self.focus = None; self.took_pages = set(); self.peak_tabs = 0

    def _ensure_thread(self):
        if self.thread and self.thread.is_alive(): return
        self.thread = threading.Thread(target=self._loop, daemon=True); self.thread.start()

    def _pump(self):
        # Playwright's sync API only dispatches events (new windows, closes) while a call is running
        try:
            if self.ctx and self.live_pages and not self.live_pages[0].is_closed(): self.live_pages[0].wait_for_timeout(1)
        except Exception: pass

    def _loop(self):
        while True:
            while self.waiting and len(self.tasks) < MAX_TABS: self._start_task(*self.waiting.pop(0))
            if self.tasks:
                nxt = min(t.wake for t in self.tasks); timeout = max(0.0, min(0.05, nxt - time.time()))
            else: timeout = 0.25
            try: fn, args, box, done = self.q.get(timeout=timeout)
            except queue.Empty: fn = None
            if fn is not None:
                if fn == self._generate:
                    if len(self.tasks) < MAX_TABS: self._start_task(args, box, done)
                    else: self.waiting.append((args, box, done))
                else:
                    try: box['result'] = fn(*args)
                    except BaseException as e: box['error'] = e
                    done.set()
            if self.tasks: self._step_tasks()
            elif fn is None: self._pump()

    def _start_task(self, args, box, done):
        t = _Task(None, box, done, args[0]); t.gen = self._generate(*args, task=t); self.tasks.append(t)
        self.peak_tabs = max(self.peak_tabs, len(self.tasks))

    def _step_tasks(self):
        now = time.time()
        for t in list(self.tasks):
            if t.wake > now: continue
            try: t.wake = time.time() + (next(t.gen) or 0) / 1000
            except StopIteration as e: t.box['result'] = e.value; self._end_task(t)
            except BaseException as e: t.box['error'] = e; self._end_task(t)
        # let Playwright dispatch page events (downloads, popups, closes) while every task is waiting
        try:
            pg = next((t.page for t in self.tasks if t.page is not None and not t.page.is_closed()), None)
            if pg is not None: pg.wait_for_timeout(15)
        except Exception: pass

    def _end_task(self, t):
        if t in self.tasks: self.tasks.remove(t)
        if self.focus is t: self.focus = None
        t.done.set()

    def _focused(self):
        if self.focus in self.tasks and self.focus.page is not None: return self.focus
        return next((t for t in reversed(self.tasks) if t.page is not None and not t.page.is_closed()), None)

    @property
    def agent_page(self):
        t = self._focused(); return t.page if t else None

    @agent_page.setter
    def agent_page(self, v): pass

    @property
    def agent_service(self):
        t = self._focused(); return t.service if t else ''

    @agent_service.setter
    def agent_service(self, v): pass

    @property
    def takeover(self):
        p = self._live(); return p is not None and p in self.took_pages

    @takeover.setter
    def takeover(self, v):
        p = self._live()
        if p is None: return
        (self.took_pages.add if v else self.took_pages.discard)(p)

    def call(self, fn, *args, timeout=1800):
        self._ensure_thread(); box = {}; done = threading.Event(); self.q.put((fn, args, box, done))
        if not done.wait(timeout): raise TimeoutError('הדפדפן לא הגיב בזמן')
        if 'error' in box: raise box['error']
        return box.get('result')

    def cookies_for(self, url):
        """Cookies the user's own signed-in app browser holds for this one site (for a download they confirmed). Never other sites."""
        from urllib.parse import urlsplit
        host = urlsplit(url).hostname or ''
        site = '.'.join(host.split('.')[-2:])
        def get():
            ctx = self._context()
            return [c for c in ctx.cookies(['https://' + host + '/', 'https://www.' + site + '/', 'https://' + site + '/']) if str(c.get('domain', '')).lstrip('.').endswith(site)]
        return self.call(get, timeout=60)

    # ---- inside worker thread ----
    def _context(self, headless=None):
        if self.ctx:
            try:
                if self.browser is not None and not self.browser.is_connected(): raise RuntimeError('remote session ended')
                self.ctx.pages; return self.ctx
            except Exception: self._drop()
        bid = browser_backends.active()
        if bid != 'local': return self._connect_remote(bid)
        self.backend = 'local'
        from playwright.sync_api import sync_playwright
        shown = ensure_display()   # before the Playwright driver starts, so it inherits DISPLAY
        self.pw = self.pw or sync_playwright().start(); PROFILE.mkdir(parents=True, exist_ok=True)
        if headless is None: headless = not shown
        opts = dict(headless=headless, accept_downloads=True, viewport={'width': 1280, 'height': 860}, locale='he-IL',
                    ignore_default_args=['--enable-automation'], args=['--disable-blink-features=AutomationControlled', '--no-first-run', '--no-default-browser-check'])
        if not headless and os.getenv('DISPLAY'): opts['env'] = {**os.environ, 'DISPLAY': os.environ['DISPLAY']}
        proxy = os.getenv('MV_BROWSER_PROXY') or os.getenv('HTTPS_PROXY') or os.getenv('https_proxy')
        if proxy:
            bypass = ['localhost', '127.0.0.1', '::1'] + [h.strip() for h in (os.getenv('NO_PROXY') or os.getenv('no_proxy') or '').split(',') if h.strip() and '/' not in h]
            opts['proxy'] = {'server': proxy, 'bypass': ','.join(dict.fromkeys(bypass))}
        if os.getenv('MV_BROWSER_CHANNEL'): opts['channel'] = os.environ['MV_BROWSER_CHANNEL']  # e.g. "chrome" for the installed Google Chrome
        elif chromium_path(): opts['executable_path'] = chromium_path()
        self.ctx = self.pw.chromium.launch_persistent_context(str(PROFILE), **opts)
        try:   # headless Chromium announces itself as "HeadlessChrome"; present the normal Chrome user agent instead
            ua = self.ctx.pages[0].evaluate('navigator.userAgent') if self.ctx.pages else ''
            if 'Headless' in ua:
                self.ctx.close(); opts['user_agent'] = ua.replace('HeadlessChrome', 'Chrome')
                self.ctx = self.pw.chromium.launch_persistent_context(str(PROFILE), **opts)
        except Exception: pass
        self.ctx.on('page', self._on_new_page)
        return self.ctx

    # ---- hosted / remote browsers over the Chrome DevTools Protocol ----
    def _connect_remote(self, bid):
        from playwright.sync_api import sync_playwright
        self.pw = self.pw or sync_playwright().start()
        try:
            sess = browser_backends.start(bid)
        except Exception as e:
            self.backend_error = browser_backends.redact(e); raise RuntimeError(self.backend_error) from None
        try:
            self.browser = self.pw.chromium.connect_over_cdp(sess['ws'], timeout=45000)
        except Exception as e:
            browser_backends.release(sess); self.browser = None
            self.backend_error = 'החיבור לדפדפן המרוחק נכשל: ' + browser_backends.redact(str(e).splitlines()[0] if str(e) else e)[:200]
            raise RuntimeError(self.backend_error) from None
        self.remote = {**sess, 'started': time.time()}; self.backend = bid; self.native_live = sess.get('live') or ''; self.backend_error = ''
        self.ctx = self.browser.contexts[0] if self.browser.contexts else self.browser.new_context(viewport={'width': 1280, 'height': 860}, accept_downloads=True)
        self.ctx.on('page', self._on_new_page)
        return self.ctx

    def _drop(self):
        """Forget the current browser (and end a hosted session so it stops using quota)."""
        try:
            if self.browser is not None: self.browser.close()
            elif self.ctx is not None: self.ctx.close()
        except Exception: pass
        if self.remote: browser_backends.release(self.remote)
        self.ctx = None; self.browser = None; self.remote = None; self.native_live = ''
        self.live_pages = []; self.chooser = None; self.pending_dl = []

    def _native_live_url(self):
        """The provider's own live-view page (interactive), for embedding next to our stream."""
        if self.backend == 'browserless' and not self.native_live and self.ctx is not None:
            page = self._live() or (self.ctx.pages[0] if self.ctx.pages else None)
            if page is not None:
                try:
                    cdp = self.ctx.new_cdp_session(page)
                    self.native_live = cdp.send('Browserless.liveURL', {'timeout': browser_backends.TIMEOUT_MIN * 60_000}).get('liveURL', '')
                except Exception: pass
        return self.native_live

    def _backend_state(self):
        r = self.remote or {}
        return {'backend': self.backend if self.ctx is not None else browser_backends.active(), 'running': self.ctx is not None,
                'remote': bool(r), 'started': r.get('started'), 'expires': (r.get('started') or 0) + browser_backends.TIMEOUT_MIN * 60 if r.get('id') else None,
                'native_live': bool(self.native_live) or self.backend == 'browserless' and self.ctx is not None, 'error': self.backend_error}

    def _switch(self, bid):
        if self.agent_page is not None: raise RuntimeError('הסוכן עובד בדפדפן עכשיו — חכו שיסיים או קחו שליטה ועצרו אותו')
        url = ''
        try:
            p = self._live(); url = p.url if p is not None and p.url.startswith('https://') else ''
        except Exception: pass
        self._drop(); self.backend_error = ''
        if bid == 'none': return self._backend_state()
        self._context()
        if url:
            try: self._live_open(url, self.live_size['width'], self.live_size['height'])
            except Exception: pass
        return self._backend_state()

    # ---- live view: a real browser screen streamed to the phone / studio, with taps and typing sent back ----
    def _new_page(self, ctx):
        self._own_page = True
        try: return ctx.new_page()
        finally: self._own_page = False

    def _on_new_page(self, page):
        # any window opened from the live pane (window.open or target=_blank, with or without opener)
        if getattr(self, '_own_page', False) or page in self.live_pages or not self._live(): return
        self._on_popup(page)

    def _on_popup(self, page):
        if page in self.live_pages: return
        # sign-in popups (e.g. "Continue with Google") open as new windows: show them in the live pane while open
        try:
            page.set_viewport_size(self.live_size); self._route_guard(page); self._watch(page); self.live_pages.append(page)
        except Exception: pass

    def _route_guard(self, page):
        def route(r):
            from urllib.parse import urlsplit
            host = urlsplit(r.request.url).hostname or ''
            if r.request.url.startswith(('http:', 'https:', 'ws:', 'wss:')) and PRIVATE_HOST.match(host) and not ALLOW_PRIVATE_FOR_TESTS: return r.abort()
            if r.request.url.startswith(('file:', 'chrome:', 'view-source:')): return r.abort()
            return r.fallback()
        try: page.route('**/*', route)
        except Exception: pass

    def _live(self):
        self._pump()
        self.live_pages = [p for p in self.live_pages if not p.is_closed()]
        t = self._focused()
        if t is not None and not t.page.is_closed(): return t.page   # watch the agent work
        return self.live_pages[-1] if self.live_pages else None

    def _watch(self, page):
        # file pickers go to the phone/PC instead of a native dialog on the server; downloads are kept in the workspace
        try:
            page.on('filechooser', lambda fc: setattr(self, 'chooser', fc))
            page.on('download', lambda d: self.pending_dl.append(d))
        except Exception: pass

    def _save_downloads(self):
        while self.pending_dl:
            d = self.pending_dl.pop(0)
            try:
                DOWNLOADS.mkdir(parents=True, exist_ok=True)
                name = re.sub(r'[^\w.\- ]+', '_', d.suggested_filename or 'download')[:120] or 'download'
                dest = DOWNLOADS / name; n = 1
                while dest.exists(): dest = DOWNLOADS / f'{Path(name).stem}-{n}{Path(name).suffix}'; n += 1
                d.save_as(str(dest)); self.downloads.append({'name': dest.name, 'size': dest.stat().st_size, 'at': time.time()})
            except Exception as e: self.downloads.append({'name': '', 'error': str(e)[:160], 'at': time.time()})
        self.downloads = self.downloads[-30:]

    def _serve_live(self):
        """While the agent waits on a page, answer the live view (frames, state, user input when the user took control)."""
        live = (self._live_frame, self._live_grid, self._live_focus, self._live_state, self._live_input, self._live_take, self._live_accounts, self._live_upload, self._backend_state, self._native_live_url)
        later = []
        while True:
            try: job = self.q.get_nowait()
            except queue.Empty: break
            if job[0] not in live: later.append(job); continue
            fn, args, box, done = job
            try: box['result'] = fn(*args)
            except BaseException as e: box['error'] = e
            done.set()
        for job in later: self.q.put(job)

    def _gwait(self, page, ms):
        """Inside a sub-agent: give the worker back while this tab waits."""
        end = time.time() + ms / 1000
        while True:
            if page in self.took_pages: raise NeedUser('לקחתם שליטה בלשונית הזאת — הסוכן שלה עצר כאן. המשיכו ידנית, או בקשו ממנו שוב.')
            left = end - time.time()
            if left <= 0: return
            yield min(250, left * 1000)

    def _wait(self, page, ms):
        end = time.time() + ms / 1000
        while True:
            left = end - time.time()
            if self.takeover: raise NeedUser('לקחתם שליטה בדפדפן — הסוכן עצר כאן. המשיכו ידנית, או בקשו ממנו שוב.')
            if left <= 0: return
            page.wait_for_timeout(min(250, left * 1000)); self._serve_live()

    def _live_take(self, on):
        self.takeover = bool(on); return self._live_state()

    def _live_focus(self, i):
        tabs = [t for t in self.tasks if t.page is not None]
        self.focus = tabs[int(i)] if 0 <= int(i) < len(tabs) else None
        return self._live_state()

    def _live_grid(self, quality):
        """Split view: every sub-agent's tab side by side in one picture."""
        tabs = [t for t in self.tasks if t.page is not None and not t.page.is_closed()]
        if len(tabs) < 2: return self._live_frame(quality)
        from PIL import Image, ImageDraw
        import io
        n = len(tabs); cols = 2 if n <= 4 else 3; rows = (n + cols - 1) // cols; tw, th = 360, 640
        grid = Image.new('RGB', (cols * tw + (cols - 1) * 6, rows * th + (rows - 1) * 6), (12, 13, 26))
        for k, t in enumerate(tabs):
            try: shot = Image.open(io.BytesIO(t.page.screenshot(type='jpeg', quality=50, timeout=6000))).convert('RGB')
            except Exception: shot = Image.new('RGB', (tw, th), (30, 30, 50))
            shot.thumbnail((tw, th)); x, y = (k % cols) * (tw + 6), (k // cols) * (th + 6)
            grid.paste(shot, (x + (tw - shot.width) // 2, y + (th - shot.height) // 2))
            d = ImageDraw.Draw(grid); d.rectangle([x, y, x + tw - 1, y + 26], fill=(139, 92, 246) if t is self.focus else (40, 40, 70)); d.text((x + 8, y + 7), f'{k + 1} · {t.service}', fill=(255, 255, 255))
        buf = io.BytesIO(); grid.save(buf, 'JPEG', quality=int(quality)); return buf.getvalue()

    def _live_accounts(self):
        from . import provider_registry
        return {'states': provider_registry.states(self._context().cookies()), 'checked_at': time.time()}

    def _live_upload(self, name, data):
        if not self.chooser: raise RuntimeError('האתר לא ביקש קובץ כרגע')
        UPLOADS.mkdir(parents=True, exist_ok=True)
        dest = UPLOADS / (re.sub(r'[^\w.\- ]+', '_', str(name))[:120] or 'file'); dest.write_bytes(data)
        fc, self.chooser = self.chooser, None
        fc.set_files(str(dest)); return self._live_state()

    def _live_open(self, url, width, height):
        self.live_size = {'width': int(width), 'height': int(height)}
        ctx = self._context(); page = self._live()
        if page is None:
            page = self._new_page(ctx); self._route_guard(page); self._watch(page); self.live_pages = [page]
        else:
            for extra in self.live_pages[1:]:
                try: extra.close()
                except Exception: pass
            self.live_pages = [self.live_pages[0]]
        page.set_viewport_size(self.live_size)
        try: page.goto(url, wait_until='commit', timeout=45000)
        except Exception as e:
            if 'ERR_ABORTED' not in str(e) and 'Timeout' not in str(e): raise
        return self._live_state()

    def _live_state(self):
        page = self._live()
        if not page: return {'open': False}
        try: title = page.title()
        except Exception: title = ''
        self._save_downloads(); vp = page.viewport_size or self.live_size; agent = page is self.agent_page
        return {'open': True, 'url': page.url, 'title': title[:200], 'width': vp['width'], 'height': vp['height'], 'popup': len(self.live_pages) > 1 and not agent,
                'agent': agent, 'agent_service': self.agent_service if agent else '', 'takeover': self.takeover, 'chooser': bool(self.chooser),
                'downloads': [d for d in self.downloads if d.get('name')][-5:], 'backend': self.backend,
                'tabs': [{'i': k, 'service': t.service, 'url': (t.page.url if not t.page.is_closed() else ''), 'focused': t.page is page, 'took': t.page in self.took_pages}
                         for k, t in enumerate([t for t in self.tasks if t.page is not None])], 'queued': len(self.waiting), 'max_tabs': MAX_TABS}

    def _live_frame(self, quality):
        page = self._live()
        if not page: return None
        try: return page.screenshot(type='jpeg', quality=int(quality), timeout=8000, animations='allow', caret='initial')
        except Exception: return None

    def _live_input(self, ev):
        page = self._live()
        if not page: raise RuntimeError('הדפדפן החי לא פתוח')
        if page is self.agent_page and not self.takeover: raise RuntimeError('הסוכן עובד בדפדפן עכשיו — לחצו "✋ קח שליטה" כדי להפעיל אותו בעצמכם')
        t = ev.get('type')
        if t == 'click':
            page.mouse.click(float(ev['x']), float(ev['y']))
        elif t == 'scroll':
            page.mouse.move(float(ev.get('x', 10)), float(ev.get('y', 10))); page.mouse.wheel(0, max(-3000, min(3000, float(ev.get('dy', 0)))))
        elif t == 'type':
            text = str(ev.get('text', ''))[:2000]
            if text: page.keyboard.insert_text(text)
        elif t == 'key':
            key = str(ev.get('key', ''))
            if key not in ('Enter', 'Backspace', 'Tab', 'Escape', 'ArrowUp', 'ArrowDown', 'ArrowLeft', 'ArrowRight', 'Delete', 'Home', 'End', 'PageUp', 'PageDown'): raise ValueError('מקש לא נתמך')
            page.keyboard.press(key)
        elif t == 'back':
            if len(self.live_pages) > 1 and page is not self.agent_page: page.close()
            else: page.go_back(wait_until='commit', timeout=20000)
        elif t == 'reload': page.reload(wait_until='commit', timeout=30000)
        elif t == 'nav': return self._live_open(ev['url'], self.live_size['width'], self.live_size['height'])
        else: raise ValueError('פעולה לא נתמכת')
        cur = self._live()
        if cur: cur.wait_for_timeout(120)
        return self._live_state()

    def _open_login(self, service):
        s = connections.SERVICES[service]; ctx = self._context(); page = self._new_page(ctx); page.goto(s.get('login') or s['site'], wait_until='domcontentloaded', timeout=60000)
        try: page.bring_to_front()
        except Exception: pass
        connections.set_service(service, browser_opened=time.time())
        return {'opened': True, 'headless': not has_display(), 'url': page.url}

    def _check(self, service):
        s = connections.SERVICES[service]; ctx = self._context(); domain = s.get('domain', '')
        cookies = [c for c in ctx.cookies() if domain and domain in c.get('domain', '')]
        page = self._new_page(ctx)
        try:
            page.goto(s.get('create') or s['site'], wait_until='domcontentloaded', timeout=60000); page.wait_for_timeout(2500)
            snap = page.evaluate(SNAPSHOT_JS)
            logged_out = any(LOGGED_OUT.match((it['text'] or it['label']).strip()) for it in snap['items'])
        finally: page.close()
        connected = bool(cookies) and not logged_out
        connections.set_service(service, browser_connected=connected, browser_checked=time.time(), browser_cookies=len(cookies))
        return {'connected': connected, 'cookies': len(cookies), 'logged_out_button': logged_out}

    def _generate(self, service, prompt, out_path, kind, max_wait, use_llm, task=None):
        """A generator (one sub-agent in its own tab). Yields wait times; returns the saved result."""
        s = connections.SERVICES[service]; ctx = self._context(); page = self._new_page(ctx); log = []
        self._route_guard(page); self._watch(page)
        if task is not None: task.page = page
        self.took_pages.discard(page)
        try:
            page.goto(s.get('create') or s['site'], wait_until='domcontentloaded', timeout=60000); yield from self._gwait(page, 2500)
            before = {m['src'] for m in page.evaluate(SNAPSHOT_JS)['media']}
            try:
                yield from self._recipe(page, prompt, log)
            except NeedUser: raise
            except Exception as e:
                log.append(f'recipe: {str(e)[:120]}')
                from . import llm
                if not (use_llm and llm.available()): raise RuntimeError('המתכון הכללי לא הצליח באתר הזה, ואין מודל AI מחובר שיוביל את הדפדפן. ' + '; '.join(log[-3:]))
                return (yield from self._llm_loop(page, prompt, before, out_path, kind, max_wait, log, service))
            # the prompt was submitted once: only wait for the result, never resubmit
            return (yield from self._await_media(page, before, out_path, kind, max_wait, log))
        finally:
            took = page in self.took_pages
            if task is not None: task.page = None
            if took:   # the user is driving: hand the page to the live view instead of closing it
                self.took_pages.discard(page)
                try: page.set_viewport_size(self.live_size); self.live_pages.append(page)
                except Exception: pass
            else:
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
        log.append(f'filled #{box["i"]}'); yield from self._gwait(page, 600)
        snap = page.evaluate(SNAPSHOT_JS)
        buttons = [it for it in snap['items'] if it['tag'] in ('button', 'div', 'a') and not it['disabled'] and CREATE_WORDS.search((it['text'] or it['label']).strip()) and not FORBIDDEN.search(it['text'] + it['label'])]
        if not buttons: raise NotSubmitted('לא נמצא כפתור יצירה ודאי')   # nothing submitted yet -> safe to hand over
        page.evaluate(f'() => window.__mv[{buttons[0]["i"]}].click()'); log.append(f'clicked "{buttons[0]["text"] or buttons[0]["label"]}"')
        return True

    def _await_media(self, page, before, out_path, kind, max_wait, log):
        deadline = time.time() + max_wait; tags = {'video': ('video',), 'music': ('audio', 'video'), 'image': ('img',)}.get(kind, ('video', 'audio', 'img'))
        while time.time() < deadline:
            yield from self._gwait(page, 3000)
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
            # the AI call runs off the browser thread, so the other tabs keep working meanwhile
            fut = _POOL.submit(llm.complete_json, system, json.dumps({'prompt': prompt, 'already_submitted': submitted, 'page': snap, 'new_media': new}, ensure_ascii=False)[:60000], schema, max_tokens=4000)
            while not fut.done(): yield from self._gwait(page, 200)
            act = fut.result()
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
                yield from self._gwait(page, 5000); continue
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
                if submitted and CREATE_WORDS.search(it['text'] or it['label'] or ''): log.append('skip duplicate submit'); yield from self._gwait(page, 4000); continue
                el.click(); submitted = submitted or bool(CREATE_WORDS.search(it['text'] or it['label'] or ''))
            elif a == 'press_enter':
                el.press('Enter'); submitted = True
            yield from self._gwait(page, 1500)
        raise RuntimeError('הסוכן הגיע למספר הצעדים המרבי בלי תוצאה')

    def _close(self):
        self._drop(); return True

    # ---- public API (any thread) ----
    def connect(self, service): return self.call(self._open_login, service, timeout=120)
    def check(self, service): return self.call(self._check, service, timeout=120)
    def generate(self, service, prompt, out_path, kind='video', max_wait=900, use_llm=True):
        return self.call(self._generate, service, prompt, out_path, kind, max_wait, use_llm, timeout=max_wait + 300)
    def close(self): return self.call(self._close, timeout=30)
    def live_open(self, url, width=430, height=860):
        u = safe_url(url); width = max(320, min(1600, int(width))); height = max(400, min(1400, int(height)))
        return self.call(self._live_open, u, width, height, timeout=90)
    def live_state(self): return self.call(self._live_state, timeout=20) if self.ctx else {'open': False}
    def backend_state(self): return self.call(self._backend_state, timeout=20)
    def switch_backend(self, bid):
        if bid != 'none': browser_backends.select(bid)
        return self.call(self._switch, bid, timeout=120)
    def native_live_url(self): return self.call(self._native_live_url, timeout=40) if self.ctx else ''
    def live_frame(self, quality=62):
        if not self.ctx: return None
        with self.frame_lock: return self.call(self._live_frame, quality, timeout=20)
    def live_take(self, on): return self.call(self._live_take, on, timeout=20)
    def live_focus(self, i): return self.call(self._live_focus, i, timeout=20)
    def live_grid(self, quality=55):
        if not self.ctx: return None
        with self.frame_lock: return self.call(self._live_grid, quality, timeout=30)
    def live_accounts(self): return self.call(self._live_accounts, timeout=60)
    def live_upload(self, name, data):
        if len(data) > 50_000_000: raise ValueError('קובץ גדול מ-50MB')
        return self.call(self._live_upload, name, data, timeout=60)
    def live_input(self, ev):
        if ev.get('type') == 'nav': ev = {**ev, 'url': safe_url(ev.get('url'))}
        return self.call(self._live_input, ev, timeout=40)

    def status(self):
        st = connections.get().get('services', {})
        return {sid: {'connected': bool(v.get('browser_connected')), 'checked': v.get('browser_checked')} for sid, v in st.items()}

def safe_url(url):
    from urllib.parse import urlsplit
    url = str(url or '').strip()
    if url and '://' not in url: url = 'https://' + url
    u = urlsplit(url)
    if u.scheme != 'https' or not u.hostname or u.username or u.password or PRIVATE_HOST.match(u.hostname) or len(url) > 2048:
        raise ValueError('רק כתובת https ציבורית')
    return url

AGENT = BrowserAgent()

def installed():
    import importlib.util
    return importlib.util.find_spec('playwright') is not None
