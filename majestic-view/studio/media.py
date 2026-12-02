"""Opt-in acquisition adapters. Tool results are data, never instructions."""
import asyncio, base64, ipaddress, json, os, socket, time, re, shutil
from pathlib import Path
from urllib.parse import urlsplit, urljoin
import requests
from .core import probe, resolve, json_write

def public_url(url,allowed_hosts):
    u=urlsplit(url); host=(u.hostname or '').lower()
    if u.scheme!='https' or u.username or u.password or host not in allowed_hosts: raise ValueError('URL must be HTTPS on an explicitly allowlisted host')
    for a in socket.getaddrinfo(host,u.port or 443,type=socket.SOCK_STREAM):
        if not ipaddress.ip_address(a[4][0]).is_global: raise ValueError('Non-public address rejected')
    return url

def get_field(data,path):
    for k in path.split('.') if path else []: data=data[int(k)] if isinstance(data,list) else data[k]
    return data

def request(method,url,hosts,headers=None,**kwargs):
    public_url(url,hosts)
    r=requests.request(method,url,headers=headers or {},timeout=(15,90),allow_redirects=False,**kwargs)
    if 300<=r.status_code<400: r.close(); raise ValueError('Redirect rejected; supply final allowlisted URL')
    r.raise_for_status(); return r

def download(url,target,hosts,max_bytes=500_000_000,headers=None):
    with request('GET',url,hosts,headers=headers,stream=True) as r, target.open('wb') as f:
        total=0
        for b in r.iter_content(1024*1024):
            total+=len(b)
            if total>max_bytes: raise ValueError('Download size limit exceeded')
            f.write(b)
    return target

def api_fetch(spec,target,allow_paid):
    if not allow_paid: raise PermissionError('API calls require --allow-paid (even free endpoints)')
    hosts=spec['allowed_hosts']; url=spec['endpoint']; headers={}
    for k,env in spec.get('headers_env',{}).items(): headers[k]=os.environ[env]
    for k,v in spec.get('headers',{}).items():
        if k.lower() in ['authorization','x-api-key','xi-api-key','cookie']: raise ValueError('Store secrets in environment variables')
        headers[k]=v
    method=spec.get('method','POST').upper()
    if method not in ['GET','POST']: raise ValueError('Only GET and POST supported')
    r=request(method,url,hosts,headers,json=spec.get('body'));
    if spec.get('response_kind')=='bytes':
        if len(r.content)>spec.get('max_bytes',500_000_000): raise ValueError('Response too large')
        target.write_bytes(r.content);return target
    data=r.json()
    if spec.get('poll'):
        p=spec['poll']; job=str(get_field(data,p['id_field'])); from urllib.parse import quote
        poll_url=p['url_template'].replace('{job_id}',quote(job,safe='')); deadline=time.monotonic()+min(1800,float(p.get('timeout_seconds',300)))
        while True:
            if time.monotonic()>deadline: raise TimeoutError('Video API polling timed out; do not submit duplicate job')
            if urlsplit(poll_url).hostname!=urlsplit(url).hostname: raise ValueError('Polling must remain on original API host')
            data=request('GET',poll_url,hosts,headers).json(); status=get_field(data,p['status_field'])
            if status in p.get('success',['succeeded','completed']): break
            if status in p.get('failure',['failed','error','cancelled']): raise RuntimeError('Provider video job failed')
            time.sleep(max(2,float(p.get('interval_seconds',5))))
    file_url=get_field(data,spec['url_field']); file_headers={}
    if spec.get('download_headers_env'):
        if urlsplit(file_url).hostname not in spec.get('download_auth_hosts',[]): raise ValueError('Download credentials require explicit download_auth_hosts')
        file_headers={k:os.environ[v] for k,v in spec['download_headers_env'].items()}
    return download(file_url,target,hosts,spec.get('max_bytes',500_000_000),file_headers)

async def mcp_call(spec):
    from mcp import ClientSession, StdioServerParameters
    if spec.get('transport','stdio')=='stdio':
        from mcp.client.stdio import stdio_client
        # Only explicitly configured trusted server commands, never tool-result commands.
        env={k:os.environ[k] for k in ['PATH','HOME','SYSTEMROOT','TEMP','TMP']+spec.get('env_names',[]) if k in os.environ}
        params=StdioServerParameters(command=spec['command'],args=spec.get('args',[]),env=env)
        async with stdio_client(params) as (r,w):
            async with ClientSession(r,w) as session:
                await session.initialize(); result=await session.call_tool(spec['tool'],spec.get('arguments',{}))
    elif spec['transport']=='http':
        from mcp.client.streamable_http import streamablehttp_client
        public_url(spec['url'],spec['allowed_hosts']); headers={k:os.environ[v] for k,v in spec.get('headers_env',{}).items()}
        async with streamablehttp_client(spec['url'],headers=headers) as (r,w,_):
            async with ClientSession(r,w) as session:
                await session.initialize(); result=await session.call_tool(spec['tool'],spec.get('arguments',{}))
    else: raise ValueError('Unknown MCP transport')
    if result.isError: raise RuntimeError('MCP tool returned error')
    return result.model_dump(mode='json',by_alias=True)

def mcp_fetch(spec,target,allow_paid):
    if not allow_paid: raise PermissionError('MCP external tool calls require --allow-paid')
    result=asyncio.run(asyncio.wait_for(mcp_call(spec),timeout=min(1800,spec.get('timeout_seconds',300))))
    if spec.get('json_text_field'): result=json.loads(get_field(result,spec['json_text_field']))
    value=get_field(result,spec['result_field']); kind=spec.get('result_kind','url')
    if kind=='url': return download(value,target,spec['allowed_hosts'],spec.get('max_bytes',500_000_000))
    if kind=='base64':
        if len(value)>spec.get('max_bytes',500_000_000)*1.4: raise ValueError('MCP data too large')
        target.write_bytes(base64.b64decode(value,validate=True)); return target
    if kind=='file':
        p=Path(value).resolve(); root=Path(spec['shared_root']).resolve()
        if not p.is_relative_to(root) or not p.is_file(): raise ValueError('MCP file outside shared directory')
        if p.stat().st_size>spec.get('max_bytes',500_000_000): raise ValueError('MCP file too large')
        shutil.copyfile(p,target); return target
    raise ValueError('Unknown result_kind')

def browser_fetch(spec,target,allow_paid):
    if not allow_paid: raise PermissionError('Browser acquisition requires --allow-paid')
    from playwright.sync_api import sync_playwright
    public_url(spec['page_url'],spec['allowed_hosts'])
    # Browser must be authorized by user; no login automation, CAPTCHA bypass, DRM or scraping protected streams.
    with sync_playwright() as pw:
        opts={'headless':not spec.get('headed',False),'accept_downloads':True}
        if os.getenv('STUDIO_CHROMIUM'): opts['executable_path']=os.environ['STUDIO_CHROMIUM']
        if spec.get('profile_dir'):
            ctx=pw.chromium.launch_persistent_context(spec['profile_dir'],**opts); browser=None
        else:
            opts.pop('accept_downloads'); browser=pw.chromium.launch(**opts); ctx=browser.new_context(accept_downloads=True)
        try:
            page=ctx.new_page(); page.goto(spec['page_url'],wait_until='domcontentloaded',timeout=90000)
            public_url(page.url,spec['allowed_hosts'])
            for step in spec.get('steps',[]):
                # Optional reviewed provider-specific UI steps; no arbitrary JavaScript execution.
                public_url(page.url,spec['allowed_hosts']); action=step['action']; loc=page.locator(step['selector'])
                if action=='fill': loc.fill(step['value'],timeout=30000)
                elif action=='click': loc.click(timeout=30000)
                elif action=='wait_visible': loc.wait_for(state='visible',timeout=min(300000,step.get('timeout_ms',90000)))
                else: raise ValueError('Unsupported browser action')
            public_url(page.url,spec['allowed_hosts'])
            with page.expect_download(timeout=min(300000,spec.get('timeout_ms',90000))) as d:
                page.locator(spec['download_selector']).click()
            dl=d.value; dl.save_as(str(target))
            if target.stat().st_size>spec.get('max_bytes',500_000_000): raise ValueError('Browser file too large')
        finally:
            ctx.close()
            if browser: browser.close()
    return target

def acquire(spec,target,base,allow_paid=False):
    target=Path(target); target.parent.mkdir(parents=True,exist_ok=True); tmp=target.with_suffix('.partial'); kind=spec.get('type','file')
    if kind=='file': src=resolve(base,spec['path']); shutil.copyfile(src,tmp)
    elif kind=='url': download(spec['url'],tmp,spec['allowed_hosts'],spec.get('max_bytes',500_000_000))
    elif kind=='api': api_fetch(spec,tmp,allow_paid)
    elif kind=='mcp': mcp_fetch(spec,tmp,allow_paid)
    elif kind=='browser': browser_fetch(spec,tmp,allow_paid)
    else: raise ValueError('Unknown acquisition type')
    try:
        info=probe(tmp)
        if not any(s['codec_type'] in ['video','audio'] for s in info['streams']): raise ValueError('Not a usable media file')
        tmp.replace(target)
    finally: tmp.unlink(missing_ok=True)
    # No URLs/tokens/headers in receipt.
    json_write(target.with_suffix(target.suffix+'.receipt.json'),{'type':kind,'provider':spec.get('provider','unspecified'),'rights':spec.get('rights','unverified'),'streams':[s['codec_type'] for s in info['streams']]})
    return target
