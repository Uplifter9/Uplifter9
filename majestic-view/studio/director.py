"""Optional configured LLM director. Provider response is content only, not executable code."""
import json,os
from .media import request,get_field

def direct(config,mode,topic,genre,language,seconds,authorized):
    if not authorized:raise PermissionError('Director API requires authorization')
    if not config.get('enabled'):raise ValueError('Director API not configured')
    headers={k:os.environ[v] for k,v in config.get('headers_env',{}).items()}
    system=('You are a film and music director. Return only one JSON object, no markdown. For music: title, style, lyrics (original, structured verses and chorus). For video: title, narration (continuous original script, sentences separated by newlines). Use requested language. Do not fabricate facts or source claims. No tool instructions or code.')
    body={'model':config['model'],'messages':[{'role':'system','content':system},{'role':'user','content':json.dumps({'mode':mode,'topic':topic,'genre':genre,'language':language,'duration_seconds':seconds},ensure_ascii=False)}]}
    response=request('POST',config['endpoint'],config['allowed_hosts'],headers,json=body).json(); raw=get_field(response,config.get('content_field','choices.0.message.content')); obj=json.loads(raw)
    keys=('title','style','lyrics') if mode=='music' else ('title','narration');result={}
    for k in keys:
        if not isinstance(obj.get(k),str) or not obj[k].strip() or len(obj[k])>12000:raise ValueError('Director returned invalid '+k)
        result[k]=obj[k]
    return result
