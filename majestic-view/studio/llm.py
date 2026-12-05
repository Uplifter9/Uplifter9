"""AI model connector — writes storyboards, interprets chat edits, and drives the autonomous browser.

Providers:
  claude      — official Anthropic SDK, default model claude-opus-5-5, structured JSON output,
                server-side refusal fallback ("default").
  openai      — ChatGPT models via api.openai.com (chat completions, JSON mode).
  gemini      — Google Gemini via its OpenAI-compatible endpoint (free tier available with an AI Studio key).
  grok        — xAI via api.x.ai (OpenAI-compatible).
  openrouter  — many models via openrouter.ai (OpenAI-compatible).
  ollama      — local models via http://127.0.0.1:11434 (free, runs on your computer).
API usage is billed by each provider separately from consumer subscriptions (ChatGPT Plus, Claude Pro,
Gemini Advanced, SuperGrok). Free options: Ollama (local), Gemini free tier, or use the studio from a
subscription app through MCP (Claude Desktop / Claude Code) instead of an API key.
"""
import json, os, re
import requests
from . import connections

OPENAI_COMPAT = {
    'openai': ('https://api.openai.com/v1/chat/completions', 'OPENAI_API_KEY', 'gpt-4.1-mini'),
    'gemini': ('https://generativelanguage.googleapis.com/v1beta/openai/chat/completions', 'GEMINI_API_KEY', 'gemini-2.5-flash'),
    'grok': ('https://api.x.ai/v1/chat/completions', 'XAI_API_KEY', 'grok-4'),
    'openrouter': ('https://openrouter.ai/api/v1/chat/completions', 'OPENROUTER_API_KEY', 'anthropic/claude-sonnet-4.5'),
    'ollama': (os.getenv('OLLAMA_URL', 'http://127.0.0.1:11434') + '/v1/chat/completions', None, 'llama3.1'),
}
DEFAULT_MODELS = {'claude': 'claude-opus-5-5', **{k: v[2] for k, v in OPENAI_COMPAT.items()}, 'chatgpt': '', 'codex': '', 'claude_code': '', 'agy': '', 'grok_cli': '', 'qwen': ''}
CLI_MAP = {'codex': 'codex', 'claude_code': 'claude_code', 'agy': 'agy', 'grok_cli': 'grok', 'qwen': 'qwen'}
if os.getenv('MV_OLLAMA_MODEL'): OPENAI_COMPAT['ollama'] = (OPENAI_COMPAT['ollama'][0], None, os.environ['MV_OLLAMA_MODEL']); DEFAULT_MODELS['ollama'] = os.environ['MV_OLLAMA_MODEL']

class LLMUnavailable(RuntimeError): pass

def active():
    """(provider, model) of the connected AI model, or (None, None)."""
    cfg = connections.get().get('llm') or {}
    p = cfg.get('provider')
    if p == 'chatgpt' or (not p and os.getenv('MV_DEFAULT_BRAIN', 'chatgpt') == 'chatgpt'):
        from . import siwc
        st = siwc.public_status()
        if st['signed_in'] and st['plan_enabled'] and st['model']: return 'chatgpt', st['model']
        if p == 'chatgpt': return None, None
    if not p: return None, None
    if p in CLI_MAP:
        from . import cli_agents
        return (p, CLI_MAP[p]) if cli_agents.available(CLI_MAP[p]) else (None, None)
    if p != 'ollama' and not connections.has_key(p): return None, None
    return p, cfg.get('model') or DEFAULT_MODELS.get(p)

def available(): return active()[0] is not None

def _extract_json(text):
    """Model / chat-app replies: fenced or surrounded JSON, Hebrew abbreviations with raw quotes, trailing commas… (see loosejson)."""
    from .loosejson import loads
    return loads(text)

def complete_json(system, user, schema=None, max_tokens=16000, provider=None, model=None):
    """Ask the active model for one JSON object. Raises LLMUnavailable if nothing is connected."""
    p, m = (provider, model) if provider else active()
    if not p: raise LLMUnavailable('לא חובר מודל בינה מלאכותית')
    m = m or DEFAULT_MODELS[p]
    if p == 'chatgpt':  # ChatGPT plan via Sign in with ChatGPT (Responses API, store:false, stream:true)
        from . import siwc
        text = siwc.respond(system + '\nReturn only one valid JSON object, no markdown.' + (('\nJSON schema: ' + json.dumps(schema, ensure_ascii=False)) if schema else ''), user, m or None)
        return _extract_json(text)
    if p in CLI_MAP:   # official agent CLI on the user's subscription login
        from . import cli_agents
        prompt = system + '\nReturn only one valid JSON object, no markdown, no tools.' + (('\nJSON schema: ' + json.dumps(schema, ensure_ascii=False)) if schema else '') + '\n\nINPUT:\n' + user
        return _extract_json(cli_agents.run(CLI_MAP[p], prompt))
    if p == 'claude':
        import anthropic
        client = anthropic.Anthropic()  # reads ANTHROPIC_API_KEY loaded from the connection store
        kwargs = dict(model=m, max_tokens=max_tokens, system=system, messages=[{'role': 'user', 'content': user}])
        if schema: kwargs['output_config'] = {'format': {'type': 'json_schema', 'schema': schema}}
        try:
            resp = client.beta.messages.create(betas=['server-side-fallback-2026-07-01'], fallbacks='default', **kwargs)
        except anthropic.BadRequestError:
            resp = client.messages.create(**kwargs)  # older accounts/models without the fallback beta
        if resp.stop_reason == 'refusal': raise RuntimeError('המודל סירב לבקשה')
        text = ''.join(b.text for b in resp.content if b.type == 'text')
        return json.loads(text) if schema else _extract_json(text)
    url, env, _ = OPENAI_COMPAT[p]
    headers = {'Content-Type': 'application/json'}
    if env: headers['Authorization'] = f'Bearer {os.environ[env]}'
    body = {'model': m, 'messages': [{'role': 'system', 'content': system + '\nReturn only valid JSON.'}, {'role': 'user', 'content': user}],
            'response_format': {'type': 'json_object'}, 'max_tokens': min(max_tokens, 16000)}
    r = requests.post(url, headers=headers, json=body, timeout=300)
    if r.status_code == 400 and 'response_format' in r.text:
        body.pop('response_format'); r = requests.post(url, headers=headers, json=body, timeout=300)
    r.raise_for_status()
    return _extract_json(r.json()['choices'][0]['message']['content'])

def test(provider, model=None):
    if provider == 'chatgpt' or provider in CLI_MAP:
        out = complete_json('You are a connection test.', 'Reply with {"ok": true}.', None, max_tokens=2000, provider=provider, model=model)
        return bool(out.get('ok'))
    out = complete_json('You are a connection test.', 'Reply with {"ok": true}.', {'type': 'object', 'properties': {'ok': {'type': 'boolean'}}, 'required': ['ok'], 'additionalProperties': False} if provider == 'claude' else None,
                        max_tokens=2000, provider=provider, model=model)
    return bool(out.get('ok'))

# ---------- storyboard ----------
STYLES_FOR_LLM = ['title', 'aurora', 'kinetic', 'infographic', 'listicle', 'quote', 'kenburns', 'lyrics', 'news', 'timeline', 'compare', 'countdown', 'illustration', 'process', 'cinema3d', 'cardboard', 'painted']
SCENE_SCHEMA = {
    'type': 'object', 'additionalProperties': False,
    'required': ['style', 'title', 'subtitle', 'narration', 'values', 'labels', 'unit', 'items', 'image_query', 'scene_kind', 'generate_prompt'],
    'properties': {
        'style': {'type': 'string', 'enum': STYLES_FOR_LLM}, 'title': {'type': 'string'}, 'subtitle': {'type': 'string'}, 'narration': {'type': 'string'},
        'values': {'type': 'array', 'items': {'type': 'number'}}, 'labels': {'type': 'array', 'items': {'type': 'string'}}, 'unit': {'type': 'string'},
        'items': {'type': 'array', 'items': {'type': 'string'}}, 'image_query': {'type': 'string'}, 'scene_kind': {'type': 'string'}, 'generate_prompt': {'type': 'string'}}}
BOARD_SCHEMA = {'type': 'object', 'additionalProperties': False, 'required': ['title', 'mood', 'scenes'],
                'properties': {'title': {'type': 'string'}, 'mood': {'type': 'string'}, 'scenes': {'type': 'array', 'items': SCENE_SCHEMA}}}

BOARD_SYSTEM = """You are the director of Majestic View, a video studio. Write a complete storyboard as JSON.
Rules:
- Output valid JSON only. Inside strings never use a plain double quote: write Hebrew abbreviations with ״ (צה״ל, ארה״ב) or escape it.
- Write titles, subtitles, narration and labels in the requested language (Hebrew by default). Narration is what the voice says; keep each scene to 1–2 sentences.
- Pick a style per scene from the enum. Use infographic only with real numbers you are sure of (values + labels, unit like "%"); timeline items must start with a year; process items are short steps; compare uses items as "left|right" pairs.
- illustration = painted landscape scene; set scene_kind to one of sea, mountains, city, forest, desert, space, snow, rain, field.
- kenburns = real photo; set image_query to a short ENGLISH search query for a free photo.
- generate_prompt = an ENGLISH cinematic prompt for an AI video generator (used in hybrid/generative modes): subject, action, camera, light; no text in frame.
- Unused fields: empty string or empty array. Never invent statistics, quotes or facts; if unsure, describe instead of citing numbers.
- mood is one of: cinematic, epic, upbeat, corporate, electronic, lofi, ambient, calm, playful, dramatic.
- Vary styles so the video stays visually interesting; first scene is an opening title, last scene a closing line."""

def storyboard(request_text, settings, scenes_wanted, chapter=None):
    user = json.dumps({'request': request_text, 'video_type': settings.get('format'), 'language': settings.get('language', 'he'),
                       'total_seconds': settings.get('seconds'), 'scene_count': scenes_wanted, 'mode': settings.get('mode'),
                       'chapter': chapter, 'user_script': settings.get('script') or None}, ensure_ascii=False)
    out = complete_json(BOARD_SYSTEM, user, BOARD_SCHEMA, max_tokens=32000)
    scenes = [s for s in out.get('scenes', []) if isinstance(s, dict) and s.get('style') in STYLES_FOR_LLM]
    if not scenes: raise RuntimeError('המודל לא החזיר סצנות')
    return {'title': str(out.get('title', ''))[:200], 'mood': str(out.get('mood', '')), 'scenes': scenes}

def chapter_outline(request_text, settings, chapters):
    schema = {'type': 'object', 'additionalProperties': False, 'required': ['title', 'chapters'],
              'properties': {'title': {'type': 'string'}, 'chapters': {'type': 'array', 'items': {'type': 'string'}}}}
    out = complete_json('You plan long videos. Return a title and exactly the requested number of chapter titles, in the requested language. No invented facts.',
                        json.dumps({'request': request_text, 'language': settings.get('language', 'he'), 'chapters': chapters}, ensure_ascii=False), schema, max_tokens=8000)
    return out.get('title', ''), [str(c) for c in out.get('chapters', [])][:chapters]

# ---------- chat edits ----------
EDIT_SCHEMA = {'type': 'object', 'additionalProperties': False, 'required': ['reply', 'operations'],
               'properties': {'reply': {'type': 'string'}, 'operations': {'type': 'array', 'items': {
                   'type': 'object', 'additionalProperties': False, 'required': ['op', 'scene', 'field', 'value'],
                   'properties': {'op': {'type': 'string', 'enum': ['set_scene', 'delete_scene', 'insert_scene', 'set_global', 'restyle_all', 'set_length']},
                                  'scene': {'type': 'integer'}, 'field': {'type': 'string'}, 'value': {'type': 'string'}}}}}}
EDIT_SYSTEM = """You edit an existing video project from a chat instruction. Return operations:
- set_scene: scene (1-based), field in [title, subtitle, narration, style, duration_seconds, image_query, scene_kind], value as string.
- delete_scene: scene. insert_scene: scene = position (1-based), field "narration", value = text (style aurora unless the text suggests otherwise).
- set_global: field in [mood, music, sfx, voice, voice_gender, ratio, theme, resolution, language], value (music/sfx "on"/"off"; voice "edge"/"none"/"local").
- restyle_all: value = style for all middle scenes. set_length: value = seconds for the whole video.
reply: one short sentence in the user's language describing the change."""

def plan_edits(instruction, project):
    brief = {'title': project.get('title'), 'audio': project.get('audio'), 'voice': project.get('voice'), 'ratio': project.get('ratio'),
             'scenes': [{'n': i + 1, 'style': s.get('style'), 'title': s.get('title', ''), 'narration': s.get('narration', '')[:200], 'seconds': s.get('duration_seconds')} for i, s in enumerate(project['scenes'][:300])]}
    return complete_json(EDIT_SYSTEM, json.dumps({'instruction': instruction, 'project': brief}, ensure_ascii=False), EDIT_SCHEMA, max_tokens=8000)
