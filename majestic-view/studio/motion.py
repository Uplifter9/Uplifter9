"""Majestic View motion graphics — modern, eased, code-rendered scene styles (no external credits).

Every style returns draw(t, dur) -> PIL RGB frame. Elements enter with easing, breathe while on screen
and exit in the last ~0.4s, so plain cuts between scenes still feel like transitions.
Text is shaped with raqm (Hebrew/Arabic RTL + mixed LTR) using the bundled Rubik font (SIL OFL).
Charts draw only values supplied in the scene — no invented statistics.
"""
import math, random, os, re
from functools import lru_cache
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont, ImageFilter, ImageOps, ImageChops

MOTION_STYLES = ('aurora', 'kinetic', 'infographic', 'listicle', 'quote', 'title', 'kenburns',
                 'lyrics', 'news', 'timeline', 'compare', 'countdown', 'illustration', 'process')
FONT_FILE = Path(__file__).with_name('fonts') / 'Rubik-Variable.ttf'
RTL = re.compile(r'[֐-ࣿיִ-﷿ﹰ-﻿]')

THEMES = {  # base gradient top, bottom, blob colours, accent, text
    'midnight': ((9, 10, 28), (22, 14, 48), [(124, 77, 255), (0, 200, 255), (255, 64, 170)], (110, 231, 255), (255, 255, 255)),
    'sunset':   ((30, 10, 30), (70, 20, 40), [(255, 120, 60), (255, 60, 120), (255, 190, 80)], (255, 210, 120), (255, 255, 255)),
    'ocean':    ((4, 18, 38), (6, 40, 66), [(0, 160, 255), (0, 255, 200), (60, 90, 255)], (90, 255, 220), (255, 255, 255)),
    'mint':     ((8, 28, 26), (12, 48, 40), [(60, 255, 170), (0, 200, 160), (180, 255, 120)], (170, 255, 210), (255, 255, 255)),
    'candy':    ((34, 12, 52), (60, 20, 80), [(255, 90, 200), (140, 90, 255), (90, 220, 255)], (255, 160, 230), (255, 255, 255)),
    'gold':     ((16, 12, 8), (40, 28, 14), [(255, 190, 70), (200, 120, 40), (255, 230, 150)], (255, 205, 100), (255, 250, 240)),
    'mono':     ((10, 10, 12), (28, 28, 34), [(120, 120, 140), (70, 70, 90), (200, 200, 220)], (235, 235, 245), (255, 255, 255)),
}

# ---------- easing ----------
def clamp(x, a=0.0, b=1.0): return a if x < a else b if x > b else x
def ease_out_cubic(x): x = clamp(x); return 1 - (1 - x) ** 3
def ease_in_out(x): x = clamp(x); return 0.5 - 0.5 * math.cos(math.pi * x)
def ease_out_back(x, s=1.70158): x = clamp(x); x -= 1; return 1 + x * x * ((s + 1) * x + s)
def ease_out_expo(x): x = clamp(x); return 1 if x >= 1 else 1 - 2 ** (-10 * x)
def window(t, start, length): return clamp((t - start) / max(length, 1e-6))

def life(t, dur, delay=0.0, enter=0.55, leave=0.4):
    """0→1 entrance from `delay`, 1→0 exit over the last `leave` seconds."""
    a = ease_out_cubic(window(t, delay, enter))
    b = 1 - ease_in_out(window(t, dur - leave, leave)) if dur > leave * 2 else 1
    return a * b

# ---------- fonts & text ----------
@lru_cache(maxsize=64)
def font(size, weight=700):
    size = max(10, int(size))
    if FONT_FILE.exists():
        f = ImageFont.truetype(str(FONT_FILE), size)
        try: f.set_variation_by_axes([weight])
        except Exception: pass
        return f
    from .visual import font as fallback
    return fallback(size, weight >= 600)

def is_rtl(text): return bool(RTL.search(text or ''))

def wrap(text, f, width):
    d = ImageDraw.Draw(Image.new('L', (1, 1))); out = []
    for para in str(text).split('\n'):
        line = ''
        for w in para.split():
            if line and d.textlength(line + ' ' + w, font=f) > width: out.append(line); line = w
            else: line = (line + ' ' + w).strip()
        out.append(line)
    return '\n'.join(x for x in out if x is not None)

@lru_cache(maxsize=512)
def text_img(text, size, weight, color, width, align='center', glow=0, spacing=1.15):
    """Cached RGBA sprite of wrapped text (optionally with soft glow)."""
    f = font(size, weight); body = wrap(text, f, width) if width else text
    d = ImageDraw.Draw(Image.new('L', (1, 1)))
    box = d.multiline_textbbox((0, 0), body or ' ', font=f, spacing=int(size * (spacing - 1)), align=align)
    pad = int(size * 0.35) + glow * 3
    box = [math.floor(box[0]), math.floor(box[1]), math.ceil(box[2]), math.ceil(box[3])]
    W, H = int(box[2] - box[0] + pad * 2), int(box[3] - box[1] + pad * 2)
    single = '\n' not in body
    if single:  # fixed ascent/descent box -> words share a baseline in kinetic layouts
        asc, desc = f.getmetrics(); lb = d.textbbox((0, 0), body or ' ', font=f, anchor='la')
        box = [math.floor(lb[0]), 0, math.ceil(lb[2]), asc + desc]; W, H = int(box[2] - box[0] + pad * 2), int(asc + desc + pad * 2)
    im = Image.new('RGBA', (max(2, W), max(2, H)), (0, 0, 0, 0)); q = ImageDraw.Draw(im)
    if single: q.text((pad - box[0], pad), body, font=f, fill=color + (255,), anchor='la')
    else: q.multiline_text((pad - box[0], pad - box[1]), body, font=f, fill=color + (255,), spacing=int(size * (spacing - 1)), align=align)
    if glow:
        g = Image.new('RGBA', im.size, color + (0,)); g.putalpha(im.getchannel('A').filter(ImageFilter.GaussianBlur(glow)))
        im = Image.alpha_composite(g, im)
    return im

def paste(canvas, sprite, x, y, alpha=1.0, scale=1.0, anchor='mm'):
    """Composite sprite at (x,y) with anchor (l/m/r + t/m/b), alpha and scale."""
    if alpha <= 0.003 or sprite is None: return
    if abs(scale - 1) > 0.005:
        sw, sh = max(1, int(sprite.width * scale)), max(1, int(sprite.height * scale))
        sprite = sprite.resize((sw, sh), Image.BILINEAR)
    if alpha < 0.999:
        a = sprite.getchannel('A').point(lambda v: int(v * alpha)); sprite = sprite.copy(); sprite.putalpha(a)
    ax = {'l': 0, 'm': sprite.width / 2, 'r': sprite.width}[anchor[0]]
    ay = {'t': 0, 'm': sprite.height / 2, 'b': sprite.height}[anchor[1]]
    canvas.alpha_composite(sprite, (int(x - ax), int(y - ay))) if 0 <= int(x - ax) and 0 <= int(y - ay) and int(x - ax) + sprite.width <= canvas.width and int(y - ay) + sprite.height <= canvas.height else _safe_composite(canvas, sprite, int(x - ax), int(y - ay))

def _safe_composite(canvas, sprite, x, y):
    layer = Image.new('RGBA', canvas.size, (0, 0, 0, 0)); layer.paste(sprite, (x, y)); canvas.alpha_composite(layer)

def glass(w, h, radius, fill=(255, 255, 255, 26), outline=(255, 255, 255, 60)):
    im = Image.new('RGBA', (max(2, int(w)), max(2, int(h))), (0, 0, 0, 0)); q = ImageDraw.Draw(im)
    q.rounded_rectangle((0, 0, im.width - 1, im.height - 1), radius=int(radius), fill=fill, outline=outline, width=max(1, int(min(w, h) / 160)))
    return im

def hexrgb(v, default):
    if isinstance(v, str) and re.fullmatch(r'#?[0-9a-fA-F]{6}', v): v = v.lstrip('#'); return tuple(int(v[i:i + 2], 16) for i in (0, 2, 4))
    return default

# ---------- backgrounds ----------
class Background:
    """Animated aurora: pre-blurred colour blobs drifting over a gradient, plus film grain and grid."""
    def __init__(self, w, h, theme, seed, still=None, grid=True):
        self.w, self.h = w, h; rng = random.Random(seed); top, bottom, blobs = theme[0], theme[1], theme[2]
        base = Image.linear_gradient('L').resize((w, h)); self.base = Image.composite(Image.new('RGB', (w, h), bottom), Image.new('RGB', (w, h), top), base).convert('RGBA')
        self.image = None
        if still:
            img = Image.open(still).convert('RGB'); self.image = ImageOps.fit(img, (int(w * 1.18), int(h * 1.18)))
        z = min(w, h); self.blobs = []
        for i, c in enumerate(blobs):
            r = int(z * rng.uniform(0.42, 0.62)); im = Image.new('RGBA', (r * 2, r * 2), (0, 0, 0, 0)); ImageDraw.Draw(im).ellipse((r * .25, r * .25, r * 1.75, r * 1.75), fill=c + (150,))
            im = im.filter(ImageFilter.GaussianBlur(r * 0.32))
            self.blobs.append((im, rng.uniform(0.15, 0.85), rng.uniform(0.15, 0.85), rng.uniform(0.06, 0.16), rng.uniform(0, math.tau), rng.uniform(0.12, 0.26)))
        noise = Image.effect_noise((w, h), 26).point(lambda v: 128 + (v - 128) // 3)
        self.grain = Image.merge('RGBA', (noise, noise, noise, Image.new('L', (w, h), 14)))
        self.grid = None
        if grid:
            g = Image.new('RGBA', (w, h), (0, 0, 0, 0)); q = ImageDraw.Draw(g); step = max(24, z // 9)
            for x in range(0, w, step): q.line((x, 0, x, h), fill=(255, 255, 255, 9))
            for y in range(0, h, step): q.line((0, y, w, y), fill=(255, 255, 255, 9))
            self.grid = g
        vig = Image.radial_gradient('L').resize((w, h)).point(lambda v: int(clamp((v - 90) / 165) * 170))
        self.vignette = Image.merge('RGBA', (Image.new('L', (w, h), 0),) * 3 + (vig,))

    def frame(self, t, dur, zoom=0.0, darken=0):
        if self.image is not None:
            u = ease_in_out(t / max(dur, .01)); k = 1 + zoom * u
            iw, ih = self.image.size; cw, ch = int(self.w * 1.18 / k), int(self.h * 1.18 / k)
            left = int((iw - cw) * (0.3 + 0.4 * u)); top = int((ih - ch) * 0.5)
            canvas = self.image.crop((left, top, left + cw, top + ch)).resize((self.w, self.h), Image.BILINEAR).convert('RGBA')
            if darken: canvas.alpha_composite(Image.new('RGBA', canvas.size, (0, 0, 0, darken)))
        else:
            canvas = self.base.copy()
            for im, bx, by, amp, ph, sp in self.blobs:
                x = (bx + amp * math.sin(t * sp * 2 + ph)) * self.w - im.width / 2
                y = (by + amp * math.cos(t * sp * 1.6 + ph * 1.3)) * self.h - im.height / 2
                _safe_composite(canvas, im, int(x), int(y))
            if self.grid: canvas.alpha_composite(self.grid)
        canvas.alpha_composite(self.vignette); canvas.alpha_composite(self.grain)
        return canvas

# ---------- particles ----------
def particles(canvas, t, seed, n, color, energy=0.0):
    rng = random.Random(seed); q = ImageDraw.Draw(canvas); w, h = canvas.size
    for i in range(n):
        x0, y0, sp, sz = rng.random(), rng.random(), rng.uniform(.01, .05), rng.uniform(.8, 2.6)
        x = (x0 + math.sin(t * .3 + i) * .02) * w; y = ((y0 - t * sp) % 1) * h; r = sz * (1 + energy) * min(w, h) / 600
        a = int(90 + 120 * (0.5 + 0.5 * math.sin(t * 2 + i)))
        q.ellipse((x - r, y - r, x + r, y + r), fill=color + (a,))

# ---------- shared chrome ----------
def chrome(canvas, s, p, t, dur, accent, z):
    w, h = canvas.size; a = life(t, dur, 0.1, 0.6)
    brand = str(s.get('eyebrow', p.get('brand', 'MAJESTIC VIEW')))
    if brand:
        rtl = is_rtl(brand); spr = text_img(brand, z * .026, 600, accent, 0)
        paste(canvas, spr, w * (0.95 if rtl else 0.05), h * .06, a * .9, anchor='rm' if rtl else 'lm')
    q = ImageDraw.Draw(canvas)  # progress bar
    u = clamp(t / max(dur, .01)); y = h * .965; x0, x1 = w * .05, w * .95
    q.rounded_rectangle((x0, y, x1, y + max(2, h * .004)), radius=3, fill=(255, 255, 255, 30))
    if is_rtl(s.get('title', '')): q.rounded_rectangle((x1 - (x1 - x0) * u, y, x1, y + max(2, h * .004)), radius=3, fill=accent + (220,))
    else: q.rounded_rectangle((x0, y, x0 + (x1 - x0) * u, y + max(2, h * .004)), radius=3, fill=accent + (220,))

def title_block(canvas, text, y, z, w, t, dur, delay=0.15, size=.075, color=(255, 255, 255), weight=800, slide=.04, glow=0):
    if not text: return 0
    spr = text_img(text, z * size, weight, color, int(w * .86), glow=glow); a = life(t, dur, delay, .7)
    dy = (1 - ease_out_cubic(window(t, delay, .8))) * z * slide
    paste(canvas, spr, w / 2, y + dy, a, scale=0.94 + 0.06 * ease_out_back(window(t, delay, .7)), anchor='mt')
    return spr.height

# ---------- styles ----------
def make(style, s, p, w, h, still=None, energy=None):
    theme = THEMES.get(s.get('theme', p.get('theme', 'midnight')), THEMES['midnight'])
    accent = hexrgb(s.get('accent'), theme[3]); seed = int(s.get('seed', 42)); z = min(w, h)
    title = str(s.get('title', '') or ''); subtitle = str(s.get('subtitle', '') or ''); narration = str(s.get('narration', '') or '')
    bg = Background(w, h, theme, seed, still if style in ('kenburns', 'news', 'quote', 'title', 'aurora', 'lyrics') else None)
    zoom = 0.16 if style == 'kenburns' else 0.06
    darken = 120 if still else 0
    E = (lambda t: clamp(energy(t))) if energy else (lambda t: 0.0)

    def finish(canvas, t, dur):
        chrome(canvas, s, p, t, dur, accent, z)
        if s.get('credit') and still:
            cr = text_img('צילום: ' + str(s['credit'])[:110], z * .019, 400, (235, 238, 250), 0); paste(canvas, cr, w * .035, h * .935, .8, anchor='lb')
        return canvas.convert('RGB')

    if style == 'aurora' or style == 'kenburns':
        def draw(t, dur):
            c = bg.frame(t, dur, zoom, darken); particles(c, t, seed, 40, accent, E(t))
            if style == 'kenburns' and still:
                a = life(t, dur, .35, .7); card_w = w * .84
                spr = text_img(title, z * .058, 800, (255, 255, 255), int(card_w * .9)); sub = text_img(subtitle, z * .032, 400, (225, 230, 245), int(card_w * .9)) if subtitle else None
                ch = spr.height + (sub.height if sub else 0) + z * .05; g = glass(card_w, ch, z * .03, (12, 14, 28, 150))
                y = h * .9 - ch + (1 - ease_out_cubic(window(t, .35, .8))) * z * .08
                paste(c, g, w / 2, y, a, anchor='mt'); paste(c, spr, w / 2, y + z * .02, a, anchor='mt')
                if sub: paste(c, sub, w / 2, y + z * .02 + spr.height * .92, a, anchor='mt')
            else:
                th = title_block(c, title, h * (.3 if subtitle else .38), z, w, t, dur, glow=int(z * .01))
                if subtitle:
                    spr = text_img(subtitle, z * .036, 400, (220, 228, 245), int(w * .78)); paste(c, spr, w / 2, h * .3 + th + z * .02, life(t, dur, .45, .7), anchor='mt')
                q = ImageDraw.Draw(c); lw = w * .18 * ease_out_expo(window(t, .3, .9)) * life(t, dur, 0, .01)
                q.rounded_rectangle((w / 2 - lw / 2, h * .27, w / 2 + lw / 2, h * .27 + max(3, z * .006)), radius=4, fill=accent + (230,))
            return finish(c, t, dur)
        return draw

    if style == 'illustration':
        from .illustrate import Illustration
        ill = Illustration(w, h, ' '.join([title, subtitle, narration, str(s.get('scene_hint', ''))]), seed, s.get('scene_kind'), s.get('time_of_day'))
        def draw(t, dur):
            c = ill.frame(t, dur); c.alpha_composite(bg.vignette)
            if title:
                spr = text_img(title, z * .062, 800, (255, 255, 255), int(w * .8)); sub = text_img(subtitle, z * .032, 400, (235, 238, 250), int(w * .78)) if subtitle else None
                ch = spr.height + (sub.height if sub else 0) + z * .03; card = glass(min(w * .9, max(spr.width, sub.width if sub else 0) + z * .08), ch, z * .03, (10, 12, 28, 120), (255, 255, 255, 50))
                y = h * .07 + (1 - ease_out_cubic(window(t, .3, .8))) * -z * .06; a = life(t, dur, .3)
                paste(c, card, w / 2, y, a, anchor='mt'); paste(c, spr, w / 2, y + z * .012, a, anchor='mt')
                if sub: paste(c, sub, w / 2, y + z * .012 + spr.height * .9, a, anchor='mt')
            return finish(c, t, dur)
        return draw

    if style == 'process':
        steps = [str(x) for x in s.get('items', [])][:6] or [x.strip() for x in re.split(r'[,،;→>]|\s(?:ואז|אחר כך|then)\s', narration) if x.strip()][:6] or [title]
        def draw(t, dur):
            c = bg.frame(t, dur, .04, darken); q = ImageDraw.Draw(c); rtl = is_rtl(title + ''.join(steps))
            title_block(c, title, h * .1, z, w, t, dur, size=.058)
            n = len(steps); vertical = h > w * 1.1; per = max(.35, (dur - 1.2) / max(1, n))
            for i, st in enumerate(steps):
                k = ease_out_back(window(t, .5 + i * per, .5)); a = clamp(window(t, .45 + i * per, .3)) * life(t, dur, 0, .01)
                if vertical: x, y = w / 2, h * (.3 + .6 * (i + .5) / n)
                else:
                    f = (i + .5) / n; x = w * (.92 - .84 * f) if rtl else w * (.08 + .84 * f); y = h * .55
                r = z * .055 * (.6 + .4 * k)
                if i < n - 1:
                    if vertical: x2, y2 = w / 2, h * (.3 + .6 * (i + 1.5) / n)
                    else:
                        f2 = (i + 1.5) / n; x2 = w * (.92 - .84 * f2) if rtl else w * (.08 + .84 * f2); y2 = y
                    pr = ease_in_out(window(t, .8 + i * per, per * .8))
                    if pr > 0: q.line((x, y, x + (x2 - x) * pr, y + (y2 - y) * pr), fill=accent + (200,), width=max(3, int(z * .006)))
                if a > 0:
                    q.ellipse((x - r, y - r, x + r, y + r), fill=accent + (int(235 * a),), outline=(255, 255, 255, int(200 * a)), width=2)
                    paste(c, text_img(str(i + 1), z * .05, 900, (14, 16, 32), 0), x, y, a)
                    lab = text_img(st, z * .038, 600, (240, 244, 255), int(w * (.7 if vertical else .9 / n)))
                    if vertical: paste(c, lab, x + (-r - z * .03 if rtl else r + z * .03), y, a, anchor='rm' if rtl else 'lm')
                    else: paste(c, lab, x, y + r + z * .03, a, anchor='mt')
            return finish(c, t, dur)
        return draw

    if style == 'title':
        def draw(t, dur):
            c = bg.frame(t, dur, .05, darken); q = ImageDraw.Draw(c); cx, cy = w / 2, h * .46
            for k in range(3):  # expanding rings
                u = ease_out_expo(window(t, .05 + k * .12, 1.2)); r = z * (.18 + .12 * k) * u
                q.ellipse((cx - r, cy - r, cx + r, cy + r), outline=accent + (int(160 * (1 - k * .25) * life(t, dur, 0, .01)),), width=max(2, int(z * .004)))
            spr = text_img(title, z * .1, 900, (255, 255, 255), int(w * .86), glow=int(z * .012))
            reveal = ease_out_cubic(window(t, .25, .9)); a = life(t, dur, .2, .5)
            if reveal < 1:  # wipe mask from centre
                m = Image.new('L', spr.size, 0); ImageDraw.Draw(m).rectangle((spr.width / 2 * (1 - reveal), 0, spr.width / 2 * (1 + reveal), spr.height), fill=255)
                spr = spr.copy(); spr.putalpha(ImageChops.multiply(spr.getchannel('A'), m))
            paste(c, spr, cx, cy, a, scale=1.08 - .08 * ease_out_cubic(window(t, .2, 1.4)))
            if subtitle:
                sub = text_img(subtitle, z * .038, 400, (225, 230, 248), int(w * .8)); paste(c, sub, cx, cy + spr.height * .55 + z * .03, life(t, dur, .8, .6), anchor='mt')
            particles(c, t, seed, 60, accent, E(t))
            return finish(c, t, dur)
        return draw

    if style == 'kinetic':
        words_src = s.get('_words') or []
        text = narration or title
        words = [x['text'] for x in words_src] if words_src else text.split()
        dur_hint = float(s.get('duration_seconds', 6))
        times = [(x['start'], x['end']) for x in words_src] if words_src else [(i * (dur_hint - .6) / max(1, len(words)) + .2, (i + 1) * (dur_hint - .6) / max(1, len(words)) + .2) for i in range(len(words))]
        groups, g = [], []  # phrases of ≤4 words
        for i, wd in enumerate(words):
            g.append(i)
            if len(g) >= 4 or wd.endswith(('.', ',', '!', '?', ':', ';')): groups.append(g); g = []
        if g: groups.append(g)
        rtl = is_rtl(text); size = z * (.105 if w >= h else .085)
        def draw(t, dur):
            c = bg.frame(t, dur, .05, darken); particles(c, t, seed, 30, accent, E(t))
            cur = 0
            for gi, grp in enumerate(groups):
                if times[grp[0]][0] - .05 <= t: cur = gi
            grp = groups[cur] if groups else []
            sprites = [text_img(words[i], size, 900 if times[i][0] <= t < times[i][1] + .25 else 700, accent if times[i][0] <= t < times[i][1] else (255, 255, 255), 0) for i in grp]
            pad = int(size * .35) * 2; space = size * .3
            total = sum(sp.width - pad for sp in sprites) + space * max(0, len(sprites) - 1)
            scale = min(1.0, w * .9 / max(1, total)); x = (w + total * scale) / 2 if rtl else (w - total * scale) / 2
            for i, sp in zip(grp, sprites):
                k = ease_out_back(window(t, times[i][0] - .08, .35)); a = clamp(window(t, times[i][0] - .1, .2)) * life(t, dur, 0, .01)
                ww = (sp.width - pad) * scale; cx = x - ww / 2 if rtl else x + ww / 2
                paste(c, sp, cx, h * .5 + (1 - k) * z * .06, a, scale=scale * (0.6 + 0.4 * k))
                x = x - ww - space * scale if rtl else x + ww + space * scale
            if title and narration:
                paste(c, text_img(title, z * .036, 600, (210, 220, 240), int(w * .8)), w / 2, h * .2, life(t, dur, .1, .5), anchor='mt')
            return finish(c, t, dur)
        return draw

    if style == 'infographic':
        values = [float(v) for v in s.get('values', []) if isinstance(v, (int, float))][:12]
        labels = [str(x) for x in s.get('labels', [])][:12]; unit = str(s.get('unit', '')); chart = s.get('chart', 'bar' if len(values) > 1 else 'counter')
        def draw(t, dur):
            c = bg.frame(t, dur, .04, darken); q = ImageDraw.Draw(c)
            title_block(c, title, h * .1, z, w, t, dur, size=.06)
            if not values:
                paste(c, text_img(subtitle or narration or ' ', z * .045, 500, (230, 235, 250), int(w * .8)), w / 2, h * .5, life(t, dur, .3), anchor='mm')
                return finish(c, t, dur)
            mx = max(max(values), 1e-9)
            if chart == 'counter':
                v = values[0] * ease_out_expo(window(t, .3, 1.6)); txt = (f'{v:,.0f}' if abs(values[0]) >= 10 or float(values[0]).is_integer() else f'{v:.1f}') + unit
                paste(c, text_img(txt, z * .2, 900, accent, 0, glow=int(z * .015)), w / 2, h * .5, life(t, dur, .2), scale=.9 + .1 * ease_out_back(window(t, .2, .6)))
                if labels: paste(c, text_img(labels[0], z * .042, 500, (225, 230, 248), int(w * .8)), w / 2, h * .66, life(t, dur, .6), anchor='mt')
            elif chart == 'donut':
                cx, cy, r = w / 2, h * .54, z * .22; tot = sum(max(0, v) for v in values) or 1; ang = -90; prog = ease_out_cubic(window(t, .3, 1.6))
                cols = [accent] + [tuple(int(a * .55 + b * .45) for a, b in zip(accent, col)) for col in THEMES['candy'][2] + THEMES['ocean'][2]]
                for i, v in enumerate(values):
                    sweep = 360 * max(0, v) / tot * prog
                    q.arc((cx - r, cy - r, cx + r, cy + r), ang, ang + sweep, fill=cols[i % len(cols)] + (235,), width=int(z * .06)); ang += 360 * max(0, v) / tot * prog
                paste(c, text_img(f'{values[0] / tot * 100:.0f}%', z * .08, 900, (255, 255, 255), 0), cx, cy, life(t, dur, .8))
                if labels: paste(c, text_img(' · '.join(labels[:4]), z * .032, 500, (220, 228, 245), int(w * .88)), w / 2, cy + r + z * .07, life(t, dur, 1.0), anchor='mt')
            else:
                n = len(values); area_w = w * .8; bw = area_w / n; floor = h * .8; top = h * .32; rtl = is_rtl(title + ''.join(labels))
                for i, v in enumerate(values):
                    k = ease_out_cubic(window(t, .3 + i * .12, .9)); bh = (floor - top) * max(0, v) / mx * k
                    idx = n - 1 - i if rtl else i; x = w * .1 + idx * bw + bw * .14
                    q.rounded_rectangle((x, floor - bh, x + bw * .72, floor), radius=int(bw * .12), fill=accent + (int(150 + 100 * k),))
                    if k > .05:
                        val = v * k; txt = (f'{val:,.0f}' if abs(v) >= 10 or float(v).is_integer() else f'{val:.1f}') + unit
                        paste(c, text_img(txt, z * .03, 700, (255, 255, 255), 0), x + bw * .36, floor - bh - z * .01, clamp(k * 2) * life(t, dur, 0, .01), anchor='mb')
                    if i < len(labels): paste(c, text_img(labels[i], z * .026, 500, (210, 218, 238), int(bw * .95)), x + bw * .36, floor + z * .015, life(t, dur, .4 + i * .1), anchor='mt')
            return finish(c, t, dur)
        return draw

    if style == 'listicle':
        number = str(s.get('number', '')); items = [str(x) for x in s.get('items', [])][:6]
        def draw(t, dur):
            c = bg.frame(t, dur, .05, darken); rtl = is_rtl(title + narration + ''.join(items)); q = ImageDraw.Draw(c)
            vertical = h > w
            if number:
                k = ease_out_back(window(t, .1, .6)); bx = w * (.5 if vertical else (.78 if rtl else .22)); by = h * (.24 if vertical else .5); r = z * .14 * k
                q.ellipse((bx - r, by - r, bx + r, by + r), fill=accent + (235,))
                paste(c, text_img(number, z * .14, 900, (16, 16, 32), 0), bx, by, life(t, dur, .2, .3))
            tx = w * (.5 if vertical else (.42 if rtl else .58)); maxw = int(w * (.84 if vertical else .5)); ty = h * (.42 if vertical else .3)
            spr = text_img(title, z * .07, 800, (255, 255, 255), maxw, align='right' if rtl else 'left')
            dx = (1 - ease_out_cubic(window(t, .3, .7))) * z * .08 * (-1 if rtl else 1)
            paste(c, spr, tx + dx, ty, life(t, dur, .3), anchor='mt')
            y = ty + spr.height + z * .02
            body = subtitle or (narration if not items else '')
            if body:
                b = text_img(body, z * .042, 400, (220, 228, 245), maxw, align='right' if rtl else 'left'); paste(c, b, tx, y, life(t, dur, .55), anchor='mt'); y += b.height
            for i, it in enumerate(items):
                b = text_img('• ' + it, z * .044, 500, (235, 240, 255), maxw, align='right' if rtl else 'left')
                paste(c, b, tx + (1 - ease_out_cubic(window(t, .6 + i * .18, .5))) * z * .05 * (-1 if rtl else 1), y, life(t, dur, .6 + i * .18), anchor='mt'); y += b.height * .9
            return finish(c, t, dur)
        return draw

    if style == 'quote':
        text = narration or title; author = str(s.get('author', subtitle))
        def draw(t, dur):
            c = bg.frame(t, dur, .05, darken); rtl = is_rtl(text)
            paste(c, text_img('”' if rtl else '“', z * .35, 900, accent, 0), w * (.82 if rtl else .18), h * .28, life(t, dur, 0, .5) * .8, scale=.8 + .2 * ease_out_back(window(t, 0, .6)))
            n = int(len(text) * clamp((t - .3) / max(.5, min(dur * .6, len(text) * .045))))  # typewriter
            shown = text[:n]
            if shown.strip():
                full = text_img(text, z * .055, 600, (255, 255, 255), int(w * .78)); part = text_img(shown, z * .055, 600, (255, 255, 255), int(w * .78))
                paste(c, part, w / 2, h * .5 - full.height / 2, life(t, dur, .2, .2), anchor='mt')
            if author: paste(c, text_img('— ' + author, z * .034, 500, accent, int(w * .7)), w / 2, h * .78, life(t, dur, min(dur * .65, 2.5)), anchor='mt')
            return finish(c, t, dur)
        return draw

    if style == 'lyrics':
        line = narration or title
        def draw(t, dur):
            e = E(t); c = bg.frame(t, dur, .04, darken); particles(c, t, seed, 70, accent, e * 2)
            q = ImageDraw.Draw(c); cx, cy = w / 2, h * .5
            for k in range(36):
                a = k * math.tau / 36 + t * .3; r0 = z * .3; r1 = r0 + z * (.03 + .09 * e) * (0.5 + 0.5 * math.sin(k * 1.7 + t * 5))
                q.line((cx + math.cos(a) * r0, cy + math.sin(a) * r0, cx + math.cos(a) * r1, cy + math.sin(a) * r1), fill=accent + (150,), width=max(2, int(z * .004)))
            spr = text_img(line, z * .075, 800, (255, 255, 255), int(w * .84), glow=int(z * .014))
            paste(c, spr, cx, cy + (1 - ease_out_cubic(window(t, .05, .5))) * z * .04, life(t, dur, .05, .4, .3), scale=1 + .03 * e)
            if subtitle: paste(c, text_img(subtitle, z * .032, 500, accent, int(w * .8)), cx, h * .82, life(t, dur, .4), anchor='mt')
            return finish(c, t, dur)
        return draw

    if style == 'news':
        ticker = subtitle or narration
        def draw(t, dur):
            c = bg.frame(t, dur, .08, darken or 60); q = ImageDraw.Draw(c); rtl = is_rtl(title + ticker)
            k = ease_out_expo(window(t, .15, .7)) * life(t, dur, 0, .01); bar_h = z * .12; y = h * .72
            bw = w * .9 * k; x0 = w * .95 - bw if rtl else w * .05
            q.rounded_rectangle((x0, y, x0 + bw, y + bar_h), radius=int(z * .015), fill=(255, 255, 255, 235))
            tag = str(s.get('tag', 'חדשות' if rtl else 'NEWS')); ts = text_img(tag, z * .032, 800, (255, 255, 255), 0)
            tx = w * .95 - ts.width - z * .02 if rtl else w * .05; q.rounded_rectangle((tx, y - ts.height * .9, tx + ts.width + z * .02, y), radius=int(z * .01), fill=accent + (240,))
            paste(c, ts, tx + (ts.width + z * .02) / 2, y - ts.height * .45, k)
            paste(c, text_img(title, z * .05, 800, (14, 16, 30), int(w * .84)), w * (.93 if rtl else .07), y + bar_h / 2, life(t, dur, .4, .4), anchor='rm' if rtl else 'lm')
            if ticker:
                band_y = h * .9; q.rectangle((0, band_y, w, band_y + z * .06), fill=(10, 12, 24, 220))
                spr = text_img(ticker + '   •   ', z * .032, 500, (230, 235, 250), 0); speed = z * .12
                off = (t * speed) % spr.width; xs = [w + off - spr.width * (i + 1) for i in range(int(w / spr.width) + 3)] if rtl else [-off + spr.width * i for i in range(int(w / spr.width) + 3)]
                for xx in xs: paste(c, spr, xx, band_y + z * .03, life(t, dur, .5, .3), anchor='lm')
            return finish(c, t, dur)
        return draw

    if style == 'timeline':
        items = [str(x) for x in s.get('items', [])][:8] or [x for x in re.split(r'[,;\n]', subtitle) if x.strip()][:8]
        def draw(t, dur):
            c = bg.frame(t, dur, .04, darken); q = ImageDraw.Draw(c); rtl = is_rtl(title + ''.join(items))
            title_block(c, title, h * .12, z, w, t, dur, size=.06)
            n = max(1, len(items)); y = h * .55; x0, x1 = w * .08, w * .92
            prog = ease_in_out(window(t, .3, max(1.0, dur * .7)))
            q.line((x0, y, x1, y), fill=(255, 255, 255, 50), width=max(2, int(z * .004)))
            if rtl: q.line((x1 - (x1 - x0) * prog, y, x1, y), fill=accent + (230,), width=max(3, int(z * .006)))
            else: q.line((x0, y, x0 + (x1 - x0) * prog, y), fill=accent + (230,), width=max(3, int(z * .006)))
            for i, it in enumerate(items):
                f = (i + .5) / n; x = x1 - (x1 - x0) * f if rtl else x0 + (x1 - x0) * f
                k = ease_out_back(window(t, .3 + prog * 0 + f * max(1.0, dur * .7) * .9, .5)); r = z * .022 * k
                q.ellipse((x - r, y - r, x + r, y + r), fill=accent + (255,), outline=(255, 255, 255, 200), width=2)
                spr = text_img(it, z * .03, 600, (240, 244, 255), int((x1 - x0) / n * .95)); up = i % 2 == 0
                paste(c, spr, x, y - z * .05 if up else y + z * .05, clamp(k), anchor='mb' if up else 'mt')
            return finish(c, t, dur)
        return draw

    if style == 'compare':
        left = [str(x) for x in s.get('left', [])][:5]; right = [str(x) for x in s.get('right', [])][:5]
        lt, rt = str(s.get('left_title', 'A')), str(s.get('right_title', 'B'))
        def draw(t, dur):
            c = bg.frame(t, dur, .04, darken); title_block(c, title, h * .08, z, w, t, dur, size=.055)
            vertical = h > w; cw = w * (.84 if vertical else .4); chh = h * (.32 if vertical else .6)
            spots = [(w / 2, h * .25), (w / 2, h * .62)] if vertical else [(w * .27, h * .26), (w * .73, h * .26)]
            if is_rtl(title + lt + rt) and not vertical: spots = spots[::-1]
            for j, (hd, rows, (cx, cy)) in enumerate(((lt, left, spots[0]), (rt, right, spots[1]))):
                k = ease_out_cubic(window(t, .25 + j * .2, .7)); a = life(t, dur, .25 + j * .2)
                dx = (1 - k) * z * .1 * (-1 if j == 0 else 1)
                paste(c, glass(cw, chh, z * .03), cx + dx, cy, a, anchor='mt')
                paste(c, text_img(hd, z * .05, 800, accent, int(cw * .9)), cx + dx, cy + z * .03, a, anchor='mt')
                yy = cy + z * .11
                for i, r_ in enumerate(rows):
                    spr = text_img(r_, z * .042, 500, (235, 240, 255), int(cw * .88)); paste(c, spr, cx + dx, yy, life(t, dur, .6 + j * .2 + i * .12), anchor='mt'); yy += spr.height * .95
            return finish(c, t, dur)
        return draw

    if style == 'countdown':
        start = int(s.get('number', 3) or 3)
        def draw(t, dur):
            c = bg.frame(t, dur, .04, darken); q = ImageDraw.Draw(c); per = max(.4, (dur - .3) / max(1, start)); i = min(start - 1, int(t / per)); local = (t - i * per) / per
            cx, cy, r = w / 2, h * .5, z * .26
            q.arc((cx - r, cy - r, cx + r, cy + r), -90, -90 + 360 * (1 - local), fill=accent + (230,), width=max(4, int(z * .02)))
            paste(c, text_img(str(start - i), z * .3, 900, (255, 255, 255), 0, glow=int(z * .02)), cx, cy, clamp(1.4 - local) * life(t, dur, 0, .1), scale=1.25 - .25 * ease_out_back(clamp(local * 2.5)))
            if title: paste(c, text_img(title, z * .045, 600, (225, 230, 248), int(w * .8)), cx, h * .86, life(t, dur, .2), anchor='mt')
            return finish(c, t, dur)
        return draw

    raise ValueError('Unknown motion style')


def overlay_card(text, w, h, path, theme='midnight'):
    """Transparent full-frame PNG with a glass lower-third title (used over generated / imported clips)."""
    z = min(w, h); canvas = Image.new('RGBA', (w, h), (0, 0, 0, 0))
    spr = text_img(text, z * .052, 800, (255, 255, 255), int(w * .8))
    card = glass(min(w * .9, spr.width + z * .08), spr.height + z * .03, z * .03, (10, 12, 28, 165), (255, 255, 255, 60))
    y = h * .9 - card.height; paste(canvas, card, w / 2, y, 1, anchor='mt'); paste(canvas, spr, w / 2, y + z * .015, 1, anchor='mt')
    canvas.save(path); return path
