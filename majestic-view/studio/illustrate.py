"""Painterly procedural illustration scenes with parallax — code only, no credits.

The scene is chosen from the text (sea, mountains, city, forest, desert, night/space, snow, rain, field)
and the time of day (day / sunset / night). Layers are painted once (with a brush-stroke texture and a
soft painterly filter), then moved at different speeds each frame so the camera seems to travel.
"""
import math, random, re
from .textmatch import has
from PIL import Image, ImageDraw, ImageFilter, ImageChops

KINDS = {
    'sea': ['ים', 'חוף', 'גלים', 'אוקיינוס', 'מים', 'שייט', 'סירה', 'sea', 'ocean', 'beach', 'wave', 'water', 'boat'],
    'mountains': ['הר', 'הרים', 'טיול', 'פסגה', 'שלג על', 'mountain', 'hike', 'peak', 'alps'],
    'city': ['עיר', 'רחוב', 'בניין', 'עסק', 'משרד', 'טכנולוגיה', 'הייטק', 'city', 'street', 'office', 'business', 'tech', 'urban'],
    'forest': ['יער', 'עץ', 'עצים', 'טבע', 'צמח', 'פוטוסינתזה', 'forest', 'tree', 'nature', 'plant', 'jungle'],
    'desert': ['מדבר', 'חול', 'דיונה', 'נגב', 'desert', 'sand', 'dune'],
    'space': ['חלל', 'כוכב', 'כוכבים', 'גלקסיה', 'ירח', 'רקטה', 'אסטרונ', 'space', 'star', 'galaxy', 'moon', 'rocket', 'planet'],
    'snow': ['שלג', 'חורף', 'קרח', 'snow', 'winter', 'ice'],
    'rain': ['גשם', 'סערה', 'ענן', 'עננים', 'rain', 'storm', 'cloud'],
    'field': ['שדה', 'חווה', 'כפר', 'חקלא', 'פרח', 'אביב', 'field', 'farm', 'village', 'flower', 'spring'],
}
TIMES = {'night': ['לילה', 'חושך', 'ירח', 'כוכבים', 'night', 'dark', 'moon', 'חלל', 'space'], 'sunset': ['שקיעה', 'ערב', 'זריחה', 'sunset', 'sunrise', 'dusk', 'dawn', 'בוקר']}
SKY = {'day': ((92, 170, 235), (196, 230, 250)), 'sunset': ((58, 40, 110), (255, 150, 110)), 'night': ((6, 10, 32), (30, 36, 80))}

def detect(text, seed=0):
    kind = next((k for k, ws in KINDS.items() if any(has(text, w) for w in ws)), None)
    tod = next((t for t, ws in TIMES.items() if any(has(text, w) for w in ws)), None)
    rng = random.Random(seed)
    kind = kind or rng.choice(['mountains', 'sea', 'forest', 'field', 'city'])
    if kind == 'space': tod = 'night'
    return kind, tod or rng.choice(['day', 'day', 'sunset'])

def ridge(w, base, amp, rng, freq=3.0, octaves=4):
    ph = [rng.uniform(0, math.tau) for _ in range(octaves)]
    return [base + sum(amp / (2 ** o) * math.sin((x / w) * freq * (2 ** o) * math.tau / 2 + ph[o]) for o in range(octaves)) for x in range(0, w + 1, 4)]

def composite_clip(dst, src, x, y):
    """alpha_composite src onto dst at (x, y), clipping to dst bounds."""
    l, t = max(0, x), max(0, y); r, b = min(dst.width, x + src.width), min(dst.height, y + src.height)
    if r <= l or b <= t: return
    dst.alpha_composite(src.crop((l - x, t - y, r - x, b - y)), (l, t))

def mix(c1, c2, a): return tuple(int(x + (y - x) * a) for x, y in zip(c1, c2))

def brush(im, rng, strength=22):
    """Brush-stroke texture + soft painterly smoothing (once per layer)."""
    w, h = im.size; tex = Image.new('L', (w, h), 128); q = ImageDraw.Draw(tex)
    for _ in range(int(w * h / 900)):
        x, y = rng.randrange(w), rng.randrange(h); L = rng.randint(6, 26); a = rng.uniform(-.5, .5)
        q.line((x, y, x + L * math.cos(a), y + L * math.sin(a)), fill=128 + rng.randint(-strength, strength), width=rng.randint(2, 5))
    tex = tex.filter(ImageFilter.GaussianBlur(1.2))
    rgb = im.convert('RGB').filter(ImageFilter.SMOOTH_MORE)
    lit = ImageChops.overlay(rgb, Image.merge('RGB', (tex, tex, tex)))
    out = lit.convert('RGBA'); out.putalpha(im.getchannel('A')); return out

def poly_layer(W, h, pts_y, color, rng, step=4, top_light=None):
    im = Image.new('RGBA', (W, h), (0, 0, 0, 0)); q = ImageDraw.Draw(im)
    pts = [(i * step, y) for i, y in enumerate(pts_y)] + [(W, h), (0, h)]; q.polygon(pts, fill=color + (255,))
    if top_light:
        for i, y in enumerate(pts_y[:-1]): q.line((i * step, y, (i + 1) * step, pts_y[i + 1]), fill=top_light + (160,), width=3)
    return brush(im, rng)

class Illustration:
    def __init__(self, w, h, text, seed=1, kind=None, tod=None):
        self.w, self.h = w, h; rng = random.Random(seed); self.rng = rng
        k, t = detect(text, seed); self.kind = kind or k; self.tod = tod or t
        W = int(w * 1.6); self.W = W; top, bot = SKY[self.tod]
        sky = Image.linear_gradient('L').resize((w, h)); self.sky = Image.composite(Image.new('RGB', (w, h), bot), Image.new('RGB', (w, h), top), sky).convert('RGBA')
        self.sky = brush(self.sky, rng, 10)
        self.stars = [(rng.random(), rng.random() * .6, rng.uniform(.5, 1.8)) for _ in range(160 if self.tod == 'night' else 0)]
        self.sun = (rng.uniform(.25, .75), .22 if self.tod == 'day' else .42, (255, 245, 210) if self.tod == 'day' else ((255, 190, 120) if self.tod == 'sunset' else (235, 238, 255)))
        cl = Image.new('RGBA', (W, h), (0, 0, 0, 0)); q = ImageDraw.Draw(cl); ccol = (255, 255, 255) if self.tod == 'day' else ((255, 200, 180) if self.tod == 'sunset' else (90, 100, 140))
        if self.kind == 'rain': ccol = (150, 160, 175)
        for _ in range(14 if self.kind != 'space' else 0):
            x, y, r = rng.randrange(W), rng.uniform(.05, .35) * h, rng.uniform(.04, .09) * w
            for j in range(5): q.ellipse((x + j * r * .5 - r, y - r * .5 + rng.uniform(-r * .2, r * .2), x + j * r * .5 + r, y + r * .5), fill=ccol + (110,))
        self.clouds = cl.filter(ImageFilter.GaussianBlur(w / 90))
        dim = .0 if self.tod == 'day' else (.35 if self.tod == 'sunset' else .7)
        P = {'mountains': [(150, 165, 190), (90, 110, 140), (55, 80, 70)], 'sea': [(120, 150, 180), (40, 110, 160), (230, 210, 160)],
             'city': [(120, 130, 160), (70, 80, 110), (40, 44, 60)], 'forest': [(110, 150, 130), (50, 110, 80), (25, 70, 45)],
             'desert': [(225, 180, 120), (210, 150, 90), (180, 120, 70)], 'space': [(60, 50, 110), (40, 30, 80), (25, 20, 50)],
             'snow': [(200, 215, 235), (225, 235, 250), (245, 250, 255)], 'rain': [(110, 120, 135), (80, 95, 105), (50, 70, 60)],
             'field': [(140, 180, 150), (120, 175, 90), (90, 150, 60)]}[self.kind]
        P = [mix(c, (10, 12, 30), dim) for c in P]
        far, mid, near = P
        self.layers = []
        if self.kind == 'city':
            self.layers.append((poly_layer(W, h, ridge(W, h * .55, h * .05, rng), far, rng), .04))
            self.layers.append((self.skyline(W, h, mid, rng, h * .45, h * .78), .1))
            self.layers.append((self.skyline(W, h, near, rng, h * .55, h * .92), .2))
        elif self.kind == 'sea':
            self.layers.append((poly_layer(W, h, ridge(W, h * .52, h * .06, rng, 2), far, rng), .03))
            self.water = (mid, h * .6); self.layers.append((poly_layer(W, h, [h * .9 + math.sin(i / 9) * h * .015 for i in range(W // 4 + 1)], near, rng), .22))
        elif self.kind == 'space':
            self.layers.append((self.planet(W, h, rng), .02))
            self.layers.append((poly_layer(W, h, ridge(W, h * .82, h * .05, rng, 5), near, rng, top_light=(160, 150, 220)), .12))
        else:
            amp = {'mountains': .14, 'desert': .05, 'snow': .1, 'forest': .07, 'rain': .08, 'field': .04}[self.kind]
            light = (255, 255, 255) if self.kind in ('mountains', 'snow') else None
            self.layers.append((poly_layer(W, h, ridge(W, h * .5, h * amp * 1.4, rng, 3), far, rng, top_light=light), .04))
            self.layers.append((poly_layer(W, h, ridge(W, h * .66, h * amp, rng, 4), mid, rng), .1))
            near_l = poly_layer(W, h, ridge(W, h * .82, h * amp * .5, rng, 6), near, rng)
            if self.kind in ('forest', 'field', 'rain', 'snow', 'mountains'): self.trees(near_l, rng, mix(near, (0, 0, 0), .3), h * .84, self.kind)
            if self.kind == 'desert': self.cacti(near_l, rng, (60, 110, 60), h * .85)
            self.layers.append((near_l, .22))
        self.birds = [(rng.random(), rng.uniform(.12, .35), rng.uniform(.02, .05)) for _ in range(6 if self.tod != 'night' and self.kind not in ('space', 'rain') else 0)]
        self.drops = [(rng.random(), rng.random(), rng.uniform(.6, 1.4)) for _ in range(220 if self.kind in ('rain', 'snow') else 0)]

    def skyline(self, W, h, color, rng, ymin, ybase):
        im = Image.new('RGBA', (W, h), (0, 0, 0, 0)); q = ImageDraw.Draw(im); x = 0
        lit = self.tod != 'day'
        while x < W:
            bw = rng.randint(int(self.w * .03), int(self.w * .08)); top = rng.uniform(ymin, ybase - h * .08)
            q.rectangle((x, top, x + bw, h), fill=color + (255,))
            for wy in range(int(top + 8), int(h), 14):
                for wx in range(x + 5, x + bw - 6, 11):
                    if rng.random() < (.45 if lit else .25): q.rectangle((wx, wy, wx + 5, wy + 7), fill=((255, 220, 140) if lit else mix(color, (255, 255, 255), .25)) + (230,))
            x += bw + rng.randint(2, 10)
        return brush(im, rng)

    def planet(self, W, h, rng):
        im = Image.new('RGBA', (W, h), (0, 0, 0, 0)); q = ImageDraw.Draw(im); r = self.h * .18; cx, cy = W * .6, h * .35
        q.ellipse((cx - r, cy - r, cx + r, cy + r), fill=(210, 140, 90, 255))
        for i in range(6): y = cy - r + i * r / 3; q.ellipse((cx - r, y, cx + r, y + r * .18), fill=(180, 110, 70, 140))
        q.ellipse((cx - r * 1.8, cy - r * .25, cx + r * 1.8, cy + r * .25), outline=(240, 210, 170, 200), width=max(2, int(r * .06)))
        return brush(im, rng)

    def trees(self, im, rng, color, base, kind):
        q = ImageDraw.Draw(im); W = im.width; x = 0
        while x < W:
            s = rng.uniform(.04, .09) * self.h
            if kind in ('forest', 'snow', 'mountains') and rng.random() < .7:
                q.polygon([(x, base + rng.uniform(-6, 6)), (x - s * .45, base + s * .05), (x, base - s * 1.4), (x + s * .45, base + s * .05)], fill=color + (255,))
                if kind == 'snow': q.polygon([(x, base - s * 1.4), (x - s * .18, base - s * .9), (x + s * .18, base - s * .9)], fill=(250, 252, 255, 255))
            elif kind in ('field', 'rain', 'forest'):
                q.rectangle((x - s * .05, base - s * .6, x + s * .05, base + 4), fill=mix(color, (60, 40, 20), .5) + (255,)); q.ellipse((x - s * .4, base - s * 1.3, x + s * .4, base - s * .45), fill=color + (255,))
            x += rng.uniform(.3, 1.6) * s * (1 if kind == 'forest' else 2.5)

    def cacti(self, im, rng, color, base):
        q = ImageDraw.Draw(im)
        for _ in range(5):
            x = rng.randrange(im.width); s = rng.uniform(.06, .1) * self.h
            q.rounded_rectangle((x - s * .08, base - s, x + s * .08, base + 4), radius=int(s * .08), fill=color + (255,))
            q.rounded_rectangle((x - s * .35, base - s * .7, x - s * .2, base - s * .35), radius=int(s * .06), fill=color + (255,))

    def glow(self):
        if getattr(self, '_glow', None) is None:
            r = int(self.h * .28); g = Image.radial_gradient('L').resize((r * 2, r * 2)).point(lambda v: int(max(0.0, 1 - v / 128) ** 2.0 * 150))
            col = self.sun[2]; self._glow = Image.merge('RGBA', (Image.new('L', g.size, col[0]), Image.new('L', g.size, col[1]), Image.new('L', g.size, col[2]), g))
        return self._glow

    def frame(self, t, dur):
        w, h = self.w, self.h; c = self.sky.copy(); fx = Image.new('RGBA', (w, h), (0, 0, 0, 0)); q = ImageDraw.Draw(fx)
        for x, y, s in self.stars:
            a = int(120 + 120 * math.sin(t * 2 + x * 40)); q.ellipse((x * w, y * h, x * w + s, y * h + s), fill=(255, 255, 255, max(0, a)))
        sx, sy, scol = self.sun; sx = sx * w - t * w * .004; sy = sy * h
        if self.kind != 'space':
            g = self.glow(); composite_clip(c, g, int(sx - g.width / 2), int(sy - g.height / 2))
            r = h * .05; ImageDraw.Draw(c).ellipse((sx - r, sy - r, sx + r, sy + r), fill=scol + (255,))
        c.alpha_composite(fx); fx = Image.new('RGBA', (w, h), (0, 0, 0, 0)); q = ImageDraw.Draw(fx)
        off = int((t * w * .01) % self.W); cl = self.clouds
        c.alpha_composite(cl, (-off, 0)); c.alpha_composite(cl, (self.W - off, 0))
        for i, (layer, speed) in enumerate(self.layers):
            if getattr(self, 'water', None) and i == 1:
                col, wy = self.water; q.rectangle((0, wy, w, h), fill=col + (255,))
                for j in range(40):
                    yy = wy + (j / 40) ** 1.5 * (h - wy); ln = w * (.05 + .1 * self.rng.random()); xx = (j * 97 + t * 30 * (1 + j % 3)) % (w + ln) - ln
                    q.line((xx, yy, xx + ln, yy), fill=(255, 255, 255, 50), width=2)
                if self.kind != 'space':
                    for j in range(14): yy = wy + j * (h - wy) / 16; q.line((sx - 30 + math.sin(t * 3 + j) * 12, yy, sx + 30 + math.sin(t * 3 + j) * 12, yy), fill=scol + (90,), width=3)
            c.alpha_composite(fx); fx = Image.new('RGBA', (w, h), (0, 0, 0, 0)); q = ImageDraw.Draw(fx)
            x = -int(speed * t * w * .5) % (layer.width - w + 1)
            c.alpha_composite(layer.crop((x, 0, x + w, h)))
        c.alpha_composite(fx); fx = Image.new('RGBA', (w, h), (0, 0, 0, 0)); q = ImageDraw.Draw(fx)
        for bx, by, sp in self.birds:
            x = ((bx + t * sp) % 1.2 - .1) * w; y = by * h + math.sin(t * 2 + bx * 9) * h * .01; f = math.sin(t * 9 + bx * 20) * h * .008; s = h * .012
            q.line((x - s, y - f, x, y, x + s, y - f), fill=(30, 30, 40, 200), width=2)
        for dx, dy, sp in self.drops:
            if self.kind == 'rain':
                x = dx * w; y = (dy + t * sp * .9) % 1 * h; q.line((x, y, x - 3, y + h * .03), fill=(200, 210, 230, 120), width=1)
            else:
                x = (dx * w + math.sin(t + dy * 9) * 10) % w; y = (dy + t * sp * .08) % 1 * h; r = sp * 2; q.ellipse((x - r, y - r, x + r, y + r), fill=(255, 255, 255, 200))
        c.alpha_composite(fx)
        return c
