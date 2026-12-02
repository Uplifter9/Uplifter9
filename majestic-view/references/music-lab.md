# Music Lab / quality / credits

The app has a local engine. `python app/server.py` → http://127.0.0.1:8790. Use the app's music or explainer mode. A configured AI director may generate lyrics or narration; otherwise provide lyrics/narration or an instrumental prompt. Local demo music is never Suno music. The app saves the actual source song as song.wav, and can send it to Audio Lab. Select stems, adjust gains, choose all/none, mix, transcribe an isolated stem to MIDI, edit and synthesize, then add the edited WAV to the selected original stems. Use MIDI audio as input to a new clip. If changing tempo, align edited and original stems manually; no automatic stretch alignment. Upload new files or select the generated song. The app's last rendered mix is reusable. CLI enables arbitrary selected paths and gains.

```
python scripts/audio_lab.py split song.wav output/stems --model htdemucs
python scripts/audio_lab.py to-midi output/stems/bass.wav output/bass.mid --engine basic_pitch
python scripts/audio_lab.py edit-midi output/bass.mid output/bass-edited.mid --transpose 12 --program 33
python scripts/audio_lab.py to-audio output/bass-edited.mid output/bass-edited.wav
python scripts/audio_lab.py mix output/remix.wav output/stems/vocals.wav output/stems/drums.wav output/stems/other.wav output/bass-edited.wav --gains 1 1 .8 .8
python scripts/music.py --audio output/remix.wav --out output/clip --topic Remix
```

Install `requirements-audio-models.txt` in a compatible Python 3.10/3.11 venv if you need Demucs/Basic Pitch; models download on first use where allowed. Demucs weights not bundled. htdemucs separates 4 stems, htdemucs_6s 6, with artifacts. Basic Pitch best on isolated pitched instruments. Mono fast method is only dominant-note extraction; not full polyphonic/drum/voice reconstruction. Built-in synth is a simple additive synthesizer; for better timbre install fluidsynth, provide a licensed SF2 through MV_SOUNDFONT and use CLI `--engine soundfont`. Local additive synth does not fully model all General MIDI timbres/pitch bends. Voice cannot be restored by MIDI. No neural transcription or Demucs weights verified in build runtime.

## Balances
Copy providers/routes.example.json to routes.local.json. Add `balances` entries for verified read-only calls; api uses GET and field paths, MCP needs read_only=true and actual tool name/schema, browser reads a configured selector in authorized persistent profile. The app polls every 60s, displays unavailable/error/stale rather than made-up balances. ElevenLabs GET /v1/user/subscription uses API key from environment; credit units vary. Suno has official OAuth MCP; configure a supported authenticated client or host bridge and discover exact credit tool/schema. Standalone client does not implement interactive OAuth provisioning itself. Cartesia/Meta/others need verified endpoint or permitted UI. Never assume a provider's website quota equals API quota. No credentials included. No live balances verified. Hard request cap applies only to external video generation calls; a provider may return more than one result or charge different amounts. Not a monetary spending cap. Source song duration may differ from target duration. A plan uses scene count rather than seconds or price. For a 20% plan and 20 scenes, up to 4 generated, subject to cap. Other scenes remain local. Quality preset affects local export resolution/FPS, not underlying provider plan or model.

## 3D
Local cinema3d uses CPU mesh projection/lighting and particle glow; Blender script creates a PBR scene with animated camera and renders PNGs. Install Blender externally; run `blender -b -t 4 -P scripts/blender_scene.py -- output/blender 120 24`, then `ffmpeg -framerate 24 -i output/blender/frame_%04d.png -c:v libx264 -pix_fmt yuv420p output/blender.mp4`. Import that clip. No Blender binary or rigged human assets included.
