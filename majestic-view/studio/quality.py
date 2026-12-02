import math
PRESETS={'draft':(360,24),'economy':(480,24),'balanced':(720,30),'cinema':(1080,30),'ultra':(2160,30)}
def plan(seconds,shot,percent,cap,provider='meta',rate=None):
    n=max(1,math.ceil(seconds/shot));k=min(n,int(math.floor(n*percent/100+.5)),cap)
    indices=sorted({min(n-1,int((i+.5)*n/k)) for i in range(k)}) if k else []
    return {'scenes':n,'generated':len(indices),'code':n-len(indices),'indices':indices,'provider':provider,'estimated_credits':None if rate is None else len(indices)*rate,'note':'Estimated count, not provider billing; actual credits may differ.'}
