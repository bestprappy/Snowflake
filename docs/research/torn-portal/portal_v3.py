"""Offline test after Best's portal reference: thick torn rim, night inside, spikes that reach out, broken floor.
Usage: python portal_v3.py outdir [frames]   Rim, horns, spikes, cracks and pit are coloured triangles; the inside is three pictures at different depths."""
import os
import sys

import numpy as np
from PIL import Image, ImageFilter

sys.path.insert(0,os.path.dirname(os.path.abspath(__file__)))
import depth_v2 as D

W,H,S=D.W,D.H,D.S; w,h=W*S,H*S; k=w/D.FOV/1.15; rng=np.random.default_rng(11)
DARK,MID,PALE=np.array([.10,.03,.26]),np.array([.56,.19,.92]),np.array([1.25,.95,1.5])
def jag(P,n,a):
    P=np.array(P,float); s=np.linspace(0,len(P)-1,n); i=np.minimum(s.astype(int),len(P)-2); f=(s-i)[:,None]
    Q=P[i]*(1-f)+P[i+1]*f; Q[1:-1]+=rng.normal(0,a,(n-2,3)); return Q
def tube(P,R,sides=18,seed=0,flat=1.):
    """Streaky tube: every side keeps its own brightness, so lines run along it."""
    g=np.random.default_rng(seed); n=len(P); d=np.gradient(P,axis=0); d/=np.linalg.norm(d,axis=1,keepdims=True)+1e-9
    a=np.cross(d,[.1,.2,1.]); a/=np.linalg.norm(a,axis=1,keepdims=True); b=np.cross(d,a); th=np.arange(sides)/sides*2*np.pi
    bump=1+.22*g.uniform(-1,1,(1,sides)); rr=np.asarray(R)[:,None]*bump
    V=P[:,None]+(a[:,None]*np.cos(th)[None,:,None]+b[:,None]*np.sin(th)[None,:,None]*flat)*rr[...,None]
    N=(V-P[:,None]); N/=np.linalg.norm(N,axis=-1,keepdims=True)+1e-9
    st=g.choice([0,.18,.45,1.],sides,p=[.34,.28,.2,.18]); st=np.repeat(st[None],n-1,0)
    ch=g.random((n-1,sides))<.16; st[ch]=g.choice([0,.3,1.],ch.sum())
    T=[];C=[]
    for i in range(n-1):
        for j in range(sides):
            q=st[i,j]; col=DARK*(1-min(1,q*2.2))+MID*min(1,q*2.2)*(1-max(0,q-.45)/.55)+PALE*max(0,q-.45)/.55
            m=(N[i,j]+N[i,(j+1)%sides])/2; col=col*(.55+.6*max(0,m@np.array([-.3,.6,.74])))+MID*.10
            x,y,X,Y=V[i,j],V[i,(j+1)%sides],V[i+1,j],V[i+1,(j+1)%sides]; T+=[[x,y,Y],[x,Y,X]]; C+=[[col]*3]*2
    return T,C
L=[(-1.3,.0,0),(-1.6,1.5,0),(-2.6,2.7,.1),(-1.3,3.4,.1),(-.8,4.4,0),(-.95,5.3,0),(.2,6.3,.1),(1.7,7.5,0)]
Rr=[(.6,.0,0),(.8,1.4,0),(2.0,2.2,.1),(1.75,3.5,.15),(2.7,4.3,.1),(2.85,5.4,0),(2.3,6.7,0),(1.7,7.5,0)]
Lp,Rp=jag(L,24,.08),jag(Rr,24,.08); POLY=np.r_[Lp,Rp[::-1]][:,:2]
def inside(x,y,P):
    m=np.zeros(x.shape,bool)
    for (a,b),(c,d) in zip(P,np.roll(P,-1,0)):
        with np.errstate(all='ignore'): m^=((b>y)!=(d>y))&(x<(c-a)*(y-b)/(d-b)+a)
    return m
def dist(x,y,P,closed=True):
    r=np.full(x.shape,1e9)
    for (a,b),(c,d) in zip(P,np.roll(P,-1,0)):
        t=np.clip(((x-a)*(c-a)+(y-b)*(d-b))/((c-a)**2+(d-b)**2+1e-9),0,1); r=np.minimum(r,np.hypot(x-a-t*(c-a),y-b-t*(d-b)))
    return r
RIM=[]
taper=lambda n,r:r*(.35+.65*np.sin(np.linspace(.25,np.pi-.12,n)))*(1+.25*np.sin(np.arange(n)*1.7))
for i,P in enumerate((Lp,Rp)):
    RIM.append(tube(P+np.array([0,0,.12]),taper(24,.36),20,i)); RIM.append(tube(P+rng.normal(0,.10,P.shape)+np.array([[-.22,.22][i],0,.3]),taper(24,.13),10,i+5))
def horn(base,dr,ln,r,seed,bend):
    s=np.linspace(0,1,9)[:,None]; d=np.array(dr,float); d/=np.linalg.norm(d)
    P=base+d*ln*s+np.array(bend)*(s**2)*ln*.35+np.random.default_rng(seed).normal(0,.035,(9,3))*s*(1-s)*4; return tube(P,r*(1-s[:,0])**.8+.004,9,seed)
for j,(sd,i,dr,ln,r) in enumerate([(0,8,(-.8,.8,.7),1.6,.26),(0,13,(-.55,1,.5),2.7,.30),(0,14,(-1,.75,.9),1.7,.2),(0,17,(-.35,1,.6),1.9,.24),(0,20,(-1,.1,.7),1.5,.17),(0,5,(-1,.2,1.),1.2,.16),(0,1,(-1,.1,.9),.9,.14),
    (1,13,(-.1,1,.8),2.3,.28),(1,14,(1,.15,.9),1.7,.2),(1,17,(1,.5,.6),1.3,.16),(1,7,(.6,-.5,1.),1.1,.16),(1,2,(1,.1,1.),1.1,.13),(1,20,(.9,.8,.4),1.2,.14)]):
    RIM.append(horn((Lp,Rp)[sd][i]+np.array([0,0,.15]),dr,ln,r,40+j,rng.uniform(-.5,.5,3)))
RIM=(np.concatenate([np.array(a) for a,_ in RIM]),np.concatenate([np.array(b,float) for _,b in RIM]))
DUM=np.array([6.0,0,2.4])
SP=[]                                                       # grabbing spikes: start on the rim, end on the target
for i in range(70):
    a=Rp[rng.integers(4,13)]+rng.normal(0,.12,3); e=DUM+np.array([-.2,rng.uniform(1.,3.4),0])+rng.normal(0,.35,3); SP.append((a,e,rng.uniform(.45,1.05),rng.uniform(.04,.13),i,rng.normal(0,.13,3),rng.random()))
def spikes(g,t):
    T=[];C=[]
    for a,e,ln,r,i,b,ph in SP:
        n=ln*g*(1+.05*np.sin(6.28*(t*3+ph)));  f=np.linspace(0,1,6)[:,None]*n
        P=a+(e-a)*f+b*np.sin(np.pi*np.clip(f,0,1)); rr=r*np.array([.5,1,.9,.7,.4,.03]); x,y=tube(P,rr,5,200+i); T+=x;C+=[[q*1.35+.05 for q in c] for c in y]
    return np.array(T),np.array(C,float)
PIT=np.array([(-1.5,.35),(.6,-.35),(3.0,-.55),(4.9,.9),(3.4,1.7),(2.0,3.1),(.3,1.7)]);
def pit():
    T=[];C=[]; cen=PIT.mean(0)
    for a,b in zip(PIT,np.roll(PIT,-1,0)):
        n=np.array([-(b-a)[1],(b-a)[0]]); n=n/np.linalg.norm(n); n=n if n@(cen-(a+b)/2)>0 else -n
        for q in range(4):
            p0,p1=a+(b-a)*q/4,a+(b-a)*(q+1)/4; lit=.55+.45*n[1]
            for y0,y1,c0,c1 in((0,-.28,np.array([.55,.50,.72])*lit,np.array([.34,.28,.52])*lit),(-.28,-3.2,np.array([.11,.07,.20])*lit*rng.uniform(.7,1.3),np.array([.24,.05,.52])*.8)):
                o=(0 if y0==0 else .10); v=lambda p,y,n=n,o=o:np.array([p[0]-n[0]*o,y,p[1]-n[1]*o]); A,B,E,F=v(p0,y0),v(p1,y0),v(p1,y1),v(p0,y1)
                T+=[[A,B,E],[A,E,F]];C+=[[c0,c0,c1],[c0,c1,c1]]
            if q in(1,3):
                x=p0+n*.02; T.append([[x[0],-.05,x[1]],[x[0]+.09,-.05,x[1]],[x[0]+.03,-2.6,x[1]]]);C.append([MID*1.2]*3)
    T+=[[[-9,-3.2,-9],[9,-3.2,-9],[9,-3.2,9]],[[-9,-3.2,-9],[9,-3.2,9],[-9,-3.2,9]]];C+=[[np.array([.30,.06,.66])]*3]*2
    return np.array(T,float),np.array(C,float)
PT=pit()
def cracks():
    T=[];C=[]
    def walk(p,a,wd,n):
        for i in range(n):
            a2=a+rng.normal(0,.55); q=p+np.array([np.cos(a2),np.sin(a2)])*rng.uniform(.25,.6); m=np.array([-np.sin(a2),np.cos(a2)])*wd*(1-i/n); m2=m*(1-(i+1)/n)/(1-i/n+1e-9)
            y=.012; c=MID*(.95-.55*i/n); f=lambda v,y=y:[v[0],y,v[1]]; T.extend([[f(p-m),f(p+m),f(q+m2)],[f(p-m),f(q+m2),f(q-m2)]]);C.extend([[c]*3]*2); p=q
            if rng.random()<.22 and wd>.02: walk(p,a+rng.choice([-1,1])*rng.uniform(.5,1.1),wd*.6,max(3,n//2))
    cen=PIT.mean(0)
    for i in range(17):
        a=i/17*6.28+rng.uniform(-.15,.15); d=np.array([np.cos(a),np.sin(a)]); t=0.
        while inside(np.array([cen[0]+d[0]*t]),np.array([cen[1]+d[1]*t]),PIT)[0]: t+=.05
        walk(cen+d*t,a,rng.uniform(.035,.07),rng.integers(9,18))
    return np.array(T,float),np.array(C,float)
CR=cracks()
NO=np.random.default_rng(2).random((256,256))
def vn(x,y):
    i,j=np.floor(x).astype(int),np.floor(y).astype(int);f,g=x-i,y-j;f=f*f*(3-2*f);g=g*g*(3-2*g);n=lambda a,b:NO[a%256,b%256]
    return (n(i,j)*(1-f)+n(i+1,j)*f)*(1-g)+(n(i,j+1)*(1-f)+n(i+1,j+1)*f)*g
def fbm(x,y): return sum(vn(x*2**o+o*9,y*2**o+o*5)/2**(o+1) for o in range(5))
def stars(x,y,den,sz):
    i,j=np.floor(x).astype(int),np.floor(y).astype(int); a,b,c=NO[i%256,j%256],NO[(i+91)%256,(j+37)%256],NO[(i+13)%256,(j+171)%256]
    r=np.hypot(x-i-.2-.6*a,y-j-.2-.6*b); return (c<den)*np.exp(-(r/(sz*(.5+a)))**2)
def night(u,v,du,dv,t):
    I=np.array([.012,.004,.045])*np.ones(u.shape+(1,))
    for z,sc,gain,cut,st in((16,.16,.55,.46,.5),(6,.30,.75,.50,.3),(1.8,.55,.65,.55,.12)):     # far to near; near cloud is darker at its foot and covers
        x,y=u+du*z,v+dv*z; a=2*np.pi*t; ox,oy=.35*np.cos(a),.35*np.sin(a); q=fbm(x*sc*2+z+ox*sc*2,y*sc*2+oy*sc*2+.6*vn(x*sc*2,y*sc*2)); c=np.clip((q-cut)*7,0,1)[...,None]
        I=I*(1-c*.65)+c*np.array([.42,.12,.74])*gain*(.25+1.6*np.clip((q-cut)*4,0,1)[...,None]**1.5)
        I+=stars(x*(2.2 if z>3 else 1.6),y*(2.2 if z>3 else 1.6),st,.06)[...,None]*np.array([1.2,1.05,1.4])
    return I
DU=np.random.default_rng(8).uniform([-6,.2,-2],[8,8,5],(46,3)); DS=np.random.default_rng(9).random(46)
def dummy(o,yaw,lean):
    T=[];C=[]
    for lo,hi in(((-1,2,-.5),(1,4,.5)),((-.6,4,-.6),(.6,5.2,.6)),((-2,2,-.5),(-1.03,4,.5)),((1.03,2,-.5),(2,4,.5)),((-1,0,-.5),(-.03,2,.5)),((.03,0,-.5),(1,2,.5))): a,b=D.box(lo,hi,(.8,.8,.8));T+=a;C+=b
    T=np.array(T)*.62; T[...,0]+=T[...,1]*lean; c,s=np.cos(yaw),np.sin(yaw); T=T@np.array([[c,0,-s],[0,1,0],[s,0,c]])+o
    n=np.cross(T[:,1]-T[:,0],T[:,2]-T[:,0]);n/=np.linalg.norm(n,axis=1,keepdims=True); cen=T.reshape(-1,12*3,3).mean(1).repeat(12,0); m=T.mean(1); n*=np.sign(((m-cen)*n).sum(1))[:,None]
    l=np.array([.8,3.4,.6])-m; l/=np.linalg.norm(l,axis=1,keepdims=True); C=np.array([.17,.15,.23])*(.6+.6*n[:,1:2])+np.array([.85,.62,1.1])*np.clip((n*l).sum(1),0,1)[:,None]
    return T,np.repeat(C[:,None],3,1)
def render(eye,t,grab):
    eye=np.array(eye,float);at=np.array([1.2,3.35,.5]);R=D.cam(eye,at); ev=np.ones((h,w),bool)
    X,Y=np.meshgrid((np.arange(w)-w/2)/k,-(np.arange(h)-h/2)/k); d=X[...,None]*R[0]+Y[...,None]*R[1]+R[2]
    I=np.array([.020,.022,.032])*np.ones((h,w,1)); Zb=np.zeros((h,w)); tt=np.where(d[...,1]<-1e-3,-eye[1]/np.minimum(d[...,1],-1e-3),1e9); g=eye+d*np.minimum(tt,200)[...,None]; gx,gz=g[...,0],g[...,2]
    r2=((gx-.8)/6.5)**2+((gz-.8)/5.5)**2; lit=1/(1+r2*1.6)**1.5; line=np.minimum(np.abs(gx/3-np.round(gx/3)),np.abs(gz/3-np.round(gz/3)))<.008
    fl=np.array([.98,.76,1.25])*lit[...,None]*(.82+.3*fbm(gx*1.3,gz*1.3)[...,None])*(1-.7*line[...,None])+np.array([.02,.02,.035])
    on=tt<150; fade=np.exp(-tt/45)[...,None]; I=np.where(on[...,None],fl*fade+I*(1-fade),I); Zb[on]=1/tt[on]
    pm=inside(gx,gz,PIT)&on; I[pm]=0; Zp=np.zeros((h,w)); D.raster(D.proj(PT[0],eye,R),PT[1],Zp,I,pm,True); edge=on&~pm&(dist(gx,gz,PIT)<.035); I[edge]=(.95,.85,1.15)
    Zb[pm]=1/tt[pm]; D.raster(D.proj(CR[0],eye,R),CR[1],Zb,I,~pm,True)
    pz=-eye[2]/d[...,2]; p=eye+d*pz[...,None]; m=(pz>0)&(1/np.maximum(pz,.01)>Zb*.999)&inside(p[...,0],p[...,1],POLY); q=-d[...,2]
    x,y=p[...,0][m],p[...,1][m]; N=night(x,y,(d[...,0]/q)[m],(d[...,1]/q)[m],t); e=dist(x,y,POLY); N+=np.exp(-e/.28)[:,None]*np.array([.36,.10,.85]); I[m]=N; Zb[m]=1/pz[m]
    for T,C in (RIM,spikes(grab,t),dummy(np.array([-3.5,0,3.2]),-.6,-.10),dummy(DUM+np.array([.45,0,-.3]),.5,-.06+.0*grab)): D.raster(D.proj(T,eye,R),C,Zb,I,ev,False)
    im=I.reshape(H,S,W,S,3).mean((1,3))
    q=D.proj(np.r_[DU+np.array([0,.25*np.sin(6.28*t),0]),[[-3.1,4.6,1.2]]][:,None],eye,R)[:,0]                    # dust and four-point stars
    yy,xx=np.mgrid[0:H,0:W]
    for (a,b,iz),z in zip(q,np.r_[DS,1.6]):
        a/=S;b/=S;r=max(.7,iz*k/S*(.013+.02*(z>.86)+.075*(z>1)))
        if iz<=0: continue
        dx,dy=np.abs(xx-a),np.abs(yy-b); tw=.6+.4*np.sin(6.28*(t*2+z*7)); f=np.exp(-(dx**2+dy**2)/(2*r*r)); f=f if z<.86 else np.maximum(f,np.exp(-dx/(r*2.4)-dy/(r*.35))+np.exp(-dy/(r*2.4)-dx/(r*.35)))
        im+=np.clip(f,0,1.2)[...,None]*np.array([1.1,1.,1.3])*tw
    B=lambda a,r:np.asarray(Image.fromarray((np.clip(a,0,1)*255).astype('uint8')).filter(ImageFilter.GaussianBlur(r)))/255.
    hot=np.clip(im-np.array([.55,.35,.8]),0,1); im=im+B(hot,3)*.55+B(hot,12)*np.array([.55,.35,.95])+B(hot,40)*np.array([.5,.25,.95])
    return Image.fromarray((np.clip(im,0,1)*255).astype('uint8'))
def frame(f):
    a=-.12+.42*np.sin(f*2*np.pi); g=np.interp(f,[0,.12,.2,.62,.75,1],[.12,.12,1,1,.12,.12]); return render((1.5+14*np.sin(a),4.9,14*np.cos(a)),f,g)
if __name__=="__main__":
    o=sys.argv[1];n=int(sys.argv[2]) if len(sys.argv)>2 else 1;os.makedirs(o,exist_ok=True);print(len(RIM[0]),len(SP)*50,len(CR[0]),"triangles rim, spikes, cracks")
    if n==1: z=Image.new("RGB",(W,H*2)); z.paste(frame(.05),(0,0)); z.paste(frame(.28),(0,H)); z.save(o+"/still.png")
    else:
        j=os.environ.get("PART");
        for i in range(n):
            if not j or i%4==int(j): frame(i/n).save(f"{o}/f{i:03d}.png")
