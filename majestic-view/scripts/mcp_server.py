"""Optional trusted-local stdio MCP server. No arbitrary paths or paid execution by default."""
import json, os, sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from mcp.server.fastmcp import FastMCP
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
if __name__=='__main__': mcp.run(transport='stdio')
