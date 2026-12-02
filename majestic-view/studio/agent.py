"""Deterministic production agent: preflight only; no automatic retry after submission."""
import os, importlib.util, shutil, asyncio
from urllib.parse import urlsplit
from contextlib import asynccontextmanager
from .media import public_url
SITES={'suno':'https://suno.com/create','meta':'https://www.meta.ai/','veo':'https://labs.google/fx/tools/flow','kling':'https://klingai.com/','grok':'https://grok.com/','runway':'https://app.runwayml.com/','minimax':'https://hailuoai.video/','midjourney':'https://www.midjourney.com/','sora':'https://sora.com/','elevenlabs':'https://elevenlabs.io/app','cartesia':'https://play.cartesia.ai/','elevenlabs_music':'https://elevenlabs.io/app','cartesia_music':'https://play.cartesia.ai/','pexels':'https://www.pexels.com/videos/'}
ORDER=('mcp','browser','api')
def installed(name):return importlib.util.find_spec(name) is not None
def readiness(config,provider,route):
    if route not in ORDER:return False,'Unknown route'
    from . import connections
    st=connections.service_state(provider)
    if route=='browser' and st.get('browser_connected'):
        return (True,'Connected in the studio browser') if installed('playwright') else (False,'Install Playwright')
    if route=='api' and provider in connections.SERVICES and connections.SERVICES[provider].get('env') and connections.has_key(provider) and config.get(provider,{}).get('api',{}).get('enabled'):
        return True,'API key stored; endpoint configured'
    spec=config.get(provider,{}).get(route,{})
    if route=='api' and provider in ('elevenlabs','cartesia'):
        p=provider.upper();return (True,'API credentials present; live call not tested') if os.getenv(p+'_API_KEY') and os.getenv(p+'_VOICE_ID') else (False,'API key and voice ID required')
    if route=='api' and provider=='elevenlabs_music':return (bool(os.getenv('ELEVENLABS_API_KEY')),'Requires ElevenLabs API key')
    if not spec.get('enabled'):return False,'Configure and enable route locally'
    if spec.get('type')!=route:return False,'Route type mismatch'
    if any(not os.getenv(e) for e in spec.get('headers_env',{}).values()):return False,'Missing environment credentials'
    if route=='mcp':
        if not installed('mcp'):return False,'Install MCP SDK'
        keys=['tool','result_field']+(['command'] if spec.get('transport','stdio')=='stdio' else ['url','allowed_hosts'])
    elif route=='browser':
        if not installed('playwright'):return False,'Install Playwright and Chromium'
        keys=['page_url','allowed_hosts','steps','download_selector']
    else:keys=['endpoint','allowed_hosts']+([] if spec.get('response_kind')=='bytes' else ['url_field'])
    for k in keys:
        v=spec.get(k)
        if not v or (isinstance(v,str) and v.startswith(('SET_','DISCOVER_'))):return False,'Missing verified '+k
    return True,'Configured; not a live connection test'
def choose(config,provider,route='auto'):
    if provider not in _sites():raise ValueError('Unknown provider')
    choices=ORDER if route=='auto' else (route,)
    for r in choices:
        ok,reason=readiness(config,provider,r)
        if ok:return r
    raise ValueError(f'{provider}: no ready {route} route. Configure MCP/browser/API or import media manually.')
def _sites():
    from . import connections
    d=dict(SITES); d.update({k:v.get('site') for k,v in connections.SERVICES.items() if v['kind'] in ('video','image','music','voice')}); return d
def catalog(config):
    return [{'provider':p,'browser_url':url,'routes':{r:{'ready':ok,'detail':why} for r in ORDER for ok,why in [readiness(config,p,r)]}} for p,url in _sites().items()]
def plan(config,p,kind):
    """Resolve routes before any external calls; preserve requested provider and cost gate."""
    p=dict(p); decisions=[]
    def resolve(provider,key):
        if p.get('authorized') is not True:raise PermissionError('Explicit external generation authorization required')
        route=choose(config,provider,p.get(key,'auto'));p[key]=route;decisions.append({'provider':provider,'route':route,'key':key})
    if kind=='production':
        if p.get('mode')=='music' and p.get('source')=='suno':resolve('suno','route')
        if p.get('mode')=='video' and p.get('voice') in ('elevenlabs','cartesia'):resolve(p['voice'],'voice_route')
        if p.get('meta_route'):resolve(p.get('video_provider','meta'),'meta_route')
        if not decisions:decisions.append({'provider':'local','route':'code'})
    elif kind=='extension':
        if p.get('action') in ('speech','music','soundtrack') and p.get('provider','local')!='local':
            provider=p['provider'];key=provider if p['action']=='speech' or provider=='suno' else provider+'_music';resolve(key,'route')
        else:decisions.append({'provider':'local','route':'code'})
    elif kind=='asset':
        provider=p['provider']; media_kind=p.get('kind','video')
        allowed={'speech':('elevenlabs','cartesia'),'music':('suno','elevenlabs_music','cartesia_music'),'video':('meta','veo','kling','grok','runway','minimax','midjourney','sora')}
        if provider not in allowed.get(media_kind,()):raise ValueError('Choose a compatible provider and media type')
        resolve(provider,'route')
    elif kind=='lab':decisions.append({'provider':'local','route':'code'})
    else:raise ValueError('Unknown workflow')
    return p,decisions
async def discover(config,provider):
    """List tools only. No external tool execution; local operator config is trusted."""
    if provider not in SITES:raise ValueError('Unknown provider')
    spec=config.get(provider,{}).get('mcp',{})
    if not spec.get('enabled') or not installed('mcp'):raise ValueError('Enable configured MCP and install SDK first')
    from mcp import ClientSession, StdioServerParameters
    if spec.get('transport','stdio')=='stdio':
        from mcp.client.stdio import stdio_client
        params=StdioServerParameters(command=spec['command'],args=spec.get('args',[]),env={k:os.environ[k] for k in ['PATH','HOME','SYSTEMROOT','TEMP','TMP']+spec.get('env_names',[]) if k in os.environ})
        async with stdio_client(params) as (r,w):
            async with ClientSession(r,w) as session:
                await session.initialize();result=await session.list_tools()
    else:
        from mcp.client.streamable_http import streamablehttp_client
        public_url(spec['url'],spec['allowed_hosts'])
        async with streamablehttp_client(spec['url'],headers={k:os.environ[v] for k,v in spec.get('headers_env',{}).items()}) as (r,w,_):
            async with ClientSession(r,w) as session:
                await session.initialize();result=await session.list_tools()
    return [{'name':t.name,'description':(t.description or '')[:1000],'inputSchema':t.inputSchema} for t in result.tools][:100]
