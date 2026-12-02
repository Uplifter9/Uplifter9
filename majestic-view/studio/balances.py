"""Read-only quota snapshots; never invent balances or normalize unrelated credits."""
import os,time,asyncio,math,threading
from datetime import datetime,timezone
from .media import request,get_field,mcp_call,public_url
CACHE={};LOCK=threading.Lock()
PROVIDERS=('suno','meta','elevenlabs','cartesia','veo','kling','grok','runway','minimax','midjourney','sora')
def stamp():return datetime.now(timezone.utc).isoformat()
def balance_one(name,spec):
    if name=='elevenlabs' and not spec and os.getenv('ELEVENLABS_API_KEY'):
        spec={'enabled':True,'type':'api','endpoint':'https://api.elevenlabs.io/v1/user/subscription','allowed_hosts':['api.elevenlabs.io'],'headers_env':{'xi-api-key':'ELEVENLABS_API_KEY'},'used_field':'character_count','limit_field':'character_limit','unit':'subscription credits'}
    if not spec or not spec.get('enabled'):return {'provider':name,'state':'unavailable','reason':'No authorized balance endpoint configured','checked_at':stamp()}
    typ=spec.get('type','api')
    if typ=='api':data=request('GET',spec['endpoint'],spec['allowed_hosts'],{k:os.environ[v] for k,v in spec.get('headers_env',{}).items()}).json()
    elif typ=='mcp':
        if spec.get('read_only') is not True:raise ValueError('Explicitly verify read-only MCP tool')
        data=asyncio.run(asyncio.wait_for(mcp_call(spec),30))
        if spec.get('json_text_field'):
            import json;data=json.loads(get_field(data,spec['json_text_field']))
    elif typ=='browser':
        from playwright.sync_api import sync_playwright
        public_url(spec['page_url'],spec['allowed_hosts'])
        with sync_playwright() as p:
            ctx=p.chromium.launch_persistent_context(spec['profile_dir'],headless=True)
            try:
                page=ctx.new_page();page.goto(spec['page_url'],wait_until='domcontentloaded',timeout=15000);public_url(page.url,spec['allowed_hosts']);raw=page.locator(spec['balance_selector']).inner_text(timeout=7000).strip();data={'balance':raw}
            finally:ctx.close()
    else:raise ValueError('Unsupported balance transport')
    used=float(get_field(data,spec['used_field'])) if spec.get('used_field') else None;limit=float(get_field(data,spec['limit_field'])) if spec.get('limit_field') else None
    rem=float(get_field(data,spec['remaining_field'])) if spec.get('remaining_field') else (max(0,limit-used) if used is not None and limit is not None else None)
    if rem is None or not math.isfinite(rem):raise ValueError('No valid numerical balance')
    return {'provider':name,'state':'live','remaining':rem,'used':used,'limit':limit,'unit':spec.get('unit','provider credits'),'checked_at':stamp(),'source':typ}
def balances(config,refresh=False):
    names=sorted(set(PROVIDERS)|set(config));out=[]
    from concurrent.futures import ThreadPoolExecutor
    def get(n):
        with LOCK: old=CACHE.get(n)
        if old and time.monotonic()-old[0]<60 and not refresh:return old[1]
        try:r=balance_one(n,config.get(n))
        except Exception:r={**(old[1] if old and old[1].get('state') in ('live','stale') else {'provider':n}),'state':'stale' if old and 'remaining' in old[1] else 'error','reason':'Balance query failed; verify authorization and endpoint','attempted_at':stamp()}
        with LOCK:CACHE[n]=(time.monotonic(),r)
        return r
    with ThreadPoolExecutor(max_workers=4) as ex:return list(ex.map(get,names))
