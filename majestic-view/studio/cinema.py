"""Deterministic CPU mesh renderer: perspective, geometry, lighting, fog and glow."""
import math, random, numpy as np
from PIL import Image, ImageDraw, ImageFilter

def mesh_torus(R,r,n=48,m=12):
    a,b=np.meshgrid(np.arange(n)*2*np.pi/n,np.arange(m)*2*np.pi/m,indexing='ij'); v=np.stack(((R+r*np.cos(b))*np.cos(a),(R+r*np.cos(b))*np.sin(a),r*np.sin(b)),axis=-1).reshape(-1,3)
    f=np.array([[i*m+j,((i+1)%n)*m+j,((i+1)%n)*m+(j+1)%m,i*m+(j+1)%m] for i in range(n) for j in range(m)])
    return v,f

def mesh_sphere(r,n=28,m=16):
    a,b=np.meshgrid(np.arange(n)*2*np.pi/n,np.linspace(.001,np.pi-.001,m),indexing='ij'); v=r*np.stack((np.cos(a)*np.sin(b),np.sin(a)*np.sin(b),np.cos(b)),axis=-1).reshape(-1,3)
    f=np.array([[i*m+j,((i+1)%n)*m+j,((i+1)%n)*m+j+1,i*m+j+1] for i in range(n) for j in range(m-1)])
    return v,f

def rot(a,b):
    return np.array([[math.cos(a),-math.sin(a),0],[math.sin(a),math.cos(a),0],[0,0,1]]) @ np.array([[1,0,0],[0,math.cos(b),-math.sin(b)],[0,math.sin(b),math.cos(b)]])

def cinematic_frame(s,p,w,h,energy=None):
    from .visual import font,wrap
    rng=random.Random(s.get('seed',42)); stars=[(rng.random(),rng.random(),rng.random()) for _ in range(210)]
    yy,xx=np.mgrid[0:h,0:w]; X=(xx-w*.5)/min(w,h); Y=(yy-h*.44)/min(w,h); g=np.exp(-3*(X**2+Y**2)); bg=np.stack((5+19*g,8+13*g,22+48*g),-1).astype('uint8'); bg=Image.fromarray(bg)
    torus=mesh_torus(1.48,.11); sphere=mesh_sphere(.64); small=mesh_sphere(.12,12,8); light=np.array([-.45,-.65,-.7]); light/=np.linalg.norm(light); zscale=min(w,h)*1.25; theme=s.get('theme','portal'); f=font(min(w,h)*.064,True); sm=font(min(w,h)*.025,True); sf=font(min(w,h)*.035)
    def draw(t,dur):
        beat=energy(t) if energy else .35+.15*math.sin(t*5); im=bg.copy(); d=ImageDraw.Draw(im); cx=w*.5; cy=h*.48
        for x,y,b in stars:
            q=(x+.008*t*(b+.2))%1; a=int(60+140*b*(.75+.25*math.sin(t+b*30))); d.ellipse((q*w,y*h,q*w+1+b*2,y*h+1+b*2),fill=(a//2,a//1,a))
        polys=[]; glow=Image.new('RGB',(w,h)); gd=ImageDraw.Draw(glow)
        def obj(mesh,angle,tilt,pos,scale,color,em=0):
            v,faces=mesh; v=(v*scale)@rot(angle,tilt).T+np.array(pos); tri=v[faces]; n=np.cross(tri[:,1]-tri[:,0],tri[:,2]-tri[:,0]); n/=np.maximum(1e-8,np.linalg.norm(n,axis=1)[:,None]); diff=np.abs(n@light); spec=np.maximum(0,diff)**10; z=tri[:,:,2].mean(axis=1); q=v.copy(); q[:,0]=cx+v[:,0]*zscale/(v[:,2]+5.8); q[:,1]=cy+v[:,1]*zscale/(v[:,2]+5.8); fog=np.clip(1-z/20,.3,1); colors=np.clip((np.array(color)[None,:]*(.24+.68*diff[:,None])+spec[:,None]*85+em)*fog[:,None],0,255).astype(int)
            for j,face in enumerate(faces):
                if np.min(v[face,2])>-5.3: polys.append((z[j],[(float(q[k,0]),float(q[k,1])) for k in face],tuple(colors[j]),em))
        # Tunnel rings, rotating nested metal structures, orbiting lights and a sculpted central globe.
        for k in range(5):
            z=1.0+k*1.65; obj(torus,t*.22+k*.38,.13*math.sin(t*.6+k),(0,0,z),1.45+k*.11,(30,115,180) if k%2 else (108,48,210),18)
        obj(sphere,t*.55,.45,(0,0,.1),1.05+.13*beat,(38,128,160),0)
        obj(torus,t*.7,.9+math.sin(t*.35)*.35,(0,0,-.1),1.04,(15,196,230),25)
        obj(torus,-t*.63,1.5+math.sin(t*.6)*.3,(0,0,-.05),.88,(190,63,235),30)
        for k in range(9):
            a=k*math.tau/9+t*.82; obj(small,0,0,(1.8*math.cos(a),1.8*math.sin(a)*.58,math.sin(a)*1.7),.55+beat*.6,(60,220,255),35)
        for z,pts,col,em in sorted(polys,key=lambda v:v[0],reverse=True):
            d.polygon(pts,fill=col)
            if em: gd.polygon(pts,fill=tuple(int(x*.6) for x in col))
        from PIL import ImageChops
        im=ImageChops.add(im,glow.filter(ImageFilter.GaussianBlur(max(2,min(w,h)*.025))),scale=1.0); d=ImageDraw.Draw(im,'RGBA')
        d.text((w*.07,h*.055),p.get('brand','MAJESTIC VIEW'),font=sm,fill='#80E8FF'); title=s.get('title',''); sub=s.get('subtitle','')
        if title: d.multiline_text((w*.5,h*.13),wrap(d,title,f,w*.87),font=f,fill='white',anchor='ma',align='center',stroke_width=1,stroke_fill='#101226')
        if sub: d.multiline_text((w*.5,h*.82),wrap(d,sub,sf,w*.85),font=sf,fill='#D4E5FF',anchor='ma',align='center')
        d.rectangle((w*.07,h*.95,w*(.07+.86*t/max(dur,.1)),h*.956),fill='#69E8FF'); return im
    return draw
