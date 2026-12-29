"""Offline test: a cut that is a real rock chasm (mesh, baked vertex colours, no shader).
Usage: python depth_v2.py outdir [frames]   Everything here is triangles with colours, so an EditableMesh can hold it."""
import sys, os, numpy as np
from numba import njit
from PIL import Image, ImageFilter, ImageDraw, ImageFont
W,H,S=800,540,2; FOV=1.0
ANG=.42; HALF=11.; CORE=np.array([1.5,0,-26.])            # tilt of the cut, half length, light deep inside (cut space)
c,s=np.cos(ANG),np.sin(ANG); ROT=np.array([[c,-s,0],[s,c,0],[0,0,1.]]); LIFT=np.array([0,3.6,0])
def width(u): return 2.7*np.clip(1-(np.abs(u)/HALF)**2.2,0,1)**.8
def contour(rng,side,inset,rough,n):
    """One broken edge: long straight breaks with sudden steps, not even teeth."""
    u=np.sort(np.r_[-HALF,rng.uniform(-HALF,HALF,n),HALF]); r=rng.random(len(u))
    j=np.where(r>.72,rng.uniform(.5,1,len(u)),rng.uniform(0,.35,len(u)))*rough
    w=width(u); return u, side*np.maximum(w*(1-inset)-j*np.minimum(1,w/1.2),-.0)
Z=[0,.9,2.2,4.2,7,11,17,26]
LIP={}
def build(seed=5):
    rng=np.random.default_rng(seed); T=[];C=[];LIP.clear()
    def light(p,nrm,ao,front):
        d=CORE-p; l=np.linalg.norm(d); hot=max(0,nrm@d/l)*(16/(l+5))**1.6
        key=max(0,nrm@np.array([-.35,.72,.6])); depth=-p[2]; fog=1-np.exp(-max(0,depth)/13)
        rock=np.array([.17,.10,.27])*(.5+3.0*key*np.exp(-depth/5.5))+np.array([1.,.10,.16])*hot*2.6
        return (rock*(1-fog)+np.array([.62,.035,.10])*fog)*ao
    def tri(a,b,c_,ao=(1,1,1),tint=1.,flip=None):
        n=np.cross(b-a,c_-a); n/=np.linalg.norm(n)+1e-9
        if flip is not None and n@flip<0: n=-n
        T.append([a,b,c_]); C.append([light(p,n,k,0)*tint for p,k in zip((a,b,c_),ao)])
    for side in(1,-1):
        prev=None
        for k in range(len(Z)-1):
            n=[22,17,17,15,13,11,9][k]; u,v=contour(rng,side,[0,.10,.2,.31,.43,.56,.7][k],[.6,.75,.85,.85,.8,.6,.4][k],n)
            if k==0: LIP[side]=(u,np.abs(v))
            z0,z1=-Z[k],-Z[k+1]; e=np.array([0,-side,.0])
            for i in range(len(u)-1):                      # the cliff face going in; the bottom is in the shade of the next ledge
                a=np.array([u[i],v[i],z0]);b=np.array([u[i+1],v[i+1],z0]);A=np.array([u[i]*.97,v[i]*.99,z1]);B=np.array([u[i+1]*.97,v[i+1]*.99,z1])
                t=rng.uniform(.65,1.3); m=(a+b+A+B)/4+np.array([0,-side*.12*(k>0),0])
                for p,q,x,y in((a,b,1,1),(b,B,1,.4),(B,A,.4,.4),(A,a,.4,1)): tri(p,q,m,(x,y,.85),t,e)
                if k:                                      # the ledge that looks at us: dark under the overhang, light at its lip
                    o=np.array([u[i],side*(width(u[i])+.0),z0]);O=np.array([u[i+1],side*(width(u[i+1])+.0),z0])
                    g=rng.uniform(.7,1.35); tri(a,b,O,(1.,1.,.12),g,np.array([0,0,1.])); tri(a,O,o,(1.,.12,.12),g,np.array([0,0,1.]))
                if k<2:                                    # hot thin edge, only on the near breaks, uneven
                    h=.028*(1-.12*k)*rng.choice([.25,.5,1.5]); d=np.array([0,-side*h*1.6,.01]); col=np.array([1.5,.42,.3])*[1.5,.75,.4,.2][k]
                    T.append([a,b,b+d]);C.append([col]*3);T.append([a,b+d,a+d]);C.append([col]*3)
    # glowing far end
    for r0,r1,q0,q1 in((0,1.3,3.2,1.9),(1.3,3.2,1.9,.55),(3.2,9,.55,.12)):
        for i in range(24):
            a0,a1=i*np.pi/12,(i+1)*np.pi/12; P=lambda r,a:np.array([CORE[0]+r*2.6*np.cos(a),r*np.sin(a),-26.1])
            hc=lambda q:np.array([1,.16+.16*max(0,q-1),.2+.1*max(0,q-1)])*q
            T.append([P(r0,a0),P(r1,a0),P(r1,a1)]);C.append([hc(q0),hc(q1),hc(q1)]);T.append([P(r0,a0),P(r1,a1),P(r0,a1)]);C.append([hc(q0),hc(q1),hc(q0)])
    inside=len(T)
    # the same kind of rock at many distances: big and sharp in front, tiny and red far away
    N=np.array([[1,0,0],[-1,0,0],[0,1,0],[0,-1,0],[0,0,1],[0,0,-1.]]);F=[(0,2,4),(2,1,4),(1,3,4),(3,0,4),(2,0,5),(1,2,5),(3,1,5),(0,3,5)]
    rocks=[]
    for i in range(46):
        z=-rng.uniform(1,21) if i<34 else rng.uniform(.4,3.2); u=rng.uniform(-7,7); w=width(u)
        v=rng.uniform(-.6,.6)*w*(1-max(0,-z)/40) if i<34 else rng.choice([-1,1])*w*rng.uniform(.65,1.05)
        q,_=np.linalg.qr(rng.normal(size=(3,3))); sz=rng.uniform(.15,.55)*(1 if i<34 else rng.choice([.4,.7,1.5]))
        V=(N*rng.uniform(.45,1.25,(6,1))*sz*np.array([1.7,.9,.7]))@q.T+np.array([u,v,z])
        cen=V.mean(0); (rocks.append((len(T),len(T)+8,cen,i>=34)))
        for f in F: tri(*V[list(f)],flip=V[list(f)].mean(0)-cen)
    return np.array(T),np.array(C),inside,rocks
def box(lo,hi,col):
    lo,hi=np.array(lo,float),np.array(hi,float); T=[];C=[]
    for ax in range(3):
        for sg in(0,1):
            a,b=[i for i in range(3) if i!=ax]; q=[]
            for x,y in((0,0),(1,0),(1,1),(0,1)):
                p=np.zeros(3);p[ax]=(lo,hi)[sg][ax];p[a]=(lo,hi)[x][a];p[b]=(lo,hi)[y][b];q.append(p)
            n=np.zeros(3);n[ax]=2*sg-1; k=.5+.5*max(0,n@np.array([-.4,.8,.45])); cc=np.array(col)*k+np.array([.5,.04,.08])*max(0,-n[2])
            T+=[[q[0],q[1],q[2]],[q[0],q[2],q[3]]];C+=[[cc]*3]*2
    return T,C
@njit(cache=True)
def raster(P,C,Zb,I,mask,use):
    h,w=Zb.shape
    for t in range(P.shape[0]):
        x0,y0,a=P[t,0];x1,y1,b=P[t,1];x2,y2,d=P[t,2]
        if a<=0 or b<=0 or d<=0: continue
        A=(x1-x0)*(y2-y0)-(x2-x0)*(y1-y0)
        if abs(A)<1e-9: continue
        for y in range(max(0,int(min(y0,y1,y2))),min(h,int(max(y0,y1,y2))+2)):
            for x in range(max(0,int(min(x0,x1,x2))),min(w,int(max(x0,x1,x2))+2)):
                if use and not mask[y,x]: continue
                p1=((x-x0)*(y2-y0)-(x2-x0)*(y-y0))/A;p2=((x1-x0)*(y-y0)-(x-x0)*(y1-y0))/A;p0=1-p1-p2
                if p0<0 or p1<0 or p2<0: continue
                iz=p0*a+p1*b+p2*d
                if iz>Zb[y,x]:
                    Zb[y,x]=iz
                    for k in range(3): I[y,x,k]=(p0*a*C[t,0,k]+p1*b*C[t,1,k]+p2*d*C[t,2,k])/iz
def cam(eye,at):
    f=at-eye;f/=np.linalg.norm(f);r=np.cross(f,[0,1,0]);r/=np.linalg.norm(r);return np.stack([r,np.cross(r,f),f])
def proj(T,eye,R):
    q=(T-eye)@R.T; iz=1/np.where(q[...,2]<.05,-1,q[...,2]); k=W*S/FOV/1.15
    return np.stack([W*S/2+q[...,0]*iz*k,H*S/2-q[...,1]*iz*k,iz],-1)
world=lambda T:T@ROT.T+LIFT
sys.path.insert(0,os.path.dirname(os.path.abspath(__file__))); from depth_test import tex
G=build()
def render(eye,mode,t=0.,figure=True):
    eye=np.array(eye,float);R=cam(eye,np.array([0,3.3,-1.5])); w,h=W*S,H*S; k=w/FOV/1.15
    X,Y=np.meshgrid((np.arange(w)-w/2)/k,-(np.arange(h)-h/2)/k); d=X[...,None]*R[0]+Y[...,None]*R[1]+R[2]
    up=np.clip(d[...,1]*1.6+.15,0,1)[...,None]; I=np.array([.50,.72,.82])*(1-up)+np.array([.20,.42,.66])*up; Zb=np.zeros((h,w))
    tt=np.where(d[...,1]<-1e-4,-eye[1]/np.minimum(d[...,1],-1e-4),1e9); g=eye+d*np.minimum(tt,400)[...,None]
    line=(np.minimum(np.abs(g[...,0]/4-np.round(g[...,0]/4)),np.abs(g[...,2]/4-np.round(g[...,2]/4)))<.012)
    near=np.exp(-tt/70)[...,None]; gc=np.array([.40,.44,.46])*(1-.12*line[...,None])*near+np.array([.50,.72,.82])*(1-near)
    gl=np.exp(-((g[...,0]/9)**2+((g[...,2]-1)/4.5)**2))[...,None]*np.array([.45,.05,.08]); on=tt<1e8; I[on]=(gc+gl)[on]; Zb[on]=1/np.maximum(tt[on],.1)
    pz=-eye[2]/d[...,2]; p=(eye+d*pz[...,None]-LIFT)@ROT; jag=np.where(p[...,1]>0,np.interp(p[...,0],*LIP[1]),np.interp(p[...,0],*LIP[-1])); mask=(np.abs(p[...,1])<(width(p[...,0]) if mode=='old' else jag))&(np.abs(p[...,0])<HALF)&(pz>0)
    dl=d@ROT
    if mode=="old":
        q=-dl[...,2]; I[mask]=(tex(p[...,0]+dl[...,0]/q*3,p[...,1]+dl[...,1]/q*3)/255)[mask]; Zb[mask]=(1/pz)[mask]
        e=np.abs(np.abs(p[...,1])-width(p[...,0]));m=(e<.06)&(np.abs(p[...,0])<HALF)&(pz>0);I[m]=(1.2,1,.95)
    else:
        T,C,ins,rocks=G; T=T.copy()
        for a,b,cen,_ in rocks: T[a:b]+=np.array([.25*np.sin(t*6.28+cen[0]),.18*np.cos(t*6.28+cen[1]*3),0])
        Zi=np.zeros((h,w)); I[mask]=0; P=proj(world(T),eye,R)
        sel=np.ones(len(T),bool)
        for a,b,_,front in rocks:
            if front: sel[a:b]=False
        raster(P[sel],C[sel],Zi,I,mask,True); Zb[mask]=(1/pz)[mask]*.999
        raster(P[~sel],C[~sel],Zb,I,mask,False)
    if figure:
        x,z=-3.6,3.6; T=[];C=[]
        for lo,hi in(((-1,2,-.5),(1,4,.5)),((-.6,4,-.6),(.6,5.2,.6)),((-2,2,-.5),(-1.03,4,.5)),((1.03,2,-.5),(2,4,.5)),((-1,0,-.5),(-.03,2,.5)),((.03,0,-.5),(1,2,.5))):
            a,b=box(np.array(lo)*.62+(x,0,z),np.array(hi)*.62+(x,0,z),(.80,.82,.86)); T+=a;C+=b
        raster(proj(np.array(T),eye,R),np.array(C,float),Zb,I,mask,False)
    im=I.reshape(H,S,W,S,3).mean((1,3)); hot=np.clip(im-.85,0,2)+im*0
    def blur(a,r): return np.asarray(Image.fromarray((np.clip(a,0,1)*255).astype('uint8')).filter(ImageFilter.GaussianBlur(r)))/255.
    im=im+blur(hot*1.2,4)*.8+blur(hot*1.2,16)*.9
    return Image.fromarray((np.clip(1-np.exp(-im) if False else im,0,1)*255).astype('uint8'))
def pair(a):
    eye=(9.5*np.sin(a),4.2+1.0*np.sin(a*1.3),15.5*np.cos(a)); out=Image.new("RGB",(W*2+10,H+40),(18,19,24)); g=ImageDraw.Draw(out); f=ImageFont.load_default(22)
    for i,(m,n) in enumerate((("old","Now: one picture behind the opening"),("new","New: a real chasm"))): g.text((i*(W+10)+10,7),n,fill="white",font=f); out.paste(render(eye,m,a),(i*(W+10),40))
    return out
if __name__=="__main__":
    o=sys.argv[1];n=int(sys.argv[2]) if len(sys.argv)>2 else 1; os.makedirs(o,exist_ok=True); print(len(G[0]),"triangles")
    if n==1:
        z=Image.new("RGB",(W*2+10,(H+40)*2)); z.paste(pair(0.),(0,0)); z.paste(pair(.6),(0,H+40)); z.save(o+"/still.png")
    else:
        for i in range(n): pair(.62*np.sin(i/n*2*np.pi)).save(f"{o}/f{i:03d}.png")
