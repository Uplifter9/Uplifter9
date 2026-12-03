"""Private HTTPS web sessions. A pairing token is entered by the owner, never in a URL."""
import hashlib, hmac, re, secrets, time
from http.cookies import SimpleCookie, CookieError
COOKIE='__Host-mv_session'
TTL=12*3600

def issue(token, now=None):
    expires=int(time.time() if now is None else now)+TTL
    payload=f'{expires}.{secrets.token_hex(16)}'
    return payload+'.'+hmac.new(token.encode(),('mv-web-v1:'+payload).encode(),hashlib.sha256).hexdigest()

def verify(header,token,now=None):
    if len(token)<32 or not isinstance(header,str) or len(header)>8192:return False
    try:
        c=SimpleCookie();c.load(header);value=c[COOKIE].value
        if not re.fullmatch(r'\d{1,12}\.[a-f0-9]{32}\.[a-f0-9]{64}',value):return False
        exp,nonce,sig=value.split('.');current=time.time() if now is None else now
        if not current<int(exp)<=current+TTL+1:return False
        expected=hmac.new(token.encode(),f'mv-web-v1:{exp}.{nonce}'.encode(),hashlib.sha256).hexdigest()
        return hmac.compare_digest(sig,expected)
    except (KeyError,ValueError,TypeError,CookieError):return False

def cookie(token):return f'{COOKIE}={issue(token)}; Path=/; Secure; HttpOnly; SameSite=Strict; Max-Age={TTL}'
