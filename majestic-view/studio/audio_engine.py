"""Majestic View audio engine — original procedural music, sound effects and final mix. No samples, no credits.

Music is built from bars: every distinct (section, chord) bar is synthesised once and cached, then the
song is assembled with overlap-add, so any length (minutes or hours) costs the same per new bar.
Moods: cinematic, upbeat, corporate, ambient, lofi, epic, playful, dramatic, electronic, calm.
SFX are placed on the scene timeline (whoosh before cuts, impact on titles, pops on list items, riser
before the finale). The final mix ducks music under narration (sidechain), adds SFX and limits peaks.
"""
import math, random, wave, json, subprocess
from pathlib import Path
import numpy as np
from .core import ff, probe

SR = 44100
NOTE = {'C': 0, 'C#': 1, 'D': 2, 'D#': 3, 'E': 4, 'F': 5, 'F#': 6, 'G': 7, 'G#': 8, 'A': 9, 'A#': 10, 'B': 11}
MAJOR = [0, 2, 4, 5, 7, 9, 11]; MINOR = [0, 2, 3, 5, 7, 8, 10]
MOODS = {  # tempo, key, scale, progression (scale degrees), drums, arp, lead, brightness
    'cinematic':  dict(bpm=84,  key='D',  scale=MINOR, prog=[0, 5, 2, 6], drums='cinema', arp=True,  lead=False, bright=.35, name='קולנועית'),
    'epic':       dict(bpm=92,  key='C',  scale=MINOR, prog=[0, 5, 3, 4], drums='epic',   arp=True,  lead=True,  bright=.45, name='אפית'),
    'upbeat':     dict(bpm=118, key='G',  scale=MAJOR, prog=[0, 4, 5, 3], drums='pop',    arp=True,  lead=True,  bright=.7,  name='אנרגטית'),
    'corporate':  dict(bpm=108, key='C',  scale=MAJOR, prog=[0, 5, 3, 4], drums='pop',    arp=True,  lead=False, bright=.6,  name='עסקית'),
    'electronic': dict(bpm=124, key='A',  scale=MINOR, prog=[0, 5, 6, 4], drums='edm',    arp=True,  lead=True,  bright=.75, name='אלקטרונית'),
    'lofi':       dict(bpm=78,  key='F',  scale=MAJOR, prog=[1, 4, 0, 5], drums='lofi',   arp=False, lead=False, bright=.25, name='לו-פיי'),
    'ambient':    dict(bpm=70,  key='E',  scale=MAJOR, prog=[0, 3, 5, 4], drums=None,     arp=True,  lead=False, bright=.3,  name='אמביינט'),
    'calm':       dict(bpm=72,  key='D',  scale=MAJOR, prog=[0, 4, 5, 3], drums=None,     arp=False, lead=False, bright=.2,  name='רגועה'),
    'playful':    dict(bpm=112, key='F',  scale=MAJOR, prog=[0, 3, 4, 0], drums='pop',    arp=True,  lead=True,  bright=.8,  name='שובבה'),
    'dramatic':   dict(bpm=96,  key='C#', scale=MINOR, prog=[0, 6, 5, 4], drums='cinema', arp=True,  lead=False, bright=.4,  name='דרמטית'),
}
MOOD_WORDS = {'epic': ['אפיות', 'הירואית', 'אפי', 'אפית', 'epic', 'הרואי', 'טריילר', 'trailer'], 'upbeat': ['אנרגטית', 'שמחה', 'קצבית', 'עליזה', 'אנרגטי', 'שמח', 'קצבי', 'upbeat', 'happy', 'ריל', 'טיקטוק'],
              'corporate': ['תאגידית', 'עסקית', 'מקצועית', 'תאגידי', 'עסקי', 'מקצועי', 'corporate', 'פרסומת', 'מוצר'], 'electronic': ['אלקטרונית', 'טכנולוגית', 'אלקטרוני', 'טכנו', 'electronic', 'edm', 'ניאון', 'הייטק', 'טכנולוגיה'],
              'lofi': ['לופי', 'לו-פיי', 'לופיי', 'lofi', 'lo-fi', 'רגוע ללימוד', 'לימוד'], 'ambient': ['אמביינטית', 'חללית', 'אמביינט', 'ambient', 'חלל', 'מדיטציה', 'טבע'],
              'calm': ['רגועה', 'שקטה', 'רכה', 'עדינה', 'רגוע', 'שקט', 'calm', 'רך', 'עדין', 'ילדים', 'שינה'], 'playful': ['שובבה', 'מצחיקה', 'ילדותית', 'שובב', 'מצחיק', 'ילדותי', 'playful', 'fun', 'הומור'],
              'dramatic': ['דרמטית', 'מותחת', 'מסתורית', 'אפלה', 'דרמטי', 'מתח', 'dramatic', 'מסתורי', 'אפל'], 'cinematic': ['קולנועית', 'קולנועי', 'cinematic', 'דוקו', 'דוקומנטרי', 'היסטוריה']}
FORMAT_MOOD = {'reel': 'upbeat', 'promo': 'corporate', 'documentary': 'cinematic', 'trailer': 'epic', 'story': 'playful', 'course': 'lofi', 'tutorial': 'corporate',
               'news': 'dramatic', 'data': 'electronic', 'quote': 'ambient', 'event': 'upbeat', 'slideshow': 'cinematic', 'kinetic': 'electronic', 'explainer': 'corporate',
               'listicle': 'upbeat', 'podcast': 'lofi', 'cinema3d': 'epic', 'realistic': 'cinematic', 'lyric': 'electronic', 'illustrated': 'calm', 'meditation': 'ambient',
               'kids': 'playful', 'product': 'corporate', 'travel': 'cinematic', 'recipe': 'playful', 'motivation': 'epic', 'review': 'upbeat', 'history': 'cinematic', 'science': 'ambient'}

def pick_mood(text, fmt=None):
    low = (text or '').lower()
    for mood, words in MOOD_WORDS.items():
        if any(w in low for w in words): return mood
    return FORMAT_MOOD.get(fmt, 'cinematic')

def midi_hz(m): return 440.0 * 2 ** ((m - 69) / 12)

# ---------- synthesis primitives ----------
def env_adsr(n, a, d, s, r, sr=SR):
    a, d, r = int(a * sr), int(d * sr), int(r * sr); e = np.full(n, s, np.float32)
    if a: e[:min(a, n)] = np.linspace(0, 1, a)[:min(a, n)]
    if d and a < n: k = min(d, n - a); e[a:a + k] = np.linspace(1, s, d)[:k]
    if r: k = min(r, n); e[-k:] *= np.linspace(1, 0, k)
    return e

def _lp_fft(x, cutoff, sr=SR):
    X = np.fft.rfft(x); f = np.fft.rfftfreq(len(x), 1 / sr); X *= 1 / np.sqrt(1 + (f / cutoff) ** 4); return np.fft.irfft(X, len(x)).astype(np.float32)

def bandpass(x, lo, hi, sr=SR):
    X = np.fft.rfft(x); f = np.fft.rfftfreq(len(x), 1 / sr); X *= ((f > lo) & (f < hi)).astype(float) * 1.0; return np.fft.irfft(X, len(x)).astype(np.float32)

def saw(freq, n, detune=0.0, sr=SR):
    t = np.arange(n) / sr; ph = (freq * (1 + detune) * t) % 1.0; return (2 * ph - 1).astype(np.float32)

def tone(freq, n, harmonics=(1, .5, .25), sr=SR):
    t = np.arange(n) / sr; return sum(a * np.sin(2 * np.pi * freq * (k + 1) * t) for k, a in enumerate(harmonics)).astype(np.float32)

class Synth:
    def __init__(self, mood, seed=7):
        self.m = MOODS[mood]; self.rng = np.random.default_rng(seed); self.beat = 60 / self.m['bpm']; self.bar = self.beat * 4; self.n = int(self.bar * SR)
        self.root = 48 + NOTE[self.m['key']]; self.cache = {}
        self.tail = int(1.2 * SR)

    def chord(self, degree):
        sc = self.m['scale']; return [self.root + sc[(degree + k) % 7] + 12 * ((degree + k) // 7) for k in (0, 2, 4, 6)]

    def pad(self, notes, level):
        n = self.n + self.tail; x = np.zeros(n, np.float32)
        for m in notes[:3]:
            f = midi_hz(m + 12); x += .5 * (saw(f, n, .003) + saw(f, n, -.004)) * .33
        x = _lp_fft(x, 500 + 2400 * self.m['bright']); return x * env_adsr(n, .35, .2, .9, .9) * level

    def bass(self, notes, level, pattern):
        n = self.n + self.tail; x = np.zeros(n, np.float32); f = midi_hz(notes[0] - 12); step = self.n // 8
        for i, on in enumerate(pattern):
            if not on: continue
            k = min(step * 2, n - i * step); seg = (np.sin(2 * np.pi * f * np.arange(k) / SR) + .3 * saw(f, k)) * env_adsr(k, .005, .1, .6, .06)
            x[i * step:i * step + k] += seg.astype(np.float32)
        return _lp_fft(x, 260) * level

    def arp(self, notes, level):
        n = self.n + self.tail; x = np.zeros(n, np.float32); step = self.n // 8; seq = [notes[0], notes[1], notes[2], notes[1] + 12, notes[2] + 12, notes[1] + 12, notes[2], notes[1]]
        for i, m in enumerate(seq):
            k = min(int(.45 * SR), n - i * step); f = midi_hz(m + 12); seg = tone(f, k, (1, .35, .12)) * np.exp(-np.arange(k) / SR * 7)
            x[i * step:i * step + k] += seg.astype(np.float32)
        return x * level

    def lead(self, notes, level, bar_index):
        n = self.n + self.tail; x = np.zeros(n, np.float32); rng = random.Random(bar_index * 13 + 5); sc = self.m['scale']; step = self.n // 4
        for i in range(4):
            if rng.random() < .3: continue
            deg = rng.choice([0, 2, 4, 2, 4, 6]); m = self.root + 24 + sc[deg % 7]; k = min(int(step * rng.choice([1, 1, 2])), n - i * step)
            vib = np.sin(2 * np.pi * 5.5 * np.arange(k) / SR) * .004; t = np.arange(k) / SR
            seg = np.sin(2 * np.pi * midi_hz(m) * t * (1 + vib)) * env_adsr(k, .02, .1, .7, .15); x[i * step:i * step + k] += seg.astype(np.float32)
        return x * level

    def drums(self, kind, level, fill=False):
        n = self.n + self.tail; x = np.zeros(n, np.float32); s16 = self.n // 16
        def kick(at, a=1.0):
            k = int(.35 * SR); t = np.arange(k) / SR; f = 45 + 110 * np.exp(-t * 28); seg = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t * 7) * a
            x[at:at + k] += seg[:max(0, min(k, n - at))].astype(np.float32)
        def snare(at, a=.6):
            k = int(.22 * SR); t = np.arange(k) / SR; noise = bandpass(self.rng.standard_normal(k).astype(np.float32), 1200, 7000)
            seg = (noise * .9 + np.sin(2 * np.pi * 190 * t) * .4) * np.exp(-t * 18) * a; x[at:at + k] += seg[:max(0, min(k, n - at))].astype(np.float32)
        def hat(at, a=.18):
            k = int(.06 * SR); t = np.arange(k) / SR; noise = bandpass(self.rng.standard_normal(k).astype(np.float32), 7000, 16000)
            x[at:at + k] += (noise * np.exp(-t * 60) * a)[:max(0, min(k, n - at))].astype(np.float32)
        def tom(at, f0, a=.8):
            k = int(.5 * SR); t = np.arange(k) / SR; seg = np.sin(2 * np.pi * f0 * t * (1 - .2 * t)) * np.exp(-t * 6) * a; x[at:at + k] += seg[:max(0, min(k, n - at))].astype(np.float32)
        if kind == 'pop' or kind == 'edm':
            for b in range(4): kick(b * 4 * s16)
            for b in (1, 3): snare(b * 4 * s16, .55 if kind == 'pop' else .7)
            for i in range(16): hat(i * s16, .065 if i % 2 else .11) if kind == 'pop' or i % 4 == 2 else None
        elif kind == 'lofi':
            for at in (0, 7 * s16, 10 * s16): kick(at, .8)
            for b in (4, 12): snare(b * s16, .35)
            for i in range(0, 16, 2): hat(i * s16 + (s16 // 3 if i % 4 else 0), .09)
        elif kind == 'cinema':
            tom(0, 70, 1.0); tom(10 * s16, 90, .6)
            for i in range(0, 16, 4): hat(i * s16, .05)
        elif kind == 'epic':
            tom(0, 60, 1.1); tom(6 * s16, 80, .7); tom(8 * s16, 60, 1.0); snare(12 * s16, .5)
            for i in range(0, 16, 2): hat(i * s16, .06)
        if fill:
            for i in range(12, 16): snare(i * s16, .35 + .08 * (i - 12))
        return x * level

    def render_bar(self, section, degree, bar_index):
        fill = section in ('main', 'build') and bar_index % 8 == 7
        key = (section, degree, fill, bar_index % 8 if self.m['lead'] and section == 'main' else 0)
        if key in self.cache: return self.cache[key]
        notes = self.chord(degree); m = self.m; L = np.zeros(self.n + self.tail, np.float32); R = L.copy()
        lv = {'intro': (.55, 0, 0, 0, 0), 'build': (.5, .5, .25, 0, .45), 'main': (.45, .7, .32, .2, .7), 'break': (.6, .25, .3, 0, 0), 'outro': (.5, .3, .2, 0, .2)}[section]
        p = self.pad(notes, lv[0]); L += p; R += p
        if lv[1]: b = self.bass(notes, lv[1], [1, 0, 0, 1, 0, 0, 1, 0] if m['bpm'] < 100 else [1, 0, 1, 0, 1, 0, 1, 1]); L += b; R += b
        if lv[2] and m['arp']: a = self.arp(notes, lv[2]); L += a * .7; R += a * 1.0
        if lv[3] and m['lead']: ld = self.lead(notes, lv[3], bar_index); L += ld; R += ld * .8
        if lv[4] and m['drums']: d = self.drums(m['drums'], lv[4], fill); L += d; R += d
        self.cache[key] = (L, R); return L, R

def section_plan(bars):
    """intro → build → main ↔ break … → outro, for any number of bars."""
    if bars <= 4: return ['intro'] * max(1, bars - 1) + ['outro']
    plan = ['intro'] * 2 + ['build'] * 2; body = bars - 6; cycle = ['main'] * 8 + ['break'] * 4; k = 0
    while len(plan) < bars - 2: plan.append(cycle[k % len(cycle)]); k += 1
    return plan[:bars - 2] + ['outro'] * 2

def make_music(path, seconds, mood='cinematic', seed=7):
    syn = Synth(mood if mood in MOODS else 'cinematic', seed); bars = max(1, math.ceil(seconds / syn.bar)) + 1
    total = int(seconds * SR); out = np.zeros((2, bars * syn.n + syn.tail), np.float32); prog = syn.m['prog']
    for i, sec in enumerate(section_plan(bars)):
        L, R = syn.render_bar(sec, prog[i % len(prog)], i); s = i * syn.n; out[0, s:s + len(L)] += L; out[1, s:s + len(R)] += R
    out = out[:, :total]; fade = min(total, int(3 * SR)); out[:, -fade:] *= np.linspace(1, 0, fade); fin = min(total, int(.4 * SR)); out[:, :fin] *= np.linspace(0, 1, fin)
    peak = float(np.max(np.abs(out))) or 1.0; out *= .85 / peak
    write_wav(path, out); return {'mood': mood, 'bpm': syn.m['bpm'], 'key': syn.m['key'], 'seconds': seconds, 'bars': bars, 'unique_bars': len(syn.cache)}

def write_wav(path, stereo):
    data = (np.clip(stereo.T, -1, 1) * 32767).astype('<i2')
    with wave.open(str(path), 'wb') as w: w.setnchannels(2); w.setsampwidth(2); w.setframerate(SR); w.writeframes(data.tobytes())

# ---------- sound effects ----------
def sfx(kind, rng):
    if kind == 'whoosh':
        k = int(.55 * SR); t = np.arange(k) / SR; noise = rng.standard_normal(k).astype(np.float32); env = np.sin(np.pi * t / t[-1]) ** 2
        X = np.fft.rfft(noise); f = np.fft.rfftfreq(k, 1 / SR); X *= np.exp(-((f - 1800) / 1500) ** 2) + .3 * np.exp(-((f - 600) / 400) ** 2)
        return (np.fft.irfft(X, k) * env * 2.2).astype(np.float32)
    if kind == 'impact':
        k = int(1.6 * SR); t = np.arange(k) / SR; boom = np.sin(2 * np.pi * (40 + 60 * np.exp(-t * 9)) * t) * np.exp(-t * 2.8)
        hit = bandpass(rng.standard_normal(k).astype(np.float32), 80, 2500) * np.exp(-t * 14) * .5; return ((boom + hit) * .9).astype(np.float32)
    if kind == 'pop':
        k = int(.12 * SR); t = np.arange(k) / SR; return (np.sin(2 * np.pi * (900 - 2500 * t) * t) * np.exp(-t * 40) * .5).astype(np.float32)
    if kind == 'riser':
        k = int(2.5 * SR); t = np.arange(k) / SR; f = 200 + 1800 * (t / t[-1]) ** 2; noise = bandpass(rng.standard_normal(k).astype(np.float32), 2000, 9000) * .25
        return ((np.sin(2 * np.pi * np.cumsum(f) / SR) * .25 + noise) * (t / t[-1]) ** 2).astype(np.float32)
    if kind == 'shimmer':
        k = int(1.2 * SR); t = np.arange(k) / SR; return (sum(np.sin(2 * np.pi * f * t) for f in (1568, 2093, 2637)) * np.exp(-t * 3) * .12).astype(np.float32)
    raise ValueError(kind)

def sfx_events(timeline, scenes_by_id):
    ev = []
    for i, item in enumerate(timeline):
        st = scenes_by_id.get(item['id'], {}).get('style', '')
        if i > 0: ev.append(('whoosh', max(0, item['start'] - .3)))
        if st in ('title', 'countdown') : ev.append(('impact', item['start'] + .15))
        if st in ('listicle', 'infographic', 'timeline', 'compare', 'process'): ev.append(('pop', item['start'] + .35))
        if st in ('quote',): ev.append(('shimmer', item['start'] + .1))
    if len(timeline) > 2: ev.append(('riser', max(0, timeline[-1]['start'] - 2.4)))
    return ev

def make_sfx(path, seconds, events, seed=3):
    rng = np.random.default_rng(seed); total = int(seconds * SR) + SR; out = np.zeros(total, np.float32); cache = {}
    for kind, at in events:
        if kind not in cache: cache[kind] = sfx(kind, rng)
        s = int(at * SR); seg = cache[kind][:max(0, total - s)]; out[s:s + len(seg)] += seg
    out = out[:int(seconds * SR)]; peak = float(np.max(np.abs(out))) or 1.0
    write_wav(path, np.stack([out, out]) * (.8 / peak if peak > .8 else 1)); return len(events)

# ---------- final mix ----------
def finalize(video, out_dir, timeline, scenes, mood='cinematic', music=True, effects=True, music_volume=.5, has_voice=False, music_file=None):
    """Replace the master audio: scene audio (voice/clips) + continuous music ducked under voice + SFX."""
    out_dir = Path(out_dir); dur = float(probe(video)['format']['duration']); info = {'music': None, 'sfx': 0}
    inputs = ['-i', str(video)]; filters = []; mix = ['[0:a]aformat=sample_rates=44100:channel_layouts=stereo[v]']; labels = ['[v]']; idx = 1
    if music:
        mpath = Path(music_file) if music_file else out_dir / 'music.wav'
        if not music_file: info['music'] = make_music(mpath, dur, mood)
        else: info['music'] = {'file': str(music_file)}
        inputs += ['-stream_loop', '-1', '-i', str(mpath)]
        if has_voice:
            mix.append('[v]asplit=2[v][key]'); labels = ['[v]']
            mix.append(f'[{idx}:a]aformat=sample_rates=44100:channel_layouts=stereo,atrim=0:{dur:.3f},volume={music_volume}[m0]')
            mix.append('[m0][key]sidechaincompress=threshold=0.04:ratio=6:attack=25:release=450[m]')
        else:
            mix.append(f'[{idx}:a]aformat=sample_rates=44100:channel_layouts=stereo,atrim=0:{dur:.3f},volume={music_volume * 1.6}[m]')
        labels.append('[m]'); idx += 1
    if effects:
        spath = out_dir / 'sfx.wav'; info['sfx'] = make_sfx(spath, dur, sfx_events(timeline, {s['id']: s for s in scenes}))
        inputs += ['-i', str(spath)]; mix.append(f'[{idx}:a]volume=0.55[s]'); labels.append('[s]'); idx += 1
    if len(labels) == 1: return info
    mix.append(''.join(labels) + f'amix=inputs={len(labels)}:normalize=0:duration=first,loudnorm=I=-16:TP=-1.5:LRA=11,alimiter=limit=0.89,aresample=48000[a]')
    tmp = out_dir / 'final_mix.mp4'
    ff(*inputs, '-filter_complex', ';'.join(mix), '-map', '0:v:0', '-map', '[a]', '-c:v', 'copy', '-c:a', 'aac', '-b:a', '192k', '-t', f'{dur:.3f}', '-movflags', '+faststart', tmp)
    tmp.replace(video); return info
