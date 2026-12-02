"""Optional trusted-local stdio MCP server. No arbitrary paths or paid execution by default."""
import json, os, sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
try:
    from mcp.server.fastmcp import FastMCP          # MCP Python SDK 1.x
except ModuleNotFoundError:
    from mcp.server.mcpserver import MCPServer as FastMCP   # SDK 2.x rename
from studio.pipeline import make_plan,render
from studio.core import safe_name
mcp=FastMCP('universal-ai-video-studio')
ROOT=Path(os.environ.get('STUDIO_WORKSPACE','./workspace')).resolve(); ROOT.mkdir(parents=True,exist_ok=True)
def confined(path):
    p=(ROOT/path).resolve()
    if not p.is_relative_to(ROOT): raise ValueError('Path outside configured workspace')
    return p
@mcp.tool()
def plan_video(project_path:str)->dict:
    """Validate a trusted local project JSON and estimate video parameters."""
    return make_plan(json.loads(confined(project_path).read_text(encoding='utf-8')))
@mcp.tool()
def render_video(project_path:str,output_name:str)->dict:
    """Render an existing, locally reviewed project. Paid providers disabled."""
    # Local operator controls workspace contents. Reject outbound imports in server mode.
    p=confined(project_path); data=json.loads(p.read_text(encoding='utf-8'))
    def asset(s,k):
        if s.get(k):
            a=(p.parent/s[k]).resolve()
            if not a.is_relative_to(ROOT): raise ValueError('Asset outside workspace')
    asset(data,'music'); asset(data,'master_audio')
    for s in data['scenes']:
        for k in ['clip','image','voice_file','word_timestamps','music']: asset(s,k)
        if s.get('media'): raise ValueError('Import external media via CLI first; use local clip/image in MCP render')
        if s.get('voice',{}).get('align',data.get('voice',{}).get('align'))=='whisper': raise ValueError('Use offline CLI alignment first')
    import contextlib
    with contextlib.redirect_stdout(sys.stderr):
        f=render(p,confined(safe_name(output_name)),False)
    return {'path':str(f),'report':json.loads((f.parent/'report.json').read_text())}
@mcp.tool()
def audio_to_midi(source:str,output_name:str,engine:str='mono')->dict:
    """Transcribe a local audio file in the workspace (mono fast or optional basic_pitch)."""
    from studio.audio_lab import midi_from_audio,info_midi
    out=confined(safe_name(output_name)+'.mid');midi_from_audio(confined(source),out,engine);return {'path':str(out),**info_midi(out)}
@mcp.tool()
def midi_remix(source:str,output_name:str,transpose:int=0,tempo:float=1,program:int|None=None)->dict:
    """Edit a MIDI and synthesize it locally; preserve original source."""
    from studio.audio_lab import edit_midi,midi_audio
    name=safe_name(output_name);mid=confined(name+'.mid');wav=confined(name+'.wav');edit_midi(confined(source),mid,transpose,tempo,program);midi_audio(mid,wav);return {'midi':str(mid),'audio':str(wav)}
@mcp.tool()
def mix_audio(sources:list[str],gains:list[float],output_name:str)->dict:
    """Mix selected local stems with gains; 1 is original level."""
    from studio.audio_lab import combine
    return {'audio':str(combine([confined(s) for s in sources],gains,confined(safe_name(output_name)+'.wav')))}
@mcp.tool()
def split_audio(source:str,output_name:str,model:str='htdemucs')->dict:
    """Separate local audio using installed Demucs. Model weights may need setup."""
    from studio.audio_lab import split
    return split(confined(source),confined(safe_name(output_name)),model)
def backend(path,settings=None):
    import urllib.request
    port=int(os.getenv('MV_PORT','8790'))
    if not 1<=port<=65535:raise ValueError('Invalid port')
    data=json.dumps(settings).encode() if settings is not None else None
    req=urllib.request.Request('http://127.0.0.1:'+str(port)+path,data=data,headers={'Content-Type':'application/json'} if data is not None else {})
    with urllib.request.urlopen(req,timeout=40) as response:return json.load(response)
@mcp.tool()
def agent_catalog()->list:
    """Show configured MCP/API/browser routes and direct provider websites. Start app/server.py first."""
    return backend('/api/agent/catalog')
@mcp.tool()
def agent_plan(kind:str,settings:dict)->dict:
    """Preflight production, extension, lab, or asset. No generation or credit spend."""
    return backend('/api/agent/plan',{'kind':kind,'settings':settings})
@mcp.tool()
def studio_submit(kind:str,settings:dict)->dict:
    """Submit an approved structured job to the local studio. Use production, extension, lab or asset. External spend needs explicit user authorization."""
    paths={'production':'/api/jobs','extension':'/api/extensions','lab':'/api/lab','asset':'/api/agent/asset'}
    return backend(paths[kind],settings)
@mcp.tool()
def studio_job(job_id:str)->dict:
    """Read persisted job progress and outputs."""
    import re
    if not re.fullmatch('[a-f0-9]{32}',job_id):raise ValueError('Invalid job ID')
    return backend('/api/jobs/'+job_id)
@mcp.tool()
def studio_readiness()->dict:
    """Inspect local model readiness and dependencies."""
    return backend('/api/readiness')
@mcp.tool()
def studio_credits()->list:
    """Read configured provider balance snapshots; unavailable providers remain unknown."""
    return backend('/api/balances')
@mcp.tool()
def studio_search_stock(query:str)->list:
    """Search authorized stock-video provider, if configured."""
    from urllib.parse import urlencode
    return backend('/api/stock/search?'+urlencode({'q':query}))
@mcp.tool()
def video_types()->dict:
    """List the studio's video types (formats), production modes (code / hybrid / generative), colour themes and AI video providers."""
    return backend('/api/formats')
@mcp.tool()
def prompt_plan(prompt:str,overrides:dict|None=None)->dict:
    """Turn one free-text request (Hebrew or English) into a production plan: detected type, length, ratio, mode,
    storyboard, chapters for long videos and blocking warnings. Nothing is rendered or charged.
    For a full script, put it after 'תסריט:' / 'script:' in the prompt. overrides may set format, seconds, ratio,
    mode, voice, theme, resolution, video_provider, route (auto|mcp|browser|api), generated_percent, max_generations."""
    return backend('/api/prompt/plan',{'prompt':prompt,'overrides':overrides or {}})
@mcp.tool()
def prompt_render(prompt:str,overrides:dict|None=None)->dict:
    """Start rendering the plan for this prompt; returns a job id for studio_job. Hybrid/generative modes or external
    voices need overrides.authorized=true, given only after the user explicitly approved spending credits."""
    return backend('/api/prompt/render',{'prompt':prompt,'overrides':overrides or {}})
@mcp.tool()
def agent_chat(message:str,video_id:str|None=None,overrides:dict|None=None)->dict:
    """Talk to the studio agent like the chat screen. Without video_id: produce a new full video from the request
    (write the full script yourself after 'תסריט:' for best results; sound and music are automatic). With video_id:
    edit that video ("תקצר את סצנה 2", "מוזיקה אפית", "בלי קריינות", "תעשה את זה 2 דקות"). Returns a job; poll studio_job.
    Hybrid/generative modes need overrides.authorized=true only after the user approved spending credits."""
    body={'message':message,'overrides':overrides or {}}
    if video_id:body['video_id']=video_id
    return backend('/api/agent/chat',body)
@mcp.tool()
def studio_connections()->dict:
    """Which AI models and creative services are connected (browser / MCP / API). No secrets are returned."""
    return backend('/api/connections')
if __name__=='__main__': mcp.run(transport='stdio')
