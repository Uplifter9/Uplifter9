# Majestic View 2.1 — Verification report
Environment: Python 3.13, FFmpeg, Pillow, NumPy, pretty_midi, eSpeak and Playwright. No provider credentials used. No paid calls made.

| Test | Result |
|---|---|
| Existing unit tests + audio/budget/balance tests | 11/11 passed (including mono A4 detection, transpose, tempo, instrument, mix, API/MCP mocks, cap planning) |
| Music 3D procedural clip | 360×640, 24 fps, 20.020s; continuous audio; generated 15s hook; QA duration/resolution pass |
| Explainer multi-style with local English voice | 640×360, 24 fps, 16.041s; estimated timing, QA pass |
| Long import assembly | 640×360, 64.021s; repeats four input clips to test assembly, not unique film |
| Prior version app | Local HTTP job submitted and rendered a 5s MP4, status done, hook/reel output verified |
| v2.1 HTTP Audio Lab | Actual upload, audio→MIDI (3 notes), transpose +7, speed ×1.2, program 40, synthesis, selective mix, file downloads succeeded after fixing numpy scalar serialization |
| MIDI remix clip | Actual edited WAV rendered via code; vertical 360×640, 2.7s (short synthetic melody); fixed multiline title rendering |
| v2.1 balances | Endpoint responds with unavailable for missing credentials; mocked credit math tested, no live balances |
| v2.1 UI | Direct Chromium localhost navigation blocked by environment policy; screenshot is a local HTML preview, not evidence of a live external provider. API tests separate. |
| Demucs / Basic Pitch | Optional worker code included; no Demucs weights or Basic Pitch installed/verified. Real separation and polyphonic transcription not verified. |
| Blender | Script supplied; Blender unavailable, no Blender render verified |
| External providers | MCP/API/browser adapters supplied; no real authentication or generation with Suno, Meta AI or voice/video services verified. MCP SDK not installed. |
| Long/4K stress | Not tested; resource and duration limits apply |

Remaining limits: app is local single-user prototype, no public deployment or APK, no advanced DAW timeline/automatic time stretching. Local MIDI synthesis is intentionally simple and not equivalent to Suno. Hook is energy based, not semantic chorus detection. Prior cache, original cardboard build and Hebrew test remain verified in v1.1 report; no new Hebrew voice synthesis. Quality checks are structural, not comprehensive artistic evaluation.
