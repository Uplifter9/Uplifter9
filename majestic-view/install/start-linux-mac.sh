#!/usr/bin/env bash
set -e
cd "$(dirname "$0")/.."
command -v ffmpeg >/dev/null || { echo 'Install FFmpeg first'; exit 1; }
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
exec .venv/bin/python app/server.py
