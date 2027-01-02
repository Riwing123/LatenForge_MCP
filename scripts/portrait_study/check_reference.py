"""Check the local study against raw numerical inputs. No live application output.

python -m scripts.portrait_study.check_reference PATH_TO_DECODED_DIRECTORY
The raw path uses bilinear lookup on the nonuniform input grid. The production
path uses the fitted regular lattice, carried in the saved layer and inverted.
Both share the same inferred photo registration and direction mapping, so these
errors cannot quantify semantic correctness or appearance in a commercial app.
"""
import argparse
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory

import cv2 as cv
import numpy as np
from pydantic import TypeAdapter

from .fit_atlas import read, TARGET


def compare(directory):
    from . import fixtures as t
    from app.portrait import FEATURES
    from app.portrait_assets import transient
    from app.portrait_atlas import bank, sources, mesh_grids, ROUTES, MIX
    from app.portrait_axes import Axis, Setting, freeze
    assert bank() is not None
    schema=TypeAdapter(Axis)
    x,y,a,table,events=read(directory)
    width=float(a[32,0]-a[0,0])
    active=set()
    results=[]
    for key in ['neutral_front-1','neutral_front-4','smiling_front-1','spot-1']:
        book,_,pool,_=t.load_case(key)
        fr=book['face.slim']['both'][0]['frame']
        fr.fit()
        step=2
        ij=np.s_[::step,::step]
        xy=(fr.map[ij]-88)*(width/72)+np.array([640,516],np.float32)
        u=np.interp(xy[:,:,0],x,np.arange(len(x)),left=-2,right=len(x)+2).astype('float32')
        v=np.interp(xy[:,:,1],y,np.arange(len(y)),left=-2,right=len(y)+2).astype('float32')
        i,j=np.indices(u.shape,dtype='float32')
        q=np.stack([j,i],axis=2)*step+fr.origin.astype('float32')
        for uid in sorted(set(ROUTES)|set(MIX)|{'contour.balance_chin'}):
            if 'both' not in book.get(uid,{}):continue
            for sign in ([-1,1] if FEATURES[uid].get('ends') else [1]):
                weights=sources(uid,sign<0,fr.lower)
                raw=np.zeros_like(q)
                for field,gain in weights:
                    event,direction=field.rsplit('_',1)
                    info=events[event]
                    names=([info['positive' if direction=='pos' else 'negative']]
                           if info['bidirectional'] else info['applications'])
                    for name in names:
                        active.add(name)
                        raw+=cv.remap(table[name],u,v,cv.INTER_LINEAR)*(gain*float(info['scale']))
                raw=raw@fr.axes.astype('float32')*(fr.D/width)*fr.safe[ij][:,:,None]
                mag=np.linalg.norm(raw,axis=-1)
                assert mag.max()>0,(uid,sign,key)
                active_mask=mag>.03*mag.max()
                raw=raw[active_mask]
                centers=q[active_mask]
                for level in (25,50,75,100):
                    setting=Setting(id=uid,value=sign*level,person=0,side='both')
                    with transient(pool):
                        layer=schema.validate_python(freeze(setting,book[uid]['both'])).model_dump()
                        (pitch,l,top,f),=mesh_grids([layer])
                    target=raw*(level/100)
                    # Sample the inverse at the forward target of each reference point.
                    dest=centers+target/pitch-np.array([l,top],np.float32)
                    got=cv.remap(f,dest[:,None,:],None,cv.INTER_LINEAR)[:,0]
                    err=np.linalg.norm(got-target,axis=1)
                    assert np.isfinite(err).all()
                    results.append(dict(sample=key,uid=uid,level=level*sign,points=len(err),
                        mean_px=float(err.mean()),p95_px=float(np.percentile(err,95)),
                        relative_rms=float(np.linalg.norm(got-target)/np.linalg.norm(target))))
        print('sample',key,'observations',len(results),flush=True)
    assert active==set(table),sorted(set(table)-active)
    data=dict(mode='static numerical replay only, not vendor renders',fields=len(active),
              controls=len({r['uid'] for r in results}),rows=results)
    (TARGET/'comparison.json').write_text(json.dumps(data,indent=1),'utf8')
    print('fields',len(active),'controls',data['controls'],'results',len(results))
    for k in ('mean_px','p95_px','relative_rms'):
        print(k,'median/p95/max',np.percentile([r[k] for r in results],[50,95,100]))
    print('largest relative deviations',sorted((np.median([r['relative_rms'] for r in results if r['uid']==uid]),uid)
                                                for uid in {r['uid'] for r in results})[-8:])


def check_centers():
    from . import fixtures as t
    from app.portrait_assets import transient
    from app.portrait_atlas import mesh_grids
    from app.portrait_axes import Setting, freeze
    drift=[]
    for sample,c in t.cases().items():
        if 'eye.pupil' not in c['ids']:continue
        book,_,pool,p=t.load_case(sample)
        for n in (-100,100):
            with transient(pool):
                setting=Setting(id='eye.pupil',side='both',value=n,person=0)
                axis=freeze(setting,book[setting.id]['both'])
                (pitch,x,y,f),=mesh_grids([axis])
                pts=(p[[468,473]]/pitch-[x,y]).astype('float32')
                d=cv.remap(f,pts[:,None],None,cv.INTER_LINEAR)[:,0]
                drift.append(float(np.linalg.norm(d,axis=1).max()))
    print('pupil observations',len(drift),'maximum centre drift in pixels',max(drift))
    assert max(drift)<.1


def exercise():
    from . import fixtures as t
    from app.portrait import FEATURES
    from app.portrait_atlas import DETAIL_AXES, LIFT_AXES
    from app.portrait_axes import Axis, Setting, freeze
    from app.portrait_assets import transient
    schema=TypeAdapter(Axis)
    rows=[]
    seen=set()
    for sample,c in t.cases().items():
        required=set(c['ids'])-seen
        if not required:continue
        book,_,pool,_=t.load_case(sample)
        for uid in sorted(required):
            ref=t.render_case(sample,uid,0,100,100)
            for sign in ([-1,1] if FEATURES[uid].get('ends') else [1]):
                changes=[]
                for n in (35,90):
                    got=t.render_case(sample,uid,n*sign,100,100)
                    assert np.isfinite(got).all(),(sample,uid,sign)
                    changes.append(float(np.abs(got-ref).mean()))
                assert changes[1]>changes[0]>0,(uid,sign,changes)
                with transient(pool):
                    s=Setting(id=uid,side='both',value=90*sign,person=0)
                    axis=schema.validate_python(freeze(s,book[uid]['both']))
                if uid in DETAIL_AXES|LIFT_AXES:
                    attenuated=t.render_case(sample,uid,90*sign,100,0)
                    assert np.max(abs(attenuated-got))>0,(uid,sign,'inactive second slider')
                rows.append(dict(sample=sample,uid=uid,sign=sign,mesh=bool(axis.meshes),
                                 change_35=changes[0],change_90=changes[1]))
            seen.add(uid)
        print('tested',sample,len(required),flush=True)
    assert seen==set(FEATURES)
    (TARGET/'responses.json').write_text(json.dumps(rows,indent=1),'utf8')
    print('controls',len(seen),'directions',len(rows),'with fitted mesh',len({r['uid'] for r in rows if r['mesh']}))


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('directory',type=Path)
    parser.add_argument('--pixels',action='store_true')
    args=parser.parse_args()
    with TemporaryDirectory() as scratch:
        os.environ['PHOTOCORE_PROJECT']=scratch
        compare(args.directory)
        if args.pixels:
            exercise()
            check_centers()
