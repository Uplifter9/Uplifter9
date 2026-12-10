#!/usr/bin/env python3
"""
Prepare one job folder for the free Colab lip-sync notebook (colab/free_lipsync_colab.ipynb).

Creates <jobs_dir>/<job_name>/video.mp4 and audio.wav:
  video.mp4 : the face clip, trimmed to the shot length (must be at least as long:
              the job is refused rather than looped, to keep zero repetition)
  audio.wav : the shot's slice of the vocal stem (or full mix), 16 kHz mono

Usage:
  python3 make_lipsync_job.py --face face_clip.mp4 --audio vocals.wav --start 31.2 --end 36.2 \
      --jobs-dir /path/to/Drive/lipsync_jobs --name shot_07
Then upload/sync the folder to Google Drive (MyDrive/lipsync_jobs/) and run the notebook.
"""

import argparse
import json
import os
import subprocess
import sys


def duration(path):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path],
                       capture_output=True, text=True, check=True)
    return float(r.stdout.strip())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--face", required=True)
    ap.add_argument("--audio", required=True)
    ap.add_argument("--start", type=float, required=True)
    ap.add_argument("--end", type=float, required=True)
    ap.add_argument("--jobs-dir", required=True)
    ap.add_argument("--name", required=True)
    a = ap.parse_args()
    if not 0 <= a.start < a.end <= duration(a.audio) + 0.001:
        sys.exit(f"JOB REFUSED: interval {a.start}-{a.end}s is outside the audio")
    if not a.name or a.name in (".", "..") or os.path.basename(a.name) != a.name or "\\" in a.name:
        sys.exit("JOB REFUSED: job name must be a plain folder name")
    shot = a.end - a.start
    if duration(a.face) + 1e-3 < shot:
        sys.exit(f"JOB REFUSED: face clip is {duration(a.face):.2f}s but the shot is {shot:.2f}s. "
                 "Looping would repeat motion: generate a longer face clip.")
    d, rev = os.path.join(a.jobs_dir, a.name), 1
    while os.path.exists(d):  # never overwrite an earlier job: take the next revision automatically
        rev += 1
        d = os.path.join(a.jobs_dir, f"{a.name}_r{rev}")
    os.makedirs(d)
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", a.face, "-t", f"{shot:.3f}", "-an",
                    "-c:v", "libx264", "-crf", "16", "-pix_fmt", "yuv420p", os.path.join(d, "video.mp4")], check=True)
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", f"{a.start:.3f}", "-i", a.audio, "-t", f"{shot:.3f}",
                    "-ac", "1", "-ar", "16000", os.path.join(d, "audio.wav")], check=True)
    with open(os.path.join(d, "status.json"), "w") as fh:
        json.dump({"status": "prepared", "duration": round(shot, 3)}, fh)
    print(f"JOB READY: {d} ({shot:.2f}s)")


if __name__ == "__main__":
    main()
