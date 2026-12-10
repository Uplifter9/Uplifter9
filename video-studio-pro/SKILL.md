---
name: ai-music-video-studio
description: Autonomous browser-first end-to-end production of real AI-animated music videos and social clips (9:16 Reels/Shorts/TikTok, 16:9 YouTube, 4:5, 1:1) using Midjourney High Motion, Meta AI unlimited video/lip-sync, and Genspark Seedance v2 as primary live browser engines (with Kling, Hailuo, Abacus, HeyGen, EaseMate, and personal Ideogram MCP only as secondary backups), plus Whisper word sync, piecewise time-warp lip-sync, zero-repetition FFmpeg/OpenCV rendering, Hebrew RTL lightbulb captions, and automated QA.
---

# AI Music & Video Studio (Browser-First Autonomous Production)

Produce complete, dynamic, watermark-free AI music videos and social clips **100% autonomously end-to-end**, using **real AI-animated video clips generated live in the browser** (`Midjourney High Motion`, `Meta AI`, `Genspark Seedance v2`) with audio-first analysis, exact word-level sync, strict zero-repetition editing, and verified MP4 delivery.

## Ironclad Rules (Non-Negotiable)

1. **Browser-First Real AI Video ALWAYS:** Start every video project by generating **real AI-animated video clips live in the browser** on **Midjourney** (`High Motion` 5.2s), **Meta AI** (unlimited video + lip-sync), and **Genspark Seedance v2** (`720p`, `With Audio ON` for native singing/speaking lip-sync).
2. **STRICT BAN on Ken Burns / Fake Still-Image Animation:** NEVER substitute zoomed/panned still images (`image_gen` + OpenCV/FFmpeg zoom/pan) for real AI-animated video clips unless the user explicitly asks for a slideshow/still-image edit. If browser engines are genuinely blocked or down, pivot only to another **real AI video engine** (or pause and inform the user).
3. **Zero Repetition:** Every shot in the timeline uses a unique video clip played forward-only (never looped, never ping-ponged, verified by SHA-256).
4. **Full Autonomy:** Pre-authorized to click `Generate` / `Submit`, enable temporary public sharing on Genspark (`Share -> Anyone with the link -> Done`), and choose creative visuals/camera choreography without asking for intermediate approvals. Only pause for unavoidable external security gates (password login, 2FA, CAPTCHA) if no working fallback exists.

## Primary Live Browser Engines (Use First)

### Audio Source
- **Suno (`suno.com/me`):** Fetch song title, duration, style, official lyrics, and original audio (`cdn1.suno.ai/<uuid>.mp4`).
- **Google Drive / Uploaded Audio / Built-in Music Gen:** Extract clean `.m4a` (MP4 container for exact duration) and analyze with `scripts/analyze_audio.py`.

### Primary Video & Lip-Sync Engines (Browser)
- **Midjourney (`midjourney.com` — Create / Imagine):** Primary bulk engine for 50–65+ distinct visual scenes in target aspect ratio (`--ar 9:16`, `16:9`, `4:5`, `1:1`, `--chaos 35`, no text) animated with **High Motion** (`~5.2s`, direct asset `cdn.midjourney.com/video/<id>/0.mp4`).
- **Meta AI (`meta.ai` — Create / Vibes):** Co-primary unlimited video generation and lip-sync engine; use heavily alongside Midjourney to keep marginal cost at `$0`.
- **Genspark AI Media Studio (`genspark.ai` — Seedance v2):** Primary native full-face singing/speaking lip-sync (`720p`, target ratio, `5s`, `With Audio ON`, front-facing with microphone below chin). Retrieve direct MP4 via `Share -> The whole project -> Anyone with the link -> Done` (`genspark.ai/api/designer2/serve/<agent_id>/assets/video/<file>.mp4`), then align to exact song words with `scripts/timewarp_lipsync.py`.

### Additional Browser Engines (Use Actively)
- **Kling AI, Hailuo (MiniMax), Abacus.AI, HeyGen, EaseMate (and Grok Imagine Video when available):** Use actively via the live browser alongside the primary engines to maximize variety and credit balance. Check credits first; skip silently if 0 or locked.

### Emergency Fallback Only
- **Personal Ideogram MCP (`https://ideogram-mcp.vercel.app/mcp`):** Emergency / explicit-request only (when user explicitly asks for Ideogram/API, needs a flagship still `ideogram-4-6`, or all browser video engines are unavailable/blocked). Always check `dry_run: true` before paid video calls (`seedance-2-image-to-video` `480p` `$0.35`) and pivot immediately on HTTP `402`.
- **Free Colab Lip-Sync Fallback (`scripts/make_lipsync_job.py` + `colab/free_lipsync_colab.ipynb`):** Last resort (LatentSync 1.5 → MuseTalk 1.5 on T4 GPU) only if all hosted lip-sync engines fail.

## Supported Genres & Social Formats

- **Genres:** Music videos (Full + 45–60s beat-snapped viral Short), comedy/parody skits, commercials/trailers, cinematic stories, and narrated explainers (local Chatterbox ONNX + Phonikud Hebrew TTS at `0.88x–0.92x`, ElevenLabs/Cartesia fallback).
- **Formats (default `9x16`):** `9x16` Reels/Shorts/TikTok (`720×1280` / `1080×1920`), `16x9` YouTube/X/LinkedIn (`1280×720` / `1920×1080`), `4x5` Feed (`720×900` / `1080×1350`), `1x1` Square (`720×720` / `1080×1080`), plus `2x3`, `3x4`, `21x9`, and `4K` in `profiles.json`. Match requested FPS (`24`/`30`/`60`).

## Production Pipeline & Bundled Scripts

1. **Analyze Audio (`scripts/analyze_audio.py`):** Extract BPM, beat grid, RMS energy curve, beat-snapped Short window, and Whisper word timestamps (`--vocals` stem if available; always verify lyrics against official text/SRT before captions).
2. **Generate Real AI Clips in Browser:** Queue unique scenes across Midjourney High Motion, Meta AI, and Genspark Seedance v2; pull direct watermark-free MP4s; align lip-sync takes with `scripts/timewarp_lipsync.py`.
3. **Render (`scripts/render_music_video.py`):** Streaming memory-safe renderer enforcing zero repetition (SHA-256), `focus_keyframes`, Hebrew RTL / English bottom captions with lightbulb power-word glow, resumable `part_seconds: 30` chunks, `<100 MB` (`<16 MB` WhatsApp) size ladder, and dual Full + Short outputs for music videos.
4. **Mandatory Mechanical + Visual QA (`scripts/verify_delivery.py`):** Verify resolution, `SAR 1:1`, `H.264/yuv420p/AAC`, exact FPS, `faststart`, full decode (`ffmpeg -xerror`), SHA-256 uniqueness, and inspect a visual contact sheet (crisp readable font with zero tofu boxes, safe zones, zero watermarks, zero lyrics during instrumentals) before presenting via `google:show_file`.
