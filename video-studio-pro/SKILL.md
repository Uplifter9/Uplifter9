---
name: video-studio-pro
description: Autonomous browser-first end-to-end production of real AI-animated music videos and social clips (9:16 Reels/Shorts/TikTok, 16:9 YouTube, 4:5, 1:1). Primary engines are live in the user's signed-in browser: Midjourney High Motion, Meta AI and Genspark Seedance v2. Kling, Hailuo, Abacus, HeyGen, EaseMate and the personal Ideogram MCP are backups only. Includes Whisper word sync, time-warped lip-sync, zero-repetition FFmpeg/OpenCV rendering, Hebrew RTL lightbulb captions and automated QA.
---

# Video Studio Pro (Browser-First Autonomous Production)

Produce complete, watermark-free AI music videos and social clips end to end, from **real AI-animated video clips generated live in the browser**, with audio-first analysis, word-level sync, zero-repetition editing and verified MP4 delivery.

## Ironclad rules

1. **Browser first, immediately.** The first production step is opening the live browser (Claude in Chrome on the user's own signed-in profile) and checking sign-in on every engine needed. Do not look for local or API shortcuts first. If no browser tool exists in this session, say so in one line and stop: the fix is running from the Claude app with Claude in Chrome connected, not a different pipeline.
2. **No Ken Burns / fake animation.** Never replace AI-animated clips with zoomed or panned stills, unless the user explicitly asks for a slideshow. If browser engines are blocked or down, switch only to another real AI video engine, or stop and tell the user.
3. **Zero repetition.** Every shot uses a unique clip played forward once: no loops, ping-pong, reverse or frozen frames. The renderer enforces this by SHA-256 and refuses otherwise; fix the storyboard or generate a new clip, never bypass.
4. **Full autonomy.** The brief is the approval for everything: prompts, Generate/Submit, credits within the budget cap, and temporary public sharing on Genspark to pull MP4s (set back to private after download when possible). Pause only for login/2FA/CAPTCHA: message the user once naming the site, keep working on other engines, return when solved. Never type or store passwords; never solve or bypass a CAPTCHA.
5. **Silent fallback.** On 0 credits, HTTP 402 / OUT_OF_CREDITS, server error or blocked download, move to the next engine, log it, and report it only in the final summary.
6. **Midjourney stop rule.** The user accepted Midjourney's ToS risk. On any warning, rate limit or ban notice: stop using Midjourney at once, tell the user, route its work elsewhere.
7. **Rights.** Only music, voices and faces the user owns or has rights to. No lip-sync of real famous people, no protected characters, no imitating a named artist's voice.

## Engines

### Audio source
- **Suno** (`suno.com/me`): title, duration, lyrics, audio from `cdn1.suno.ai/<uuid>.mp4`. For a new song: Custom mode, lyrics + 3–6 style tags; download both takes, keep the one `analyze_audio.py` scores better.
- **Drive / uploaded file.** Extract audio to `.m4a` (exact duration; raw AAC drifts).

### Primary (live browser)
- **Midjourney**: bulk distinct scenes. `--ar` = target ratio, `--chaos 35`, `--no text`; Animate → Auto → High Motion (~5.2 s). Direct MP4: `cdn.midjourney.com/video/<id>/0.mp4`.
- **Meta AI** (`meta.ai`): co-primary video and lip-sync, used alongside Midjourney.
- **Genspark Seedance v2**: full-face singing/speaking lip-sync and action. 720p, target ratio, 5 s, With Audio ON, frontal, mic below chin, mouth fully visible. MP4: Share → The whole project → Anyone with the link → Done, then `genspark.ai/api/designer2/serve/<agent_id>/assets/video/<file>.mp4`.
- Submit batches quickly across all engines, then make one short pass to collect finished URLs, so no browser call waits on a slow render.
- Balance: no engine gets more than 60% of scenes when a working alternative exists.

### Backup only (primary engines down, or user asks)
- **Kling, Hailuo/MiniMax, Abacus, HeyGen, EaseMate**: check credits first, skip silently at 0 or locked.
- **Ideogram MCP** (`https://ideogram-mcp.vercel.app/mcp`): its video tools are real AI video (Seedance / Kling). Always `dry_run: true` before a paid call; skip on HTTP 402.
- **Sync Labs / vidIQ**: run their quote / `quoteOnly` first; never pay twice for the same item.
- **Free lip-sync**: `make_lipsync_job.py` + `colab/free_lipsync_colab.ipynb` (LatentSync 1.5 → MuseTalk 1.5, Colab T4, then Kaggle) only after every hosted lip-sync engine failed. Wav2Lip is the very last resort and is named in the report.

## Formats and genres
- Formats (default `9x16`): `9x16` 1080×1920, `16x9` 1920×1080, `4x5` 1080×1350, `1x1` 1080×1080 (720-line variants for `quality: hd`), plus `2x3`, `3x4`, `21x9` or explicit `width`/`height`. FPS 24 / 30 / 60 via `fps` in the render config. Generate key scenes (lip-sync, CTA, product) natively in each ratio; reframe the rest subject-centred, never cropping a mouth in lip-sync.
- Music video: cuts on the beat; full video plus a 45–60 s Short from the peak window. Comedy: cut on the punch. Ad: hook in 2 s, clean CTA end card. Cinematic: 3–6 s shots, character sheet and reference images reused in every shot. Explainer: narration-paced, word-synced captions.

## Pipeline

0. **Resume first.** Look for the project's `production.json` in Google Drive (or the connected folder). If found, continue from it: generate only what is missing, render only unfinished parts, never pay twice. Update it after every step: brief, audio analysis, storyboard, each clip (engine, prompt, path, status), credits used, skip events, rendered formats.
1. **Analyze audio**: `python3 -I scripts/analyze_audio.py song.m4a analysis --lang he --vocals vocals.wav`. Separate vocals with Demucs (`htdemucs`) first. Output: BPM, beat grid, RMS energy, beat-snapped Short window, cleaned word timestamps. Check lyrics against the official text before captioning.
2. **Generate clips** in the browser engines above. Align every lip-sync take with `scripts/timewarp_lipsync.py` (warns above 8%, refuses above 25%; then generate a new take).
3. **Render**: `python3 -I scripts/render_music_video.py config_<fmt>.json`, one config per format. Memory-safe streaming, SHA-256 zero repetition, `focus_keyframes`, Hebrew RTL / English captions with lightbulb power words, strobe capped at 3 Hz, resumable 30 s parts (`parts_dir` on Drive, `--max-parts N` exits with `RESUME`), size ladder to `max_mb` (100, or 16 for WhatsApp) without ever cutting length. It runs ffprobe checks at the end and fails if any check does not pass.
4. **QA before delivery**:
   - Mechanical: `ffprobe` resolution, SAR 1:1, h264/yuv420p/aac, exact fps, duration ±0.1 s, size limit, faststart; full decode `ffmpeg -v error -xerror -i out.mp4 -f null -`.
   - Visual: a contact sheet, `ffmpeg -i out.mp4 -vf "fps=1/2,scale=360:-1,tile=6x6" -frames:v 1 sheet.png`, plus a frame mid-way through each lip-sync shot. Check: no watermarks, no gibberish text, no tofu boxes, captions inside safe zones and in the right direction, no lyrics during instrumentals, mouth visible.
   - Fix only the failing shot (next engine if needed) and re-run QA. Deliver only passing files.
5. **Deliver** with the environment's file tool (`SendUserFile`): all final MP4s named `<project>_<variant>_<fmt>.mp4`, plus a summary of 8 lines or fewer: files, engines used (scene count each), credits vs cap, skipped engines with a one-line reason each, open blockers.
