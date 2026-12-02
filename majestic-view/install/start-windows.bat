@echo off
cd /d "%~dp0.."
where python >nul 2>&1 || (echo Install Python 3.11 first & pause & exit /b 1)
where ffmpeg >nul 2>&1 || (echo Install FFmpeg and add it to PATH & pause & exit /b 1)
if not exist .venv\Scripts\python.exe python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt || exit /b 1
start "Majestic View engine" .venv\Scripts\python.exe app\server.py
timeout /t 3 >nul
start "" http://127.0.0.1:8790
