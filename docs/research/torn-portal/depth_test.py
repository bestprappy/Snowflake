"""Offline test: three ways to fill the same cut. Flat texture, one picture behind the opening, and walls with ragged layers.
Usage: python depth_test.py out.png"""
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFont

W,H,S=640,400,2; w,h=W*S,H*S
rng=np.random.default_rng(3); P=rng.uniform(0,6.28,(12,4)); K=rng.uniform(.4,2.6,(12,2))
def tex(u,v):                      # purple marble with red veins
    a=sum(np.sin(K[i,0]*u*1.3+K[i,1]*v*1.6+P[i,0]+1.4*np.sin(K[i,1]*u*.7+P[i,1]))for i in range(6))/3
    vein=np.exp(-np.abs(a)*7); body=.5+.5*np.sin(a*3+v)
    return np.stack([28+30*body+200*vein,8+8*body+18*vein,48+60*body+70*vein],-1)
def teeth(u,k):                    # ragged edge of layer k, how far it reaches into the opening
    x=u*(.75+.12*k)+P[k%12,0]*3; f=x-np.floor(x); r=np.modf(np.abs(np.sin(np.floor(x)*127.1+k*31.7))*43758.5)[0]
    return (.12+.62*r)*np.clip(1-np.abs(f-.5-.25*(r-.5))*2.3,0,1)
def draw(eye,mode,half=1.25,deep=7.):
    X,Y=np.meshgrid((np.arange(w)+.5-w/2)/w*1.35,-(np.arange(h)+.5-h/2)/w*1.35)
    f=-np.array(eye,float); f/=np.linalg.norm(f); r=np.cross(f,[0,1,0]); r/=np.linalg.norm(r); up=np.cross(r,f)
    d=f+X[...,None]*r+Y[...,None]*up; t=-eye[2]/d[...,2]; p=eye+d*t[...,None]
    img=np.array([96,178,206.])+np.array([-30,-34,-14])*np.clip(Y*2.2+.3,0,1)[...,None]
    c,s=np.cos(.5),np.sin(.5); u,v=p[...,0]*c+p[...,1]*s,-p[...,0]*s+p[...,1]*c
    dn=-d[...,2]; du,dv=(d[...,0]*c+d[...,1]*s)/dn,(-d[...,0]*s+d[...,1]*c)/dn; ins=np.abs(v)<half
    if mode=="flat": col=tex(u,v)
    elif mode=="plane": col=tex(u+du*3,v+dv*3)
    else:
        side=np.where(dv>0,1,-1); wd=np.clip((side*half-v)/np.where(np.abs(dv)<1e-6,1e-6,dv),0,deep)      # depth where the ray meets a wall
        uw=u+du*wd; ridge=.5+.5*np.sin(uw*5+2*np.sin(uw*1.7+side)); wall=np.stack([26+120*ridge**6,6+10*ridge,44+60*ridge],-1)
        back=tex(u+du*deep,v+dv*deep)*.35+np.array([150,10,38])*np.exp(-(v+dv*deep)**2*.5)[...,None]
        fade=np.exp(-wd/4.2)[...,None]; col=np.where((wd<deep)[...,None],wall*fade+np.array([70,4,26])*(1-fade)*.6,back)
        for k,z in enumerate([5.6,4.4,3.3,2.3,1.4,.7]):                                                     # far to near, so that near covers far
            uu,vv=u+du*z,v+dv*z; g=np.abs(vv)-(half-teeth(uu+(vv>0)*17.3,k)); on=(g>0)&(z<=wd+.05)
            sh=np.exp(-z/3.2); base=np.array([44,20,86.])*sh*(.7+.6*np.clip(g*2,0,1))[...,None]+np.array([60,3,24])*(1-sh)
            rim=np.exp(-g*22)[...,None]*np.array([255,60,70])*(.35+.65*sh); col=np.where(on[...,None],base+rim,col)
    img=np.where(ins[...,None],col,img); e=np.abs(np.abs(v)-half); img[e<.045]=(255,232,220)
    img+=np.array([255,70,60])*(np.exp(-e*9)*.45*(e>=.045))[...,None]
    return Image.fromarray(img.clip(0,255).astype('uint8')).resize((W,H),Image.LANCZOS)
if __name__=="__main__":
    out=Image.new("RGB",(W*3+20,H*2+50),(18,19,24)); g=ImageDraw.Draw(out); font=ImageFont.load_default(20)
    for i,(m,t) in enumerate([("flat","1. Flat texture"),("plane","2. One picture behind the opening"),("room","3. Walls and ragged layers")]):
        g.text((i*(W+10)+10,6),t,fill="white",font=font)
        for j,e in enumerate([(0.,.6,9.),(4.8,-1.6,7.6)]): out.paste(draw(np.array(e),m),(i*(W+10),36+j*(H+10)))
    out.save(sys.argv[1])
