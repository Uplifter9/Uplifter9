import math, random, os, subprocess
from PIL import Image, ImageDraw, ImageFont, ImageFilter, ImageOps, features
from .core import ff

def font(size,bold=False):
    from pathlib import Path
    candidates=[os.environ.get('STUDIO_FONT'),'/usr/share/fonts/truetype/dejavu/DejaVuSans'+('-Bold' if bold else '')+'.ttf','/System/Library/Fonts/Supplemental/Arial.ttf','C:/Windows/Fonts/arial.ttf']
    for p in candidates:
        if p and Path(p).exists(): return ImageFont.truetype(p,max(10,int(size)))
    return ImageFont.load_default(size=max(10,int(size)))

def wrap(draw,text,f,width):
    out=[]
    for paragraph in text.split('\n'):
        line=''
        for w in paragraph.split():
            if line and draw.textlength(line+' '+w,font=f)>width: out.append(line); line=w
            else: line=(line+' '+w).strip()
        out.append(line)
    return '\n'.join(out)

def frame_fn(s,p,w,h,still=None,energy=None):
    style=s.get('style',p.get('style','explainer'));
    from .motion import MOTION_STYLES, make as motion_make
    if style in MOTION_STYLES: return motion_make(style,s,p,w,h,still,energy)
    if style=='cinema3d' and not still:
        from .cinema import cinematic_frame
        return cinematic_frame(s,p,w,h,energy)
    accent=s.get('accent','#4BE0CB'); title=s.get('title',''); subtitle=s.get('subtitle',''); seed=int(s.get('seed',42)); rng=random.Random(seed); f=font(min(w,h)*.065,True); fs=font(min(w,h)*.036); sm=font(min(w,h)*.025,True)
    bg=Image.new('RGB',(w,h)); d=ImageDraw.Draw(bg)
    palettes={'explainer':((10,19,39),(24,56,71)), 'cardboard':((53,30,24),(135,86,47)), 'painted':((52,71,96),(194,144,115)), '3d':((12,20,43),(40,65,95)), 'cinema3d':((12,20,43),(40,65,95)), 'music':((19,7,38),(55,15,85)), 'realistic':((13,23,33),(51,70,82)), 'custom':((15,20,30),(40,50,70))}
    c1,c2=palettes[style]
    for y in range(h):
        a=y/h; d.line((0,y,w,y),fill=tuple(round(x+(z-x)*a) for x,z in zip(c1,c2)))
    particles=[(rng.random(),rng.random(),rng.uniform(0.3,1.3)) for _ in range(85)]
    if style=='painted':
        for i in range(200):
            x=rng.randrange(w); y=rng.randrange(h); rr=rng.randint(4,max(5,int(w*.12))); d.ellipse((x-rr,y-rr,x+rr,y+rr),fill=(rng.randrange(80,200),rng.randrange(85,155),rng.randrange(100,180)))
        bg=bg.filter(ImageFilter.GaussianBlur(max(2,w//80)))
    if style=='cardboard':
        for i in range(420):
            x=rng.randrange(w); y=rng.randrange(h); d.line((x,y,min(w,x+rng.randrange(4,80)),y+rng.randrange(1,4)),fill=(104,65,43),width=1)
    image=Image.open(still).convert('RGB') if still else None
    def draw(t,dur):
        u=min(1,t/max(dur,.01)); canvas=bg.copy(); q=ImageDraw.Draw(canvas); cx,cy=w*.5,h*.48; z=min(w,h); rad=z*.23
        if image:
            k=1.04+0.12*u; im=ImageOps.fit(image,(round(w*k),round(h*k))); left=int((im.width-w)*(.25+.5*u)); top=(im.height-h)//2; canvas=im.crop((left,top,left+w,top+h)); q=ImageDraw.Draw(canvas,'RGBA'); q.rectangle((0,0,w,h*.28),fill=(0,0,0,110)); q.rectangle((0,h*.75,w,h),fill=(0,0,0,70))
        elif style=='cardboard':
            q.rectangle((w*.05,h*.10,w*.95,h*.86),fill='#A07B4F',outline='#E5BD70',width=max(2,w//150)); q.rectangle((w*.09,h*.14,w*.91,h*.79),fill='#423C39');
            for k,col in enumerate(['#687B5A','#435D50','#273D37']):
                yy=h*(.45+k*.115); q.polygon([(0,h),(0,yy),(.20*w,yy-h*.09),(.45*w,yy+h*.05),(.72*w,yy-h*.08),(w,yy),(w,h)],fill=col)
            for side in [0,1]:
                x=0 if side==0 else w*.86; q.rectangle((x,0,x+w*.14,h*.82),fill='#762C35');
                for i in range(5): q.line((x+i*w*.028,0,x+i*w*.028,h*.82),fill='#9C4148',width=max(1,w//150))
            x=w*(.28+.43*u); y=h*.59+math.sin(t*4)*z*.018; rr=z*.085
            q.line((x,y+rr,x,h*.92),fill='#C69C63',width=max(2,w//160)); q.ellipse((x-rr,y-rr,x+rr,y+rr),fill='#D49348',outline='#492C23',width=3); q.polygon([(x-rr,y-rr*.3),(x-rr*.8,y-rr*1.5),(x,y-rr*.65),(x+rr*.8,y-rr*1.5),(x+rr,y-rr*.3)],fill='#D49348'); q.ellipse((x+rr*.2,y-rr*.1,x+rr*.37,y+rr*.07),fill='#201E20')
        elif style=='3d':
            a=t*.7; b=.42+math.sin(t*.4)*.2; vertices=[]
            for x,y,zz in [(-1,-1,-1),(1,-1,-1),(1,1,-1),(-1,1,-1),(-1,-1,1),(1,-1,1),(1,1,1),(-1,1,1)]:
                X=x*math.cos(a)+zz*math.sin(a); Z=-x*math.sin(a)+zz*math.cos(a); Y=y*math.cos(b)-Z*math.sin(b); Z=y*math.sin(b)+Z*math.cos(b); k=rad*2/(4+Z); vertices.append((cx+X*k,cy+Y*k,Z))
            faces=[(0,1,2,3),(4,5,6,7),(0,1,5,4),(2,3,7,6),(1,2,6,5),(0,3,7,4)]
            colors=['#3C84B2','#6FE3D0','#24648B','#8DBBDB','#369EAB','#AEC9E5']; q.ellipse((cx-rad,cy+rad*.8,cx+rad,cy+rad*1.1),fill='#141B2D')
            for i in sorted(range(6),key=lambda i:sum(vertices[k][2] for k in faces[i]),reverse=True): q.polygon([vertices[k][:2] for k in faces[i]],fill=colors[i],outline='#D6F6F7',width=max(1,w//500))
        elif style=='music':
            for k in range(44):
                a=k*math.tau/44+t*.4; l=rad*(1+.32*math.sin(k*.6+t*6)+(.38*energy(t) if energy else 0)); x=cx+math.cos(a)*l; y=cy+math.sin(a)*l; q.line((cx+math.cos(a)*rad*.56,cy+math.sin(a)*rad*.56,x,y),fill=accent,width=max(2,w//240))
            for k in range(4):
                r=rad*(.4+k*.22)+math.sin(t*3+k)*z*.02; q.ellipse((cx-r,cy-r,cx+r,cy+r),outline='#BE74FC',width=max(2,w//240))
        elif style=='painted':
            for k,col in enumerate(['#8C8C9A','#6B7F91','#516D78','#405B5D']):
                yy=h*(.44+k*.12); pts=[(0,h)]+[(i*w/16,yy+math.sin(i*.55+k+t*.08)*h*.075) for i in range(17)]+[(w,h)]; q.polygon(pts,fill=col)
            q.ellipse((cx-rad*.4,cy-rad*.9,cx+rad*.4,cy-rad*.1),fill='#E3C9A4')
        else:
            for x,y,v in particles:
                xx=(x+t*.018*v)%1*w; yy=y*h; q.ellipse((xx,yy,xx+2*v,yy+2*v),fill='#476D80')
            # Visual data, not invented statistics: use explicit values or a simple diagram.
            values=s.get('values',[])
            if values:
                mx=max(max(values),1); n=len(values); bw=w*.60/n; floor=h*.70
                for i,v in enumerate(values):
                    bh=h*.28*max(0,v)/mx*min(1,u*4); x=w*.20+i*bw; q.rounded_rectangle((x,floor-bh,x+bw*.72,floor),radius=max(2,int(bw*.08)),fill=accent); q.text((x+bw*.36,floor-bh-6),str(v),font=sm,anchor='ms',fill='white')
            else:
                for k in range(3):
                    x=w*(.26+.24*k); r=z*.072*(.9+.1*math.sin(t*2+k)); q.ellipse((x-r,cy-r,x+r,cy+r),outline=accent,width=max(2,w//160)); q.ellipse((x-r*.33,cy-r*.33,x+r*.33,cy+r*.33),fill=accent)
                    if k<2: q.line((x+r,cy,x+w*.24-r,cy),fill=accent,width=max(2,w//240))
        q=ImageDraw.Draw(canvas,'RGBA'); q.text((w*.07,h*.05),str(s.get('eyebrow',p.get('brand','VIDEO STUDIO'))),font=sm,fill=accent)
        q.multiline_text((w*.5,h*.12),wrap(q,title,f,w*.86),font=f,fill='white',anchor='ma',align='center',spacing=5,stroke_width=1,stroke_fill='#142030')
        if subtitle: q.multiline_text((w*.5,h*.77),wrap(q,subtitle,fs,w*.82),font=fs,fill='white',anchor='ma',align='center',spacing=4,stroke_width=1,stroke_fill='#142030')
        q.rectangle((w*.07,h*.95,w*(.07+.86*u),h*.956),fill=accent)
        return canvas.convert('RGB')
    return draw

def render_frames(scene,project,w,h,fps,seconds,target,still=None,audio=None):
    energy=None
    if audio and scene.get('style',project.get('style')) in ('music','cinema3d','lyrics','aurora','title','kinetic'):
        from .sound import envelope
        raw_energy=envelope(audio); energy=lambda t:raw_energy(t+float(scene.get('audio_offset',0)))
    draw=frame_fn(scene,project,w,h,still,energy); n=round(seconds*fps)
    args=['ffmpeg','-hide_banner','-loglevel','error','-y','-f','rawvideo','-pix_fmt','rgb24','-s',f'{w}x{h}','-r',str(fps),'-i','-','-an','-c:v','libx264','-preset','fast','-crf','19','-pix_fmt','yuv420p','-threads','2',str(target)]
    with subprocess.Popen(args,stdin=subprocess.PIPE,stderr=subprocess.PIPE) as proc:
        try:
            for i in range(n): proc.stdin.write(draw(i/fps,seconds).tobytes())
            proc.stdin.close(); error=proc.stderr.read(); code=proc.wait()
            if code: raise RuntimeError(error.decode(errors='replace'))
        except BaseException:
            proc.kill(); raise
