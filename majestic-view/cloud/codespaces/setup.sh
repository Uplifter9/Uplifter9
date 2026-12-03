#!/usr/bin/env bash
# GitHub Codespaces: one-time setup (runs automatically when the codespace is created).
set -euo pipefail
sudo apt-get update -qq && sudo apt-get install -y -qq --no-install-recommends ffmpeg xvfb fonts-noto-core fonts-noto-color-emoji espeak-ng
pip install -q -r requirements.txt playwright edge-tts yt-dlp
python -m playwright install --with-deps chromium
