# Installation and portability

One core `SKILL.md` plus supporting files works as a portable instruction package. Actual installation and tool permissions differ. Unzip the package into a trusted project. Keep the directory name `universal-ai-video-studio`. Python >=3.10, FFmpeg with libx264 and libass, ffprobe, fonts supporting requested scripts (install DejaVu Sans or set STUDIO_FONT), optionally eSpeak for demo. Use a virtual environment: `python -m venv .venv`; activate; `pip install -r requirements.txt`. Optional `pip install -r requirements-optional.txt`; `python -m playwright install chromium`. Install FFmpeg/eSpeak via OS package manager. Windows/macOS users can use `python` or `python3` according to their setup. `doctor` detects installed tools but does not guarantee language/model support. No keys included. Do not store secrets in project JSON.

| Host | How to use |
|---|---|
| ChatGPT | Upload ZIP to a chat with file/code execution and ask it to read SKILL.md and execute in the writable sandbox; for repeated use install it in a skills-capable environment if your account supports it. Native plugins/Skills availability varies. A chat without execution/network cannot directly run this. Work or a local/remote render service may be used where available. |
| Claude Code | Place directory in `.claude/skills/universal-ai-video-studio/` and request the skill. Claude.ai custom skill upload if account supports it; execution/network access can differ. |
| Gemini CLI | Place in `.gemini/skills/universal-ai-video-studio/` or use its documented skill install command. |
| Google Antigravity | Place in `.agents/skills/universal-ai-video-studio/` in workspace; use its skill discovery. Global config differs by version; follow current docs. |
| Codex | Place in `.agents/skills/universal-ai-video-studio/` or use supported skill installer. |
| Gemini chat / Gem | Upload ZIP or add instruction text as context; use an actual code-enabled runtime or authorized external render service. A Gem instruction alone is not a local executable. |

The host agent writes project JSON, scripts and assets; Python does not itself call an LLM. Use host's own LLM, tool permissions and browser when available. This package is not a native installable plugin for every plan, and is not automatically persisted to account memory. No cloud deployment is included.

## Optional local bridge
Install `mcp` then use a client with stdio config (absolute paths):
```json
{"mcpServers":{"universal-ai-video-studio":{"command":"python","args":["/absolute/path/universal-ai-video-studio/scripts/mcp_server.py"],"env":{"STUDIO_WORKSPACE":"/absolute/path/reviewed-workspace"}}}}
```
The server exposes `plan_video` and `render_video` on reviewed local manifests. It disables paid generation and external imports; use CLI for those first. MCP package not available in the build runtime, so server is supplied but not runtime-verified. For remote clients, deploy a proper authenticated service separately (TLS, job queue, storage, per-user isolation, rate limits, quota, secrets, signed result URLs). No unauthenticated public endpoint.

Optional local HTTP bridge: set `STUDIO_WORKSPACE` and `STUDIO_API_TOKEN` (random >=24 chars), run `python scripts/http_server.py`, then `POST http://127.0.0.1:8765/plan` or `/render` with `Authorization: Bearer <token>` and `{"project":"demo"}` for `STUDIO_WORKSPACE/demo.json`. Server is local, synchronous, one render at a time, requires pre-reviewed manifests, no external acquisition, and does not serve files over HTTP. Use locally only; not production-safe for multi-tenant input.

References:
- https://developers.openai.com/plugins/concepts/skills
- https://platform.claude.com/docs/en/agents-and-tools/agent-skills/overview
- https://geminicli.com/docs/cli/creating-skills/
- https://codelabs.developers.google.com/getting-started-with-antigravity-skills
