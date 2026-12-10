#!/usr/bin/env python3
"""
Memory-safe music / narrated video renderer for every social format.

Guarantees (enforced, the render refuses to start otherwise):
  * Strict zero repetition: every clip is used once, played forward once.
    No loops, no ping-pong, no frozen tail frames.
  * Exact target geometry: 9x16, 16x9, 4x5, 1x1, with subject-focused cover crop.
  * Captions inside the platform safe zone, Hebrew/English (RTL handled),
    word-level "lightbulb" glow on power words.
  * H.264 + AAC, +faststart, under 100 MB without cutting length: bitrate is sized
    to the duration, and an automatic ladder (exact 2-pass -> audio 128k -> 720-class)
    re-encodes any file that still lands over the limit.
  * One decoded frame in RAM at a time (streaming readers).

Config JSON:
{
  "format": "9x16" | "16x9" | "4x5" | "1x1",      # default 9x16
  "quality": "hd" | "full",                         # hd=720-class, full=1080-class (default full)
  "fps": 30,
  "max_mb": 100,
  "part_seconds": 30,                               # render unit; resume granularity
  "parts_dir": "drive/project/parts",               # optional: put on persistent storage (Drive)                                    # size limit (e.g. 16 for WhatsApp Status)
  "audio": "song_audio.aac",                        # any ffmpeg-readable audio
  "out_full_mp4": "out/song_full_9x16.mp4",
  "out_short_mp4": "out/song_short_9x16.mp4",       # optional
  "short_window": {"start": 41.5, "end": 93.5},     # optional
  "fx_profile": "psytrance_rock|pop_club|cinematic|chill_acoustic|comedy|commercial|explainer",
  "font": "/path/Heebo-Bold.ttf",                   # optional, must cover Hebrew for he text
  "clips": {
     "c01": {"path": "clips/c01.mp4", "t0": 0, "t1": null, "focus_x": 0.5, "focus_y": 0.4},
     "c02": ["clips/c02.mp4", 0.0, 5.2, false]       # legacy form [path, t0, t1, is_vertical]
  },
  "timeline": [[start, end, clip, speed, flip, fx, hue], ...]   # or dicts with the same keys
  "lyrics": [
     [s, e, "text", is_hook],                                     # legacy line form
     {"s": 3.1, "e": 5.0, "text": "...", "hook": true,
      "words": [{"w": "...", "s": 3.1, "e": 3.4, "power": true}, ...]}
  ]
}

Usage: python3 render_music_video.py <config.json> [--max-parts N]

Rendering is done in parts ("part_seconds", default 30) with a state file next to the
output. If a session ends mid-render, running the same command again continues from the
last finished part. --max-parts N renders N new parts and exits with code 3 ("RESUME"),
for environments with short sessions. When all parts exist they are joined losslessly
and the full song is laid under them once, so there are no audio seams.
"""

import hashlib
import json
import math
import os
import subprocess
import sys

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont, features

FORMATS = {  # (hd size, full size, safe zone fractions top, bottom, left, right)
    "9x16": ((720, 1280), (1080, 1920), (0.115, 0.219, 0.056, 0.130)),
    "16x9": ((1280, 720), (1920, 1080), (0.05, 0.05, 0.05, 0.05)),
    "4x5": ((720, 900), (1080, 1350), (0.081, 0.081, 0.05, 0.05)),
    "1x1": ((720, 720), (1080, 1080), (0.06, 0.06, 0.06, 0.06)),
    "2x3": ((720, 1080), (1080, 1620), (0.08, 0.12, 0.06, 0.06)),
    "3x4": ((720, 960), (1080, 1440), (0.08, 0.12, 0.06, 0.06)),
    "21x9": ((1680, 720), (2520, 1080), (0.05, 0.05, 0.05, 0.05)),
}


def digest(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()
INTENSE = {"psytrance_rock", "pop_club"}
VIZ = {"psytrance_rock", "pop_club", "chill_acoustic"}
LIMIT_MB = 100.0  # overridden per config by "max_mb" (e.g. 16 for WhatsApp)
MAX_MB = 95.0
FONT_CANDIDATES = [
    "/usr/share/fonts/truetype/heebo/Heebo-Bold.ttf",
    "/usr/share/fonts/truetype/rubik/Rubik-Bold.ttf",
    "/usr/share/fonts/truetype/assistant/Assistant-Bold.ttf",
    # DejaVu covers Hebrew + Latin; it must precede Hebrew-only fonts, or English
    # captions render as tofu boxes when Heebo/Rubik/Assistant are not installed.
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/noto/NotoSansHebrew-Bold.ttf",
]


def die(msg):
    sys.exit(f"RENDER REFUSED: {msg}")


# ---------------------------------------------------------------- audio features
def load_audio_features(path, fps, sr=22050):
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-ac", "1", "-ar", str(sr),
                          "-f", "f32le", "-"], check=True, capture_output=True).stdout
    x = np.frombuffer(raw, dtype=np.float32)
    if not len(x):
        die(f"no audio decoded from {path}")
    duration = len(x) / sr
    n = max(1, int(np.ceil(duration * fps)))
    spf, fft = sr / fps, 1024
    win = np.hanning(fft).astype(np.float32)
    freqs = np.fft.rfftfreq(fft, 1.0 / sr)
    edges = np.geomspace(40, 9000, 37)
    bands = [np.where((freqs >= edges[b]) & (freqs < edges[b + 1]))[0] for b in range(36)]
    bands = [b if len(b) else np.array([np.argmin(np.abs(freqs - edges[i]))]) for i, b in enumerate(bands)]
    bass_idx = np.where((freqs >= 35) & (freqs <= 160))[0]
    rms, bass, spec = np.zeros(n, np.float32), np.zeros(n, np.float32), np.zeros((n, 36), np.float32)
    padded = np.concatenate([x, np.zeros(fft, np.float32)])
    for i in range(n):
        s = max(0, int(i * spf) - fft // 2)
        c = padded[s:s + fft]
        rms[i] = np.sqrt(np.mean(c * c) + 1e-12)
        mag = np.abs(np.fft.rfft(c * win))
        bass[i] = mag[bass_idx].mean()
        spec[i] = [mag[b].mean() for b in bands]
    rms_n = np.clip(rms / (np.percentile(rms, 98) + 1e-6), 0, 1.2)
    bass_n = np.clip(bass / (np.percentile(bass, 97) + 1e-6), 0, 1.3)
    punch = np.clip((bass_n - np.convolve(bass_n, np.ones(min(5, n)) / min(5, n), mode="same") * 0.72) * 2.4, 0, 1)
    spec_n = np.clip(spec / (np.percentile(spec, 98, axis=0, keepdims=True) + 1e-6), 0, 1)
    for i in range(1, n):
        spec_n[i] = np.maximum(spec_n[i], spec_n[i - 1] * 0.76)
    return duration, n, rms_n, punch, spec_n


# ---------------------------------------------------------------- clips
def normalize_clip(name, d):
    if isinstance(d, list):
        path, t0, t1, is_vert = (d + [None, None, None])[:4]
        d = {"path": path, "t0": t0 or 0.0, "t1": t1, "pan": not is_vert}
    d = dict(d)
    d.setdefault("t0", 0.0)
    d.setdefault("t1", None)
    if not os.path.exists(d["path"]):
        die(f"clip '{name}' file not found: {d['path']}")
    cap = cv2.VideoCapture(d["path"])
    fps = cap.get(cv2.CAP_PROP_FPS) or 24.0
    nfr = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    cap.release()
    src_dur = nfr / fps
    d["src_fps"] = fps
    d["t1"] = src_dur if d["t1"] is None else min(float(d["t1"]), src_dur)
    if nfr <= 0 or not (0 <= float(d["t0"]) < d["t1"] <= src_dur + 1e-6):
        die(f"clip '{name}': invalid source interval {d['t0']}-{d['t1']} (file is {src_dur:.2f}s)")
    d["sha256"] = digest(d["path"])
    d["avail"] = d["t1"] - float(d["t0"])
    return d


class StreamingClip:
    """Forward-only reader: holds exactly one decoded frame."""

    def __init__(self, d, W, H):
        self.d, self.W, self.H = d, W, H
        self.cap = cv2.VideoCapture(d["path"])
        self.i0 = int(round(d["t0"] * d["src_fps"]))
        self.last_frame_idx = max(self.i0, int(d["t1"] * d["src_fps"]) - 1)
        self.cap.set(cv2.CAP_PROP_POS_FRAMES, self.i0)
        self.pos, self.frame = self.i0 - 1, None

    def get(self, idx, progress):
        idx = min(self.i0 + idx, self.last_frame_idx)
        if idx < self.pos:
            die("internal: backwards seek requested (would break forward-only playback)")
        while self.pos < idx:
            ok, f = self.cap.read()
            if not ok:
                # containers often over-report frame count by a frame or two: tolerate that,
                # but never silently freeze on a real early end of the source
                if idx - self.pos > 2 or self.frame is None:
                    die(f"unexpected end of source {self.d['path']} at frame {self.pos} (needed {idx})")
                break
            self.pos += 1
            self.frame = f
        if self.frame is None:
            die(f"cannot decode {self.d['path']}")
        return cover_crop(self.frame, self.W, self.H, self.d, progress)

    def close(self):
        self.cap.release()


def cover_crop(frm, W, H, d, progress):
    fh, fw = frm.shape[:2]
    scale = max(W / fw, H / fh)
    cw, ch = int(round(W / scale)), int(round(H / scale))
    fx = d.get("focus_x")
    if fx is None:  # gentle pan across wide sources, centered otherwise
        fx = 0.42 + 0.16 * progress if d.get("pan", True) and fw / fh > W / H + 0.08 else 0.5
    fy = d.get("focus_y", 0.45)
    keys = d.get("focus_keyframes")  # [{"progress":0,"x":0.3,"y":0.4}, ...]: a guided pan/tilt
    if keys:
        pts = sorted(keys, key=lambda k: k["progress"])
        xs = [k["progress"] for k in pts]
        fx = float(np.interp(progress, xs, [k["x"] for k in pts]))
        fy = float(np.interp(progress, xs, [k["y"] for k in pts]))
    x0 = int(round(np.clip(fx * fw - cw / 2, 0, fw - cw)))
    y0 = int(round(np.clip(fy * fh - ch / 2, 0, fh - ch)))
    return cv2.resize(frm[y0:y0 + ch, x0:x0 + cw], (W, H), interpolation=cv2.INTER_AREA)


# ---------------------------------------------------------------- validation
def normalize_timeline(tl):
    out = []
    for seg in tl:
        if isinstance(seg, dict):
            seg = [seg["start"], seg["end"], seg["clip"], seg.get("speed", 1.0), seg.get("flip", False),
                   seg.get("fx", "none"), seg.get("hue", 0)]
        seg = list(seg) + [1.0, False, "none", 0][len(seg) - 3:] if len(seg) < 7 else list(seg)
        out.append(seg)
    return out


def validate(timeline, clips, duration):
    if not timeline:
        die("empty timeline")
    problems, seen_names, seen_hash, prev_end = [], {}, {}, 0.0
    for i, (s, e, name, speed, *_rest) in enumerate(timeline):
        if name not in clips:
            problems.append(f"segment {i}: unknown clip '{name}'")
            continue
        h = clips[name]["sha256"]
        if name in seen_names:
            problems.append(f"segment {i}: clip '{name}' already used in segment {seen_names[name]}")
        elif h in seen_hash:
            problems.append(f"segment {i}: clip '{name}' is the same file as '{seen_hash[h]}' (identical content)")
        seen_names.setdefault(name, i)
        seen_hash.setdefault(h, name)
        try:
            ok = all(math.isfinite(float(v)) for v in (s, e, speed)) and 0 <= s < e and speed > 0
        except (TypeError, ValueError):
            ok = False
        if not ok:
            problems.append(f"segment {i}: invalid start/end/speed {s}/{e}/{speed}")
            continue
        need = (e - s) * speed
        avail = clips[name]["avail"]
        if need > avail + 1.0 / clips[name]["src_fps"]:
            problems.append(f"segment {i} ({s:.2f}-{e:.2f}s): needs {need:.2f}s of '{name}' "
                            f"but clip has {avail:.2f}s -> would loop/freeze. Shorten, slow, or use a new clip.")
        if abs(s - prev_end) > 0.01:
            problems.append(f"segment {i}: gap/overlap at {s:.2f}s (previous ends {prev_end:.2f}s)")
        prev_end = e
    if prev_end < duration - 0.035:
        problems.append(f"timeline ends at {prev_end:.2f}s but audio is {duration:.2f}s")
    if problems:
        die("\n  " + "\n  ".join(problems))


# ---------------------------------------------------------------- captions
def pick_font(cfg):
    for p in ([cfg["font"]] if cfg.get("font") else []) + FONT_CANDIDATES:
        if p and os.path.exists(p):
            return p
    die("no caption font found; pass \"font\" (must cover Hebrew for Hebrew captions)")


def is_rtl(text):
    return any("֐" <= ch <= "׿" or "؀" <= ch <= "ۿ" for ch in text)


def normalize_lyrics(lyrics):
    out = []
    for L in lyrics:
        if isinstance(L, (list, tuple)):
            L = {"s": L[0], "e": L[1], "text": L[2], "hook": bool(L[3]) if len(L) > 3 else False}
        words = L.get("words") or [{"w": w} for w in L["text"].split()]
        out.append({"s": float(L["s"]), "e": float(L["e"]), "hook": L.get("hook", False), "words": words})
    return out


class CaptionRenderer:
    def __init__(self, font_path, W, H, safe):
        self.W, self.H = W, H
        t, b, l, r = safe
        self.box = (int(W * l), int(H * t), int(W * (1 - r)), int(H * (1 - b)))
        base = int(min(W, H) * 0.058)
        layout = ImageFont.Layout.RAQM if features.check("raqm") else ImageFont.Layout.BASIC
        self.fonts = {k: ImageFont.truetype(font_path, int(base * m), layout_engine=layout)
                      for k, m in (("n", 1.0), ("h", 1.15))}
        self.raqm = layout == ImageFont.Layout.RAQM
        self.cache = {}

    def _layout(self, idx, L):
        if idx in self.cache:
            return self.cache[idx]
        font = self.fonts["h" if L["hook"] else "n"]
        rtl = is_rtl(" ".join(w["w"] for w in L["words"]))
        if rtl and not self.raqm:
            die("Hebrew captions need Pillow built with libraqm (pip install Pillow with raqm) ")
        space = font.getlength(" ")
        max_w = self.box[2] - self.box[0] - 40
        lines, cur, cur_w = [], [], 0.0
        for wi, w in enumerate(L["words"]):
            ww = font.getlength(w["w"], direction="rtl" if rtl else None) if self.raqm else font.getlength(w["w"])
            add = ww + (space if cur else 0)
            if cur and cur_w + add > max_w:
                lines.append((cur, cur_w))
                cur, cur_w = [], 0.0
                add = ww
            cur.append((wi, ww))
            cur_w += add
        if cur:
            lines.append((cur, cur_w))
        asc, desc = font.getmetrics()
        line_h = int((asc + desc) * 1.18)
        placed = []  # (word_index, x, y) relative to text block
        block_w = max(w for _, w in lines)
        for li, (items, lw) in enumerate(lines):
            x_start = (block_w - lw) / 2
            x = x_start + lw if rtl else x_start
            for wi, ww in items:
                if rtl:
                    x -= ww
                    placed.append((wi, x, li * line_h))
                    x -= space
                else:
                    placed.append((wi, x, li * line_h))
                    x += ww + space
        res = {"font": font, "rtl": rtl, "placed": placed, "w": int(block_w), "h": line_h * len(lines)}
        self.cache[idx] = res
        return res

    def zone_y(self, frame, lay):
        x0, y0, x1, y1 = self.box
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        band = lay["h"] + 60
        top = cv2.Canny(gray[y0:y0 + band, x0:x1], 60, 150).mean()
        bot = cv2.Canny(gray[y1 - band:y1, x0:x1], 60, 150).mean()
        return y0 + 30 if top * 1.12 < bot else y1 - lay["h"] - 30

    def draw(self, frame, idx, L, t, y):
        lay = self._layout(idx, L)
        alpha = min(1.0, (t - L["s"]) / 0.16) * min(1.0, max(0.0, (L["e"] - t) / 0.16))
        if alpha <= 0.02:
            return
        pad = 26
        bw, bh = lay["w"] + 2 * pad, lay["h"] + 2 * pad
        bx = (self.W - bw) // 2
        by = int(np.clip(y - pad, 0, self.H - bh))
        region = frame[by:by + bh, bx:bx + bw]
        img = Image.fromarray(cv2.cvtColor(region, cv2.COLOR_BGR2RGB)).convert("RGBA")
        panel = Image.new("RGBA", img.size, (0, 0, 0, 0))
        ImageDraw.Draw(panel).rounded_rectangle([0, 0, bw - 1, bh - 1], radius=22,
                                                fill=(10, 6, 20, int(130 * alpha)))
        glow = Image.new("RGBA", img.size, (0, 0, 0, 0))
        text = Image.new("RGBA", img.size, (0, 0, 0, 0))
        gd, td = ImageDraw.Draw(glow), ImageDraw.Draw(text)
        kw = {"direction": "rtl"} if lay["rtl"] and self.raqm else {}
        a8 = int(255 * alpha)
        for wi, x, wy in lay["placed"]:
            w = L["words"][wi]
            light = 0.0
            if w.get("power") and "s" in w:  # lightbulb: fast rise, short hold, fade
                ws, we = float(w["s"]), float(w.get("e", w["s"] + 0.3))
                if ws - 0.06 <= t <= we + 0.35:
                    light = min(1.0, (t - ws + 0.06) / 0.08) if t < ws + 0.02 else \
                        (1.0 if t <= we else max(0.0, 1 - (t - we) / 0.35))
            pos = (pad + x, pad + wy)
            if light > 0:
                gd.text(pos, w["w"], font=lay["font"], fill=(255, 200, 40, int(a8 * light)),
                        stroke_width=10, stroke_fill=(255, 170, 20, int(a8 * light)), **kw)
            fill = tuple(int(255 - (255 - c) * light) for c in (255, 255, 255)) if light == 0 else \
                (255, int(255 - 25 * light), int(255 - 150 * light))
            td.text(pos, w["w"], font=lay["font"], fill=fill + (a8,), stroke_width=3,
                    stroke_fill=(0, 0, 0, a8), **kw)
        glow = glow.filter(ImageFilter.GaussianBlur(9))
        out = Image.alpha_composite(Image.alpha_composite(Image.alpha_composite(img, panel), glow), text)
        frame[by:by + bh, bx:bx + bw] = cv2.cvtColor(np.array(out.convert("RGB")), cv2.COLOR_RGB2BGR)


# ---------------------------------------------------------------- FX
def hue(frame, deg):
    hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
    hsv[:, :, 0] = (hsv[:, :, 0].astype(np.int16) + deg) % 180
    return cv2.cvtColor(hsv, cv2.COLOR_HSV2BGR)


def zoom(frame, s):
    if s <= 1.002:
        return frame
    H, W = frame.shape[:2]
    nh, nw = int(H / s), int(W / s)
    y0, x0 = (H - nh) // 2, (W - nw) // 2
    return cv2.resize(frame[y0:y0 + nh, x0:x0 + nw], (W, H), interpolation=cv2.INTER_LINEAR)


def rgb_split(frame, px):
    if px <= 1:
        return frame
    out = frame.copy()
    out[:, px:, 2] = frame[:, :-px, 2]
    out[:, :-px, 0] = frame[:, px:, 0]
    return out


def glitch(frame, k, seed):
    if k < 0.25:
        return frame
    H = frame.shape[0]
    rng, out = np.random.RandomState(seed), frame.copy()
    for _ in range(int(3 + k * 6)):
        y, sh, dx = rng.randint(0, H - 40), rng.randint(8, 36), rng.randint(-26, 27)
        out[y:y + sh] = np.roll(out[y:y + sh], dx, axis=1)
    return out


def visualizer(frame, row, r):
    H, W = frame.shape[:2]
    n, bw, base = len(row), W // len(row), H - 14
    ov = frame.copy()
    for i in range(n):
        bh = int(max(3, row[i] * H * 0.04 * (0.72 + 0.45 * r)))
        f = i / (n - 1)
        cv2.rectangle(ov, (i * bw + 3, base - bh), ((i + 1) * bw - 3, base),
                      (int(255 * (1 - 0.15 * f)), int(235 * (1 - f)), int(45 + 210 * f)), -1)
    cv2.addWeighted(ov, 0.6, frame, 0.4, 0, frame)


# ---------------------------------------------------------------- encode / QA
def video_kbps(duration, W, audio_kbps=192, target_mb=None, floor=250):
    """Bitrate that fits target_mb for this duration. No high floor: a long video gets
    a lower bitrate instead of an oversize file. Length is never cut."""
    target_mb = MAX_MB if target_mb is None else target_mb
    cap = 9000 if W >= 1000 else 4500
    budget = target_mb * 8 * 1000 * 1000 / max(duration, 1) / 1000 - audio_kbps - 30  # decimal MB, as platforms count
    return int(max(floor, min(cap, budget)))


def size_mb(path):
    return os.path.getsize(path) / 1e6


def two_pass(src, dst, kbps, audio_kbps, scale=None):
    import tempfile
    vf = ["-vf", f"scale={scale[0]}:{scale[1]}:flags=lanczos"] if scale else []
    with tempfile.TemporaryDirectory() as td:
        log = os.path.join(td, "pass")
        base = ["ffmpeg", "-y", "-v", "error", "-i", src] + vf + ["-c:v", "libx264", "-preset", "medium",
                "-b:v", f"{kbps}k", "-maxrate", f"{int(kbps * 1.5)}k", "-bufsize", f"{2 * kbps}k",
                "-pix_fmt", "yuv420p", "-passlogfile", log]
        subprocess.run(base + ["-pass", "1", "-an", "-f", "null", os.devnull], check=True)
        subprocess.run(base + ["-pass", "2", "-c:a", "aac", "-b:a", f"{audio_kbps}k",
                               "-movflags", "+faststart", dst], check=True)


def ensure_under_limit(path, W, H, fmt):
    """Size ladder: never cuts length. Returns the step that was needed."""
    if size_mb(path) < LIMIT_MB:
        return "none"
    dur = float(probe(path)["format"]["duration"])
    hd = FORMATS[fmt][0]
    steps = [("2-pass exact bitrate", 192, None, LIMIT_MB * 0.92),
             ("2-pass + audio 128k", 128, None, LIMIT_MB * 0.92),
             ("2-pass + 720-class resolution", 128, hd if (W, H) != hd else None, LIMIT_MB * 0.90)]
    tmp = path + ".tmp.mp4"
    for name, akb, scale, target in steps:
        w = scale[0] if scale else W
        two_pass(path, tmp, video_kbps(dur, w, akb, target), akb, scale)
        if size_mb(tmp) < LIMIT_MB:
            os.replace(tmp, path)
            print(f"SIZE GUARD: {os.path.basename(path)} fixed with '{name}' -> {size_mb(path):.1f}MB")
            return name
    # last resort: keep shrinking the target at 720-class until it fits (length untouched)
    hd_scale = hd if (W, H) != hd else None
    for target in (0.80, 0.70, 0.60, 0.50):
        two_pass(path, tmp, video_kbps(dur, hd[0], 64, LIMIT_MB * target, floor=60), 64, hd_scale)
        hd_scale = None if (W, H) == hd else hd_scale
        if size_mb(tmp) < LIMIT_MB:
            os.replace(tmp, path)
            print(f"SIZE GUARD: {os.path.basename(path)} fixed with 'iterative 720-class' -> {size_mb(path):.1f}MB")
            return "2-pass + 720-class resolution (iterative)"
    os.replace(tmp, path)
    return "failed"


def probe(path):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries",
                        "stream=codec_name,width,height:format=duration,size", "-of", "json", path],
                       capture_output=True, text=True, check=True)
    return json.loads(r.stdout)


def qa(path, W, H, fmt):
    step = ensure_under_limit(path, W, H, fmt)
    if step.startswith("2-pass + 720"):
        W, H = FORMATS[fmt][0]
    p = probe(path)
    v = next(s for s in p["streams"] if "width" in s)
    codecs = {s["codec_name"] for s in p["streams"]}
    mb = int(p["format"]["size"]) / 1e6
    ok = v["width"] == W and v["height"] == H and {"h264", "aac"} <= codecs and mb < LIMIT_MB
    print(f"QA {os.path.basename(path)}: {v['width']}x{v['height']} {sorted(codecs)} "
          f"{float(p['format']['duration']):.2f}s {mb:.1f}MB -> {'PASS' if ok else 'FAIL'}")
    if not ok:
        sys.exit(1)


def export_short(full, short, start, end, W, fps):
    total = float(probe(full)["format"]["duration"])
    if not 0 <= start < end <= total + 0.035:
        die(f"short window {start}-{end}s is outside the full video ({total:.2f}s)")
    dur = end - start  # exactly the requested window
    fade_in, tail = min(0.5, dur / 4), min(1.8, dur / 4)
    fo = dur - tail
    kb = video_kbps(dur, W)
    os.makedirs(os.path.dirname(short) or ".", exist_ok=True)
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", f"{start:.3f}", "-i", full, "-t", f"{dur:.3f}",
                    "-vf", f"fade=t=in:st=0:d={fade_in:.3f},fade=t=out:st={fo:.3f}:d={tail:.3f}",
                    "-af", f"afade=t=in:st=0:d={fade_in:.3f},afade=t=out:st={fo:.3f}:d={tail:.3f}",
                    "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-maxrate", f"{kb}k",
                    "-bufsize", f"{2 * kb}k", "-pix_fmt", "yuv420p", "-r", str(fps),
                    "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", short], check=True)


# ---------------------------------------------------------------- main (resumable, in parts)
def part_ok(path, n_frames, W, H):
    if not os.path.exists(path):
        return False
    try:
        r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-count_packets",
                            "-show_entries", "stream=width,height,nb_read_packets", "-of", "json", path],
                           capture_output=True, text=True, check=True)
        st = json.loads(r.stdout)["streams"][0]
        return st["width"] == W and st["height"] == H and int(st["nb_read_packets"]) == n_frames
    except Exception:
        return False


def main():
    import argparse
    ap = argparse.ArgumentParser(description="Resumable renderer. Run the same command again to continue.")
    ap.add_argument("config")
    ap.add_argument("--max-parts", type=int, default=0,
                    help="render at most N new parts in this session, then exit with RESUME (0 = all)")
    args = ap.parse_args()
    cfg = json.load(open(args.config, encoding="utf-8"))
    global LIMIT_MB, MAX_MB
    LIMIT_MB = float(cfg.get("max_mb", 100))
    MAX_MB = LIMIT_MB * 0.95
    fmt = cfg.get("format", "9x16")
    if fmt not in FORMATS:
        die(f"unknown format {fmt}; use one of {list(FORMATS)}")
    hd, full, safe = FORMATS[fmt]
    W, H = full if cfg.get("quality", "full") == "full" else hd
    W, H = int(cfg.get("width", W)), int(cfg.get("height", H))  # explicit size override
    FPS = int(cfg.get("fps", 30))
    if min(W, H, FPS) <= 0 or W % 2 or H % 2 or FPS > 120 or LIMIT_MB <= 0:
        die(f"invalid size/fps/limit: {W}x{H} @ {FPS}fps, {LIMIT_MB}MB (sizes must be even)")
    safe = tuple(cfg.get("safe_zone", safe))  # (top, bottom, left, right) fractions
    if len(safe) != 4 or min(safe) < 0 or safe[0] + safe[1] >= 0.9 or safe[2] + safe[3] >= 0.9:
        die(f"invalid safe_zone {safe}")
    prof = cfg.get("fx_profile", "cinematic")
    audio = cfg.get("audio") or cfg.get("audio_aac") or cfg.get("audio_wav")

    duration, n_frames, rms, punch, spec = load_audio_features(audio, FPS)
    clips = {k: normalize_clip(k, v) for k, v in cfg["clips"].items()}
    timeline = normalize_timeline(cfg["timeline"])
    validate(timeline, clips, duration)
    lyrics = normalize_lyrics(cfg.get("lyrics", []))
    captions = CaptionRenderer(pick_font(cfg), W, H, safe) if lyrics else None

    out_full = cfg["out_full_mp4"]
    parts_dir = cfg.get("parts_dir") or out_full + ".parts"
    os.makedirs(parts_dir, exist_ok=True)
    state_path = os.path.join(parts_dir, "state.json")
    part_frames = int(float(cfg.get("part_seconds", 30)) * FPS)
    n_parts = (n_frames + part_frames - 1) // part_frames
    # a part is reused only if everything that shapes its pixels is unchanged
    sig = {"format": fmt, "W": W, "H": H, "fps": FPS, "n_frames": n_frames, "part_frames": part_frames,
           "timeline": timeline, "clips": {k: v["sha256"] for k, v in clips.items()},
           "audio_sha256": digest(audio), "renderer_sha256": digest(__file__),
           "lyrics": lyrics, "fx": prof, "safe": list(safe), "font": cfg.get("font"),
           "fades": [cfg.get("fade_in"), cfg.get("fade_out")]}
    state = json.load(open(state_path)) if os.path.exists(state_path) else {}
    if state.get("sig") != sig:  # something changed: earlier parts are not valid, start fresh
        if state:
            print("Inputs or settings changed since the last run: re-rendering all parts.")
        state = {"sig": sig, "zones": {}, "done": [], "part_hashes": {}}
    zones = {int(k): v for k, v in state["zones"].items()}
    kb = video_kbps(duration, W)

    def save_state():  # atomic: an interrupted session never leaves a half-written state file
        state["zones"] = {str(k): v for k, v in zones.items()}
        with open(state_path + ".tmp", "w") as fh:
            json.dump(state, fh)
        os.replace(state_path + ".tmp", state_path)

    fade_in = min(float(cfg.get("fade_in", 0.6)), duration / 4)
    fade_out = min(float(cfg.get("fade_out", 2.0)), duration / 4)
    min_flash_gap = 1.0 / 3  # photosensitivity guideline: at most 3 flashes per second

    new_parts = 0
    for pi in range(n_parts):
        f0, f1 = pi * part_frames, min(n_frames, (pi + 1) * part_frames)
        ppath = os.path.join(parts_dir, f"part_{pi:04d}.mp4")
        if pi in state["done"] and part_ok(ppath, f1 - f0, W, H) \
                and state.get("part_hashes", {}).get(str(pi)) == digest(ppath):
            continue
        if args.max_parts and new_parts >= args.max_parts:
            save_state()
            print(f"RESUME: {len(state['done'])}/{n_parts} parts done. Run the same command again to continue.")
            sys.exit(3)
        proc = subprocess.Popen(["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "bgr24",
                                 "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-", "-c:v", "libx264",
                                 "-preset", "veryfast", "-crf", "20", "-maxrate", f"{kb}k",
                                 "-bufsize", f"{2 * kb}k", "-pix_fmt", "yuv420p", "-vf", "setsar=1", "-g", str(FPS * 2),
                                 "-an", ppath], stdin=subprocess.PIPE)
        seg_i, reader, lyr_i, last_flash = -1, None, 0, -1e9
        for f in range(f0, f1):
            t = f / FPS
            while seg_i + 1 < len(timeline) and t >= timeline[seg_i + 1][0] - 1e-6:
                seg_i += 1
                reader_needed = True
            if reader is None or reader_needed:
                if reader:
                    reader.close()  # one clip open at a time
                reader = StreamingClip(clips[timeline[max(seg_i, 0)][2]], W, H)
                reader_needed = False
            s, e, name, speed, flip, fx, hshift = timeline[max(seg_i, 0)]
            seg_t = max(0.0, t - s)
            frame = reader.get(int(seg_t * speed * clips[name]["src_fps"]), seg_t / max(0.1, e - s)).copy()
            if flip:
                frame = cv2.flip(frame, 1)
            if hshift:
                frame = hue(frame, int(hshift))
            p, r = float(punch[f]), float(rms[f])
            if prof in INTENSE:
                frame = zoom(frame, 1.0 + (0.065 if fx in ("drop", "glitch", "strobe") else 0.03) * p)
                imp = max(0.0, 1.0 - seg_t / 0.22)
                if fx in ("drop", "strobe", "rgb", "glitch"):
                    frame = rgb_split(frame, min(16, int(round(10 * p + 12 * imp))))
                if fx == "glitch" and (p > 0.55 or imp > 0.3):
                    frame = glitch(frame, max(p, imp), f)
                if fx == "strobe" and (imp > 0.35 or p > 0.74) and t - last_flash >= min_flash_gap:
                    frame = cv2.add(frame, np.full_like(frame, int(48 * max(imp, p - 0.38))))
                    last_flash = t  # rate-limited: never more than 3 flashes a second
            else:
                frame = zoom(frame, 1.0 + 0.025 * (seg_t / max(0.1, e - s)))
            if prof in VIZ:
                visualizer(frame, spec[f], r)
            while lyr_i < len(lyrics) and t > lyrics[lyr_i]["e"]:
                lyr_i += 1
            if captions and lyr_i < len(lyrics) and lyrics[lyr_i]["s"] <= t <= lyrics[lyr_i]["e"]:
                L = lyrics[lyr_i]
                if lyr_i not in zones:  # stored in state so a line crossing a part keeps its place
                    zones[lyr_i] = captions.zone_y(frame, captions._layout(lyr_i, L))
                captions.draw(frame, lyr_i, L, t, zones[lyr_i])
            if fade_in > 0 and t < fade_in:
                frame = (frame.astype(np.float32) * (t / fade_in)).astype(np.uint8)
            elif fade_out > 0 and t > duration - fade_out:
                frame = (frame.astype(np.float32) * max(0.0, (duration - t) / fade_out)).astype(np.uint8)
            proc.stdin.write(frame.tobytes())
        if reader:
            reader.close()
        proc.stdin.close()
        if proc.wait() != 0 or not part_ok(ppath, f1 - f0, W, H):
            die(f"part {pi} failed to encode")
        state.setdefault("part_hashes", {})[str(pi)] = digest(ppath)
        state["done"] = sorted(set(state["done"]) | {pi})
        save_state()
        new_parts += 1
        print(f"part {pi + 1}/{n_parts} done", flush=True)

    # join: concat video parts losslessly, lay the full song under it once (no seams in audio)
    lst = os.path.join(parts_dir, "list.txt")
    with open(lst, "w") as fh:
        for pi in range(n_parts):
            safe_path = os.path.abspath(os.path.join(parts_dir, f"part_{pi:04d}.mp4")).replace("'", "'\\''")
            fh.write(f"file '{safe_path}'\n")
    os.makedirs(os.path.dirname(out_full) or ".", exist_ok=True)
    pending = out_full + ".pending.mp4"  # build and check aside, then swap in atomically
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", lst, "-i", audio,
                    "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
                    "-movflags", "+faststart", "-shortest", "-f", "mp4", pending], check=True)
    print(f"JOINED {n_parts} parts")
    qa(pending, W, H, fmt)
    os.replace(pending, out_full)
    print(f"DELIVERED {out_full}")

    if cfg.get("out_short_mp4") and cfg.get("short_window"):
        sw = cfg["short_window"]
        pending = cfg["out_short_mp4"] + ".pending.mp4"
        export_short(out_full, pending, sw["start"], sw["end"], W, FPS)
        qa(pending, W, H, fmt)
        os.replace(pending, cfg["out_short_mp4"])
        print(f"DELIVERED {cfg['out_short_mp4']}")
    if not cfg.get("keep_parts", False):
        import shutil
        shutil.rmtree(parts_dir, ignore_errors=True)


if __name__ == "__main__":
    main()
