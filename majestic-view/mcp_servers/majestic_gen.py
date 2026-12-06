"""Majestic Gen MCP — an MCP server for video services that publish an official API but no official MCP server.

    python -m mcp_servers.majestic_gen --provider kling            # stdio (the engine starts it; or Claude Desktop / Claude Code)
    python -m mcp_servers.majestic_gen --provider luma --http      # Streamable HTTP on :8811/mcp, needs MV_MCP_TOKEN (Bearer)

Providers and the official APIs they call (keys come from the environment, never from the tool arguments):
  kling    Kling AI API      KLING_API_KEY (Bearer)  or  KLING_ACCESS_KEY + KLING_SECRET_KEY (JWT HS256, legacy keys)
           POST {KLING_API_BASE}/v1/videos/text2video | image2video  ->  data.task_id
           GET  …/{task_id}  ->  data.task_status (submitted|processing|succeed|failed), data.task_result.videos[0].url
  luma     Luma Dream Machine  LUMA_API_KEY (or LUMAAI_API_KEY)   POST https://api.lumalabs.ai/dream-machine/v1/generations (model ray-2)
           GET …/generations/{id} -> state (dreaming|completed|failed), assets.video
  grok     xAI Grok Imagine    XAI_API_KEY      POST https://api.x.ai/v1/videos/generations -> request_id
           GET https://api.x.ai/v1/videos/{request_id} -> status (done|failed|expired), video.url
  minimax  MiniMax Hailuo      MINIMAX_API_KEY  POST {MINIMAX_API_BASE}/v1/video_generation -> task_id
           GET /v1/query/video_generation?task_id= -> status, file_id ; GET /v1/files/retrieve?file_id= -> file.download_url
  veo      Google Veo (Gemini API)  GEMINI_API_KEY  POST https://generativelanguage.googleapis.com/v1beta/models/{model}:predictLongRunning
           GET …/v1beta/{operation} -> done, response.generateVideoResponse.generatedSamples[0].video.uri (download needs the key,
           so this server downloads it and hands back a file it serves / a local path for the engine)
Not here, honestly: Sora (OpenAI shut the Sora API down in Sept 2026), Midjourney, Udio, Meta (no public API) — browser route only.
Pika and Runway, fal, HeyGen… already have official MCP servers (see studio/mcp_presets.json).

Tools (same shape for every provider, so any MCP client can use them):
  generate_video(prompt, duration=5, aspect_ratio="16:9", image_url="")  -> {"task_id", "status"}
  get_task_status(task_id)  -> {"status": "running"|"succeeded"|"failed", "video_url"?, "local_file"?, "error"?}
  provider_info()  -> which API, which key is set (never the key itself)
"""
import argparse, base64, hashlib, hmac, json, os, re, secrets, threading, time, uuid
from pathlib import Path
from urllib.parse import quote

import requests

OUT = Path(os.getenv('MV_GEN_OUT', str(Path(__file__).resolve().parents[1] / 'workspace' / 'mcp-gen')))
UA = {'User-Agent': 'MajesticGenMCP/1.0'}
RATIOS = ('16:9', '9:16', '1:1', '4:3', '3:4', '21:9')


def _env(*names):
    for n in names:
        v = os.getenv(n)
        if v: return v
    return None


def _check(r, who):
    if r.status_code == 401 or r.status_code == 403: raise RuntimeError(f'{who}: המפתח נדחה ({r.status_code}). בדקו את המפתח ושיש גישת API בחשבון.')
    if r.status_code == 402: raise RuntimeError(f'{who}: אין מספיק קרדיטים בחשבון (402).')
    if r.status_code == 429: raise RuntimeError(f'{who}: יותר מדי בקשות (429). נסו שוב בעוד דקה.')
    if r.status_code >= 400: raise RuntimeError(f'{who}: שגיאה {r.status_code}: {r.text[:200]}')
    try: return r.json()
    except Exception: raise RuntimeError(f'{who}: תשובה לא צפויה')


# ---------------- providers ----------------
class Kling:
    name = 'Kling AI'; keys = ('KLING_API_KEY', 'KLING_ACCESS_KEY', 'KLING_SECRET_KEY')
    base = property(lambda s: (os.getenv('KLING_API_BASE') or 'https://api.klingai.com').rstrip('/'))

    def _auth(self):
        key = os.getenv('KLING_API_KEY')
        if key: return 'Bearer ' + key
        ak, sk = os.getenv('KLING_ACCESS_KEY'), os.getenv('KLING_SECRET_KEY')
        if not (ak and sk): raise RuntimeError('חסר מפתח: KLING_API_KEY, או KLING_ACCESS_KEY + KLING_SECRET_KEY')
        b = lambda d: base64.urlsafe_b64encode(json.dumps(d, separators=(',', ':')).encode()).rstrip(b'=')
        now = int(time.time()); head = b({'alg': 'HS256', 'typ': 'JWT'}) + b'.' + b({'iss': ak, 'exp': now + 1800, 'nbf': now - 5})
        return 'Bearer ' + (head + b'.' + base64.urlsafe_b64encode(hmac.new(sk.encode(), head, hashlib.sha256).digest()).rstrip(b'=')).decode()

    def create(self, prompt, duration, ratio, image):
        kind = 'image2video' if image else 'text2video'
        body = {'model_name': os.getenv('KLING_MODEL', 'kling-v2-6'), 'prompt': prompt, 'duration': '10' if duration > 7 else '5', 'mode': os.getenv('KLING_MODE', 'std')}
        if image: body['image'] = image
        else: body['aspect_ratio'] = ratio if ratio in ('16:9', '9:16', '1:1') else '16:9'
        d = _check(requests.post(f'{self.base}/v1/videos/{kind}', json=body, headers={**UA, 'Authorization': self._auth()}, timeout=60), 'Kling')
        if d.get('code') not in (0, None): raise RuntimeError('Kling: ' + str(d.get('message'))[:200])
        return kind + ':' + d['data']['task_id']

    def status(self, tid):
        kind, _, t = tid.partition(':')
        d = _check(requests.get(f'{self.base}/v1/videos/{kind}/{quote(t)}', headers={**UA, 'Authorization': self._auth()}, timeout=30), 'Kling')['data']
        st = str(d.get('task_status', '')).lower()
        if st in ('succeed', 'succeeded'): return {'status': 'succeeded', 'video_url': d['task_result']['videos'][0]['url']}
        if st == 'failed': return {'status': 'failed', 'error': d.get('task_status_msg', '')}
        return {'status': 'running'}


class Luma:
    name = 'Luma Dream Machine'; keys = ('LUMA_API_KEY', 'LUMAAI_API_KEY')
    url = 'https://api.lumalabs.ai/dream-machine/v1/generations'
    def _h(self):
        k = _env('LUMA_API_KEY', 'LUMAAI_API_KEY')
        if not k: raise RuntimeError('חסר מפתח: LUMA_API_KEY')
        return {**UA, 'Authorization': 'Bearer ' + k, 'Accept': 'application/json'}
    def create(self, prompt, duration, ratio, image):
        body = {'prompt': prompt, 'model': os.getenv('LUMA_MODEL', 'ray-2'), 'aspect_ratio': ratio if ratio in RATIOS + ('9:21',) else '16:9',
                'duration': '9s' if duration > 7 else '5s', 'resolution': os.getenv('LUMA_RESOLUTION', '720p')}
        if image: body['keyframes'] = {'frame0': {'type': 'image', 'url': image}}
        return _check(requests.post(self.url, json=body, headers=self._h(), timeout=60), 'Luma')['id']
    def status(self, tid):
        d = _check(requests.get(f'{self.url}/{quote(tid)}', headers=self._h(), timeout=30), 'Luma'); st = d.get('state')
        if st == 'completed': return {'status': 'succeeded', 'video_url': (d.get('assets') or {}).get('video')}
        if st == 'failed': return {'status': 'failed', 'error': d.get('failure_reason', '')}
        return {'status': 'running'}


class Grok:
    name = 'xAI Grok Imagine'; keys = ('XAI_API_KEY',)
    def _h(self):
        k = os.getenv('XAI_API_KEY')
        if not k: raise RuntimeError('חסר מפתח: XAI_API_KEY')
        return {**UA, 'Authorization': 'Bearer ' + k}
    def create(self, prompt, duration, ratio, image):
        body = {'model': os.getenv('XAI_VIDEO_MODEL', 'grok-imagine-video'), 'prompt': prompt, 'duration': int(max(1, min(15, round(duration)))), 'aspect_ratio': ratio, 'resolution': os.getenv('XAI_VIDEO_RESOLUTION', '720p')}
        if image: body['image'] = {'url': image}
        return _check(requests.post('https://api.x.ai/v1/videos/generations', json=body, headers=self._h(), timeout=60), 'xAI')['request_id']
    def status(self, tid):
        d = _check(requests.get(f'https://api.x.ai/v1/videos/{quote(tid)}', headers=self._h(), timeout=30), 'xAI'); st = d.get('status')
        if st == 'done': return {'status': 'succeeded', 'video_url': (d.get('video') or {}).get('url')}
        if st in ('failed', 'expired'): return {'status': 'failed', 'error': st}
        return {'status': 'running'}


class Minimax:
    name = 'MiniMax Hailuo'; keys = ('MINIMAX_API_KEY',)
    base = property(lambda s: (os.getenv('MINIMAX_API_BASE') or 'https://api.minimax.io').rstrip('/'))
    def _h(self):
        k = os.getenv('MINIMAX_API_KEY')
        if not k: raise RuntimeError('חסר מפתח: MINIMAX_API_KEY')
        return {**UA, 'Authorization': 'Bearer ' + k}
    def create(self, prompt, duration, ratio, image):
        body = {'model': os.getenv('MINIMAX_VIDEO_MODEL', 'MiniMax-Hailuo-02'), 'prompt': prompt, 'duration': 10 if duration > 8 else 6, 'resolution': os.getenv('MINIMAX_RESOLUTION', '768P')}
        if image: body['first_frame_image'] = image
        d = _check(requests.post(f'{self.base}/v1/video_generation', json=body, headers=self._h(), timeout=60), 'MiniMax')
        if (d.get('base_resp') or {}).get('status_code') not in (0, None): raise RuntimeError('MiniMax: ' + str(d['base_resp'].get('status_msg'))[:200])
        return d['task_id']
    def status(self, tid):
        d = _check(requests.get(f'{self.base}/v1/query/video_generation', params={'task_id': tid}, headers=self._h(), timeout=30), 'MiniMax')
        st = str(d.get('status', '')).lower()
        if st in ('success', 'succeeded') and d.get('file_id'):
            f = _check(requests.get(f'{self.base}/v1/files/retrieve', params={'file_id': d['file_id']}, headers=self._h(), timeout=30), 'MiniMax')
            return {'status': 'succeeded', 'video_url': (f.get('file') or {}).get('download_url')}
        if st in ('fail', 'failed'): return {'status': 'failed', 'error': str((d.get('base_resp') or {}).get('status_msg', ''))}
        return {'status': 'running'}


class Veo:
    name = 'Google Veo (Gemini API)'; keys = ('GEMINI_API_KEY', 'GOOGLE_API_KEY')
    base = 'https://generativelanguage.googleapis.com/v1beta'
    def _h(self):
        k = _env('GEMINI_API_KEY', 'GOOGLE_API_KEY')
        if not k: raise RuntimeError('חסר מפתח: GEMINI_API_KEY')
        return {**UA, 'x-goog-api-key': k}
    def create(self, prompt, duration, ratio, image):
        model = os.getenv('VEO_MODEL', 'veo-3.1-generate-preview')
        body = {'instances': [{'prompt': prompt}], 'parameters': {'aspectRatio': ratio if ratio in ('16:9', '9:16') else '16:9'}}
        return _check(requests.post(f'{self.base}/models/{quote(model)}:predictLongRunning', json=body, headers=self._h(), timeout=60), 'Veo')['name']
    def status(self, tid):
        if not re.fullmatch(r'[A-Za-z0-9/_.-]{5,200}', tid): raise RuntimeError('מזהה לא תקין')
        d = _check(requests.get(f'{self.base}/{tid}', headers=self._h(), timeout=30), 'Veo')
        if not d.get('done'): return {'status': 'running'}
        if d.get('error'): return {'status': 'failed', 'error': str(d['error'].get('message', ''))[:200]}
        uri = d['response']['generateVideoResponse']['generatedSamples'][0]['video']['uri']
        return {'status': 'succeeded', 'download': uri, 'download_headers': self._h()}   # needs the key -> fetched by this server


PROVIDERS = {'kling': Kling, 'luma': Luma, 'grok': Grok, 'minimax': Minimax, 'veo': Veo}
FILES = {}   # token -> path (served in HTTP mode)


def _fetch(url, headers):
    OUT.mkdir(parents=True, exist_ok=True); tok = secrets.token_urlsafe(18); path = OUT / f'{tok}.mp4'
    with requests.get(url, headers=headers, stream=True, timeout=(15, 300), allow_redirects=True) as r:
        r.raise_for_status(); n = 0
        with path.open('wb') as f:
            for ch in r.iter_content(65536):
                n += len(ch)
                if n > 500_000_000: raise RuntimeError('קובץ גדול מדי')
                f.write(ch)
    FILES[tok] = path; return tok, path


def build(provider, public_base=None):
    from mcp.server import MCPServer
    p = PROVIDERS[provider](); done = {}
    srv = MCPServer(f'majestic-gen-{provider}', instructions=f'Video generation through the official {p.name} API. Call generate_video, then poll get_task_status until succeeded.')

    @srv.tool()
    def generate_video(prompt: str, duration: int = 5, aspect_ratio: str = '16:9', image_url: str = '') -> str:
        """Generate a video from a text prompt (optionally from a first-frame image URL). Returns a task id to poll with get_task_status."""
        if not prompt.strip(): raise ValueError('prompt is empty')
        if image_url and not image_url.startswith('https://'): raise ValueError('image_url must be https')
        tid = p.create(prompt.strip()[:2500], float(duration), aspect_ratio if aspect_ratio in RATIOS else '16:9', image_url or None)
        return json.dumps({'task_id': f'{provider}:{tid}', 'status': 'queued'})

    @srv.tool()
    def get_task_status(task_id: str) -> str:
        """Check a generation task. When finished returns video_url (or local_file for the engine on this computer)."""
        pref, _, tid = task_id.partition(':')
        if pref != provider or not tid: raise ValueError('unknown task id')
        if task_id in done: return json.dumps(done[task_id])
        r = p.status(tid)
        if r.get('download'):
            tok, path = _fetch(r.pop('download'), r.pop('download_headers'))
            r['local_file'] = str(path)
            if public_base: r['video_url'] = f'{public_base.rstrip("/")}/files/{tok}.mp4'
        if r['status'] in ('succeeded', 'failed'): done[task_id] = r
        return json.dumps(r, ensure_ascii=False)

    @srv.tool()
    def provider_info() -> str:
        """Which official API this server calls and whether its key is configured (the key itself is never shown)."""
        return json.dumps({'provider': p.name, 'keys_set': [k for k in p.keys if os.getenv(k)]})
    return srv


def http_app(provider, token, public_base):
    """Streamable HTTP app with Bearer-token protection and a /files route for downloaded results."""
    from starlette.middleware.base import BaseHTTPMiddleware
    from starlette.responses import FileResponse, JSONResponse
    from starlette.routing import Route
    app = build(provider, public_base).streamable_http_app()

    async def files(request):
        tok = request.path_params['tok']; p = FILES.get(tok)
        return FileResponse(p, media_type='video/mp4') if p and p.is_file() else JSONResponse({'error': 'not found'}, 404)
    app.router.routes.append(Route('/files/{tok}.mp4', files))

    class Auth(BaseHTTPMiddleware):
        async def dispatch(self, request, call_next):
            if request.url.path.startswith('/files/'): return await call_next(request)   # unguessable one-off names
            if not hmac.compare_digest(request.headers.get('authorization', ''), 'Bearer ' + token): return JSONResponse({'error': 'unauthorized'}, 401)
            return await call_next(request)
    app.add_middleware(Auth)
    return app


def main():
    ap = argparse.ArgumentParser(description='Majestic Gen MCP server')
    ap.add_argument('--provider', required=True, choices=sorted(PROVIDERS)); ap.add_argument('--http', action='store_true')
    ap.add_argument('--host', default='127.0.0.1'); ap.add_argument('--port', type=int, default=8811)
    a = ap.parse_args()
    if not a.http: return build(a.provider).run('stdio')
    token = os.getenv('MV_MCP_TOKEN', '')
    if len(token) < 24: raise SystemExit('MV_MCP_TOKEN (24+ characters) is required for HTTP mode')
    import uvicorn
    uvicorn.run(http_app(a.provider, token, os.getenv('MV_PUBLIC_URL') or f'http://{a.host}:{a.port}'), host=a.host, port=a.port, log_level='warning')


if __name__ == '__main__':
    main()
