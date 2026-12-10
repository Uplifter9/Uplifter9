#!/usr/bin/env python3
"""
Piecewise time-warp of a native lip-sync clip onto the song's exact word timings.

A lip-sync engine (Genspark Seedance, Meta AI, Sync Labs...) returns a clip where the
singer mouths the phrase at the engine's own tempo. This script retimes the video,
segment by segment between matched words, so every word lands on the song's Whisper
timestamp. Output: a silent, forward-only clip exactly (end - start) seconds long,
ready to drop into the render timeline at speed 1.0.

Usage:
  python3 timewarp_lipsync.py --clip clip.mp4 --song-words whisper_transcript.json \
      --start 31.20 --end 36.20 --out clip_warped.mp4 [--clip-words clip_words.json]
      [--lang he] [--fps 30] [--soft 0.08] [--hard 0.25]

--song-words : analyze_audio.py whisper_transcript.json (segments with "words"),
               or a flat list of {"w","s","e"}; absolute song times.
--clip-words : words Whisper heard in the clip's own audio (clip-relative times).
               If omitted, the clip audio is transcribed with faster-whisper.
--soft       : speed change per piece above which a warning is printed (default 8%).
--hard       : speed change above which the clip is refused (default 25%): mouth
               motion would look wrong, so generate a new take instead.
"""

import argparse
import difflib
import json
import os
import re
import subprocess
import sys


def die(msg):
    sys.exit(f"TIMEWARP REFUSED: {msg}")


def norm(w):
    w = re.sub(r"[֑-ׇ]", "", w)  # strip Hebrew niqqud/cantillation
    return re.sub(r"[^\w]", "", w.lower())


def load_words(path):
    data = json.load(open(path, encoding="utf-8"))
    if data and isinstance(data[0], dict) and "words" in data[0]:
        data = [w for seg in data for w in seg["words"]]
    return [{"w": w["w"], "s": float(w["s"]), "e": float(w["e"])} for w in data]


def probe_duration(path):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                        "-of", "default=nk=1:nw=1", path], capture_output=True, text=True, check=True)
    return float(r.stdout.strip())


def transcribe_clip(path, lang):
    try:
        from faster_whisper import WhisperModel
    except ImportError:
        die("no --clip-words given and faster-whisper is not installed")
    model = WhisperModel("small", device="cpu", compute_type="int8")
    segs, _ = model.transcribe(path, language=lang, word_timestamps=True, vad_filter=True)
    return [{"w": w.word.strip(), "s": w.start, "e": w.end} for s in segs for w in (s.words or [])]


def build_anchors(clip_words, song_words, start, end, clip_dur):
    target = [w for w in song_words if w["s"] >= start - 0.05 and w["e"] <= end + 0.05]
    if not target:
        die(f"no song words between {start:.2f}s and {end:.2f}s")
    a = [norm(w["w"]) for w in clip_words]
    b = [norm(w["w"]) for w in target]
    sm = difflib.SequenceMatcher(None, a, b, autojunk=False)
    pairs, shot = [], end - start
    for blk in sm.get_matching_blocks():
        for k in range(blk.size):
            cw, tw = clip_words[blk.a + k], target[blk.b + k]
            src, dst = float(cw["s"]), float(tw["s"]) - start
            if 0 <= src <= clip_dur and 0 <= dst <= shot:  # ignore matches outside the clip/shot
                pairs.append((src, dst))
    matched = len(pairs)
    if matched < max(1, len(target) // 2):
        die(f"only {matched}/{len(target)} words matched: the clip does not sing this line")
    # anchors: clip start -> 0, each matched word onset, clip end -> shot length
    anchors = [(0.0, 0.0)] + sorted(pairs) + [(clip_dur, end - start)]
    clean = [anchors[0]]
    for src, dst in anchors[1:]:
        if src > clean[-1][0] + 0.04 and dst > clean[-1][1] + 0.04:
            clean.append((src, dst))
    if clean[-1] != anchors[-1]:  # make sure we end exactly at the shot length
        if len(clean) < 2:
            die("no usable alignment anchors")
        clean[-1] = anchors[-1]
    if len(clean) < 2:
        die("no usable alignment anchors")
    return clean, matched, len(target)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--clip", required=True)
    ap.add_argument("--song-words", required=True)
    ap.add_argument("--start", type=float, required=True)
    ap.add_argument("--end", type=float, required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--clip-words")
    ap.add_argument("--lang", default="he")
    ap.add_argument("--fps", type=int, default=30)
    ap.add_argument("--soft", type=float, default=0.08)
    ap.add_argument("--hard", type=float, default=0.25)
    a = ap.parse_args()
    if not 0 <= a.start < a.end:
        die(f"invalid shot interval {a.start}-{a.end}")
    if not 0 <= a.soft <= a.hard <= 0.5 or a.fps <= 0:
        die("invalid settings: need 0 <= soft <= hard <= 0.5 and fps > 0")

    clip_dur = probe_duration(a.clip)
    clip_words = load_words(a.clip_words) if a.clip_words else transcribe_clip(a.clip, a.lang)
    anchors, matched, total = build_anchors(clip_words, load_words(a.song_words), a.start, a.end, clip_dur)

    parts, labels, warnings = [], [], []
    for i, ((s0, d0), (s1, d1)) in enumerate(zip(anchors, anchors[1:])):
        factor = (d1 - d0) / (s1 - s0)  # >1 = slow down
        dev = abs(factor - 1)
        edge = i == 0 or i == len(anchors) - 2  # lead-in / tail: no lip motion, looser limit
        if dev > (1.0 if edge else a.hard):
            die(f"piece {i} ({s0:.2f}-{s1:.2f}s of clip) needs speed x{1 / factor:.2f}: "
                f"mouth motion would look wrong. Generate a new take closer to the song tempo.")
        if dev > a.soft and not edge:
            warnings.append(f"piece {i}: speed x{1 / factor:.2f}")
        parts.append(f"[0:v]trim=start={s0:.4f}:end={s1:.4f},setpts=(PTS-STARTPTS)*{factor:.6f}[p{i}]")
        labels.append(f"[p{i}]")
    shot = a.end - a.start
    graph = ";".join(parts) + f";{''.join(labels)}concat=n={len(labels)}:v=1:a=0," \
        f"fps={a.fps},trim=duration={shot:.4f},setpts=PTS-STARTPTS[v]"
    pending = a.out + ".pending.mp4"  # written aside and swapped in only after the check
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", a.clip, "-filter_complex", graph, "-map", "[v]",
                    "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "16", "-pix_fmt", "yuv420p",
                    pending], check=True)
    got = probe_duration(pending)
    if abs(got - shot) > 1.5 / a.fps:
        os.remove(pending)
        die(f"output is {got:.3f}s, expected {shot:.3f}s")
    os.replace(pending, a.out)
    print(f"WARPED {a.out}: {got:.2f}s, {matched}/{total} words anchored, {len(labels)} pieces"
          + (f", warnings: {'; '.join(warnings)}" if warnings else ""))


if __name__ == "__main__":
    main()
