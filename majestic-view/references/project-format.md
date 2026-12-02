# Project JSON format

A project is a UTF-8 JSON object. Relative asset paths resolve against the project file. Only trusted local manifests; do not run unreviewed third-party manifests with network or subprocess permissions. See `examples/demo.json`.

| Field | Meaning |
|---|---|
| `title`, `brand`, `language` | metadata, overlay branding, e.g. he/en |
| `ratio` | `16:9`, `9:16`, `1:1`, `4:5` |
| `resolution` | short edge: 360/480/720/1080/1440/2160. 16:9 with 1080 gives 1920x1080; 9:16 gives 1080x1920. |
| `fps` | 24/25/30/60 |
| `style` | default style, overridden per scene |
| `voice` | object with `provider` (`none`, `local`, `elevenlabs`, `cartesia`), `voice_id`, `model_id`, `language`, `align` (`whisper` optional), `speed` (eSpeak) |
| `captions`, `burn_captions` | booleans, default true |
| `caption_mode` | `phrase` (default) or `word` (one word at a time) |
| `strict_duration` | reject too-long narration if true; otherwise extend shot |
| `music`, `procedural_music` | local audio or original synthetic ambient loop; default off |
| `scenes` | nonempty ordered array (up to 2000) |

Scene keys: `id` (ASCII stable identifier), `style` (explainer/cardboard/painted/3d/realistic/music/custom), `duration_seconds` (0.25–300), `title`, `subtitle`, `eyebrow`, `accent` (Pillow-valid color), `seed`, `values` (nonnegative explicit numeric data), `narration`, `voice` override, `voice_file`, `word_timestamps` (JSON file), `caption_text` (untimed fallback, full scene), `captions`, `image`, `clip`, `clip_start`, `clip_fit` (cover/contain), `clip_volume` (0–1, default 0), `music` override, `music_volume` (0–1), `procedural_music`, `media` (import spec). For realistic/custom, supply a clip or still. Do not combine `clip` and `image`; clip takes precedence. A clip shorter than requested is held on its last frame; set scene length deliberately, do not rely on freezes for meaningful footage. For an exact long soundtrack, mix externally after assembly, or use a single scene for up to 300s.

Timing file: `[ {"text":"שלום", "start":0.12, "end":0.65}, {"text":"עולם", "start":0.72, "end":1.1} ]` in scene-relative seconds. Use actual word timings. For silent scenes with captions use `caption_text`.

External media source: `{"type":"file","path":"assets/shot.mp4","rights":"user_owned"}` or the API/MCP/browser spec in examples. Direct authorized HTTPS: `{"type":"url","url":"https://cdn.example.com/shot.mp4","allowed_hosts":["cdn.example.com"],"rights":"licensed"}`. For image import include `"kind":"image"`. File acquisition cache keys include source file bytes; remote cache uses spec hash, use `--refresh-media` only when a new provider call is authorized.

Artifacts: each scene `segment.mp4`, `preview.jpg`, `scene.json`, optional `voice.wav`, cache metadata and imported file receipt. Root `master.mp4`, `final.mp4`, `captions.srt`, `report.json`, `concat.txt`. The manifest is your editorial source of truth. Keep separately versioned project copies for aspect ratios; use different output directories. Long-form script creation is performed by the host AI, not a built-in LLM in the Python engine.
