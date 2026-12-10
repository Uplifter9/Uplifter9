#!/usr/bin/env python3
"""
Analyze a song or narration before storyboarding.

Outputs (in <output_dir>):
  audio_profile.json      duration, BPM, beat grid, 0.5s energy curve, FX profile,
                          beat-snapped 45-60s Short window
  whisper_transcript.json word-level transcript with hallucinations removed
                          (only when faster-whisper is installed)

Accepts any audio/video file ffmpeg can read (wav/aac/mp3/mp4, mono or stereo).

Usage:
  python3 analyze_audio.py <input> <output_dir> [--lang he] [--vocals vocals.wav]
                           [--model small] [--short-len 52] [--no-transcribe]

--vocals: a separated vocal stem (e.g. Demucs htdemucs). Strongly recommended for
songs: Whisper runs on it, and it gates out words sung over silence.
"""

import argparse
import json
import os
import subprocess
import sys

import numpy as np

SR = 16000
HOP = 0.5  # energy-curve resolution (s)


def load_mono(path, sr=SR):
    """Decode any input to float32 mono at `sr` via ffmpeg (no WAV-format assumptions)."""
    cmd = ["ffmpeg", "-v", "error", "-i", path, "-ac", "1", "-ar", str(sr), "-f", "f32le", "-"]
    raw = subprocess.run(cmd, check=True, capture_output=True).stdout
    x = np.frombuffer(raw, dtype=np.float32)
    if x.size == 0:
        raise RuntimeError(f"No audio decoded from {path}")
    return x


def frame_rms(x, sr, win_s):
    win = max(1, int(sr * win_s))
    n = len(x) // win
    if n == 0:
        return np.array([float(np.sqrt(np.mean(x * x) + 1e-12))])
    return np.sqrt(np.mean(x[: n * win].reshape(n, win) ** 2, axis=1) + 1e-12)


def estimate_beats(x, sr):
    """Onset-envelope autocorrelation tempo (60-200 BPM) + phase-aligned beat grid.
    Uses librosa when installed (more robust); numpy fallback otherwise."""
    try:
        import librosa  # noqa: F401
        tempo, beats = librosa.beat.beat_track(y=x, sr=sr, units="time")
        tempo = float(np.atleast_1d(tempo)[0])
        return round(tempo, 1), [round(float(b), 3) for b in beats], "librosa"
    except Exception as exc:  # missing or broken librosa: approximate numpy fallback
        print(f"librosa unavailable/failed ({type(exc).__name__}); using numpy beat estimate")
    hop = 256
    n_fft = 1024
    n = 1 + (len(x) - n_fft) // hop
    if n < 8:
        return None, [], "too_short"
    # chunked STFT: constant memory for long songs
    chunks, last, win = [], None, np.hanning(n_fft)
    for j in range(0, n, 1024):
        idx = np.arange(n_fft)[None, :] + hop * np.arange(j, min(j + 1024, n))[:, None]
        mag = np.log1p(np.abs(np.fft.rfft(x[idx] * win, axis=1)))
        if last is not None:
            mag = np.vstack([last, mag])
        chunks.append(np.maximum(0.0, np.diff(mag, axis=0)).sum(axis=1))
        last = mag[-1:]
    flux = np.concatenate(chunks)
    flux = flux - np.convolve(flux, np.ones(16) / 16, mode="same")
    flux = np.maximum(flux, 0)
    fps = sr / hop
    if not np.any(flux > 1e-7):
        return None, [], "no_detectable_onsets"
    ac = np.fft.irfft(np.abs(np.fft.rfft(flux, n=2 * len(flux))) ** 2)[:len(flux)]  # O(n log n)
    lo, hi = int(fps * 60 / 200), int(fps * 60 / 60)
    if hi >= len(ac):
        return None, [], "too_short"
    bpm_lag = lo + int(np.argmax(ac[lo:hi]))
    tempo = 60.0 * fps / bpm_lag
    # pick phase with max onset energy
    phases = [flux[p::bpm_lag].sum() for p in range(bpm_lag)]
    p0 = int(np.argmax(phases))
    beats = [round((p0 + k * bpm_lag) / fps, 3) for k in range((len(flux) - p0) // bpm_lag + 1)]
    return round(tempo, 1), beats, "numpy"


def best_short_window(energy, duration, beats, short_len):
    short_len = float(min(max(45.0, short_len), 60.0, duration))
    steps = int(round(short_len / HOP))
    if len(energy) <= steps:
        return {"start": 0.0, "end": round(min(duration, short_len), 2)}
    csum = np.concatenate([[0.0], np.cumsum(energy)])
    scores = (csum[steps:] - csum[:-steps]) / steps
    start = float(np.argmax(scores)) * HOP
    if beats:  # snap start (and therefore end) to the nearest beat
        b = np.array(beats)
        start = float(b[np.argmin(np.abs(b - start))])
        start = min(start, max(0.0, duration - short_len))
    return {"start": round(start, 2), "end": round(min(duration, start + short_len), 2)}


def fx_profile(mean_rms, centroid, tempo):
    if mean_rms > 0.16 and centroid > 1800 and (tempo or 0) >= 125:
        return "psytrance_rock"
    if mean_rms > 0.12:
        return "pop_club"
    if centroid < 1200:
        return "chill_acoustic"
    return "cinematic"


def analyze(path, short_len):
    x = load_mono(path)
    duration = len(x) / SR
    energy = frame_rms(x, SR, HOP)
    spec = np.abs(np.fft.rfft(x[: min(len(x), SR * 30)] * np.hanning(min(len(x), SR * 30))))
    freqs = np.fft.rfftfreq(min(len(x), SR * 30), 1.0 / SR)
    centroid = float(np.sum(freqs * spec) / (np.sum(spec) + 1e-9))
    tempo, beats, bpm_engine = estimate_beats(x, SR)
    return {
        "source": os.path.basename(path),
        "duration": round(duration, 2),
        "bpm": tempo,
        "bpm_engine": bpm_engine,
        "beats": beats,
        "mean_rms": round(float(energy.mean()), 4),
        "peak_rms": round(float(energy.max()), 4),
        "mean_spectral_centroid_hz": round(centroid, 1),
        "suggested_fx_profile": fx_profile(float(energy.mean()), centroid, tempo),
        "suggested_short_window": best_short_window(energy, duration, beats, short_len),
        "energy_curve": [{"t": round(i * HOP, 2), "rms": round(float(v), 4)} for i, v in enumerate(energy)],
    }


def clean_words(segments, vocal_energy, vocal_floor):
    """Remove Whisper hallucinations:
    - segment with high no_speech_prob and low logprob
    - word sung over silence in the vocal stem (energy below floor)
    - the same word repeated more than 3 times in a row
    - low-probability word in a low-energy region
    """
    def energy_at(t0, t1):
        a, b = int(t0 / HOP), max(int(t0 / HOP) + 1, int(np.ceil(t1 / HOP)))
        seg = vocal_energy[a:b]
        return float(seg.max()) if len(seg) else 0.0

    out, removed = [], 0
    for seg in segments:
        if seg["no_speech_prob"] > 0.6 and seg["avg_logprob"] < -1.0:
            removed += len(seg["words"])
            continue
        kept, run_word, run = [], None, 0
        for w in seg["words"]:
            e = energy_at(w["s"], w["e"])
            norm = w["w"].strip(".,!?;:\"'").lower()
            run = run + 1 if norm == run_word else 1
            run_word = norm
            # repeated words are normal in songs ("yeah yeah yeah yeah"): only drop a long
            # repeat run where the vocal stem is weak, i.e. a likely hallucination loop
            if e < vocal_floor or (run > 3 and e < vocal_floor * 2) or (w["p"] < 0.4 and e < vocal_floor * 2):
                removed += 1
                continue
            kept.append(w)
        if kept:
            seg = dict(seg, words=kept, text=" ".join(w["w"] for w in kept),
                       start=kept[0]["s"], end=kept[-1]["e"])
            out.append(seg)
    return out, removed


def transcribe(path, lang, model_name, vocals):
    try:
        from faster_whisper import WhisperModel
    except ImportError:
        print("faster-whisper not installed: skipping transcript (pip install faster-whisper)")
        return None
    src = vocals or path
    model = WhisperModel(model_name, device="cpu", compute_type="int8")
    segments, _ = model.transcribe(src, language=lang, word_timestamps=True, vad_filter=True,
                                   condition_on_previous_text=False)
    raw = []
    for seg in segments:
        raw.append({
            "start": round(seg.start, 2), "end": round(seg.end, 2),
            "avg_logprob": round(seg.avg_logprob, 3), "no_speech_prob": round(seg.no_speech_prob, 3),
            "words": [{"w": w.word.strip(), "s": round(w.start, 2), "e": round(w.end, 2),
                       "p": round(w.probability, 3)} for w in (seg.words or [])],
        })
    ve = frame_rms(load_mono(src), SR, HOP)
    # energy gating is only meaningful on a vocal stem; on a full mix quiet sung words
    # could be mistaken for silence, so without --vocals only segment-level checks apply
    floor = float(np.percentile(ve, 20)) * 1.8 + 1e-4 if vocals else 0.0
    cleaned, removed = clean_words(raw, ve, floor)
    print(f"Whisper ({model_name}): {sum(len(s['words']) for s in cleaned)} words kept, {removed} removed as hallucination")
    if not vocals:
        print("No --vocals stem: energy-based hallucination filter was off. Prefer a Demucs vocal stem.")
    return cleaned


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("input")
    ap.add_argument("output_dir")
    ap.add_argument("--lang", default="he")
    ap.add_argument("--vocals", default=None)
    ap.add_argument("--model", default="small")
    ap.add_argument("--short-len", type=float, default=52.0)
    ap.add_argument("--no-transcribe", action="store_true")
    a = ap.parse_args()
    os.makedirs(a.output_dir, exist_ok=True)

    prof = analyze(a.input, a.short_len)
    with open(os.path.join(a.output_dir, "audio_profile.json"), "w") as f:
        json.dump(prof, f, indent=2)
    print(f"Profile: {prof['duration']}s, {prof['bpm']} BPM ({prof['bpm_engine']}), "
          f"fx={prof['suggested_fx_profile']}, short={prof['suggested_short_window']}")

    if not a.no_transcribe:
        tr = transcribe(a.input, a.lang, a.model, a.vocals)
        if tr is not None:
            with open(os.path.join(a.output_dir, "whisper_transcript.json"), "w") as f:
                json.dump(tr, f, indent=2, ensure_ascii=False)


if __name__ == "__main__":
    sys.exit(main())
