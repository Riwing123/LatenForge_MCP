"""Opt-in regression of isolated contour travel on every local study face."""
from collections import defaultdict
import os
from tempfile import TemporaryDirectory

import numpy as np


def measure(axes,p):
    # The inverse displacement is sampled on an offset grid. Evaluate the
    # bilinear function directly, avoiding 1/32-cell OpenCV fractions in an
    # iterative forward solve. Check all four corners of every grid cell.
    from app.portrait_flow import grids
    (pitch,x,y,f),=grids(axes)
    v=f/pitch
    dx,dy=np.diff(v,axis=1),np.diff(v,axis=0)
    lo,hi=1.,1.
    for a in (dx[:-1],dx[1:]):
        for b in (dy[:,:-1],dy[:,1:]):
            j=(1-a[:,:,0])*(1-b[:,:,1])-a[:,:,1]*b[:,:,0]
            assert np.isfinite(j).all() and j.min()>.2,(axes[0]['id'],j.min())
            lo,hi=min(lo,float(j.min())),max(hi,float(j.max()))
    target=p/pitch-[x,y]
    delta=np.zeros_like(target)
    for _ in range(60):
        q=target+delta
        i=np.clip(q[:,0].astype(int),0,v.shape[1]-2)
        j=np.clip(q[:,1].astype(int),0,v.shape[0]-2)
        u,h=np.clip(q[:,0:1]-i[:,None],0,1),np.clip(q[:,1:2]-j[:,None],0,1)
        grad_y=(1-u)*dy[j,i]+u*dy[j,i+1]
        err=v[j,i]+u*dx[j,i]+h*grad_y-delta
        if np.max(abs(err))<.001:return delta,lo,hi
        # A unit Newton step can jump over a steep transition into a
        # different grid cell. Limit each landmark to one cell per step.
        grad_x=(1-h)*dx[j,i]+h*dx[j+1,i]
        jac=np.eye(2)-np.stack([grad_x,grad_y],axis=2)
        step=np.linalg.solve(jac,err[:,:,None])[:,:,0]
        delta+=step/np.maximum(1.,np.max(abs(step),axis=1,keepdims=True))
    raise AssertionError('Could not map landmarks through frozen contour')


def check():
    from . import fixtures as study
    from app.portrait_axes import Setting, freeze
    from app.portrait_assets import transient
    from app.portrait_atlas import bank, RES
    if bank() is None:raise RuntimeError('Prepare the local atlas first')
    anchors=[33,263,133,362,468,473,61,291,1,98,327,13,14,152,10,70,300]
    left=[127,234,93,132,58,172,136,150,149,176,148]
    right=[356,454,323,361,288,397,365,379,378,400,377]
    travel=defaultdict(list)
    minimum,maximum=1.,1.
    for key,case in study.cases().items():
        if not {'face.slim','face.cheekbones'}.issubset(case['ids']):continue
        book,_,pool,p=study.load_case(key)
        frame=book['face.slim']['both'][0]['frame']

        def layer(uid,value,side='both',tuning=(1.,1.)):
            return freeze(Setting(id=uid,value=value,side=side,person=0),book[uid][side],tuning)

        with transient(pool):
            for uid,index,direction in [('face.slim',4,1),('face.cheekbones',1,-1)]:
                for sign in (-1,1):
                    last=0.
                    for level in (25,50,75,100):
                        axis=layer(uid,level*sign)
                        delta,lo,hi=measure([axis],p)
                        drift=delta@frame.axes.T*100/RES
                        width=(drift[left[index],0]-drift[right[index],0])*direction*sign
                        assert np.max(abs(drift[anchors]))<.025,(uid,key,'organ drift')
                        assert width>last,(uid,key,sign,level,'non-monotone')
                        if uid=='face.cheekbones':
                            assert np.max(abs(drift[[172,397,150,379]]))<.08,(uid,key,'jaw spill')
                        last=width
                        travel[uid,level*sign].append(width)
                    for side,protected in [('left',right),('right',left)]:
                        delta,_,_=measure([layer(uid,sign*75,side)],p)
                        assert np.max(abs(delta[protected]))<.01,(uid,key,side,'other side moved')
            for sign in (1,-1):
                for tuning in ((1.,1.),(1.75,1.8)):
                    axes=[layer('face.slim',sign*100,tuning=tuning),
                          layer('face.cheekbones',-sign*100,tuning=tuning)]
                    delta,lo,hi=measure(axes,p)
                    assert np.max(abs(delta[anchors]))<.045,key
                    minimum,maximum=min(minimum,lo),max(maximum,hi)
    assert travel,'No suitable study samples'
    for (uid,n),values in sorted(travel.items()):
        print(uid,n,len(values),'median face-width percentage',round(float(np.median(values)),3))
        if abs(n)==50:assert 3.0<np.median(values)<5.7
    print('combined inverse cell area',minimum,maximum)


if __name__=='__main__':
    with TemporaryDirectory() as scratch:
        os.environ['PHOTOCORE_PROJECT']=scratch
        check()
