"""Opt-in regression on the local Face Research Lab and IMM research archive.

This measures computed motion, not attractiveness. New v2 tuning has seen
these cases, so the original calibration split is now a regression set.
"""
from collections import Counter, defaultdict

import cv2 as cv
import numpy as np

from app.portrait import FEATURES
from app.portrait_axes import CurveAxis, Setting, TRAVEL, face_axes, freeze, unit, normal
from app.portrait_flow import grids
from app.portrait_geometry import PATHS
from .sources import cache_file, holdout, samples


def measure(axes,p):
    """Invert the actual render map on source landmarks and check cell orientation."""
    pitch,x,y,field = next(grids(axes))
    v = field/pitch
    dx = np.diff(v,axis=1)[:-1]
    dy = np.diff(v,axis=0)[:,:-1]
    area = (1-dx[:,:,0])*(1-dy[:,:,1])-dx[:,:,1]*dy[:,:,0]
    assert np.isfinite(area).all() and area.min()>.20, (axes[0]['id'],area.min())
    origin = p/pitch-[x,y]
    delta = np.zeros_like(origin)
    # Under strong compression an undamped inverse iteration oscillates.
    for _ in range(18):
        at = (origin+delta).astype('float32')
        sample = cv.remap(v,at[:,None],None,cv.INTER_LINEAR)[:,0]
        delta = delta+.63*(sample-delta)
    assert np.max(np.abs(sample-delta))<.055
    return delta,float(area.min()),float(area.max())


def probes(p):
    """Independent targets. Each row is a point and expected positive direction."""
    u = unit(p[263]+p[362]-p[33]-p[133])
    v = normal(u)
    result = defaultdict(list)
    def add(key,idx,direction):
        result[key].extend((j,direction) for j in idx)
    for k,sgn in enumerate((-1,1)):
        o = sgn*u
        a,b = PATHS['eye'][k][0],PATHS['eye'][k][8]
        t = unit(p[a]-p[b])
        brow = PATHS['brow'][2*k]
        cheek,soft,near,jaw,flank,wing,corner = (
            (234,132,58,172,150,98,61),(454,361,288,397,379,327,291))[k]
        add('face.slim',[soft,near,jaw],-o)
        add('face.cheekbones',[cheek],o)
        add('face.jaw_width',[jaw],o)
        add('face.taper',[near,jaw,flank],-o)
        add('nose.ala',[wing],o)
        add('eye.width',[a],t)
        add('eye.width',[b],-t)
        add('eye.inner',[b],-t)
        add('eye.outer',[a],t)
        add('eye.tilt',[a],-v)
        add('eye.tilt',[b],v)
        add('brow.peak',[brow[2]],-v)
        add('brow.spacing',[brow[0]],o)
        add('brow.length',[brow[-1]],o)
        add('mouth.width',[corner],o)
        add('mouth.smile',[corner],-v)
    add('face.chin_length',[152],v)
    add('mouth.upper',[37,0,267],-v)
    add('mouth.lower',[84,17,314],v)
    return result


def run(photo,p,axes):
    targets = probes(p)
    def setting(uid,value):
        s = Setting(id=uid,value=value,side='both',person=0)
        return CurveAxis.model_validate(freeze(s,axes[uid]['both'])).model_dump(mode='json')
    for uid in TRAVEL:
        signs = (1,-1) if FEATURES[uid].get('ends') else (1,)
        for sign in signs:
            prev = None
            for step in (30,65,100):
                m,lo,hi = measure([setting(uid,sign*step)],p)
                peak = np.linalg.norm(m,axis=1)
                # 440 grid cells per face width, independent of resolution.
                assert max(peak[468:])<.05, (photo,uid,'iris',max(peak[468:]))
                assert max(peak[[13,14,1]])<.05, (photo,uid,'midline')
                if uid in ('mouth.upper','mouth.lower'):
                    assert max(peak[PATHS['lip'][1]])<.1,(photo,uid,'seam')
                if uid.startswith('face.'):
                    assert max(peak[PATHS['lip'][0]])<.7,(photo,uid,'lip')
                values = np.array([sign*m[i]@d for i,d in targets[uid]])
                assert values.min()>0,(photo,uid,sign,step,values)
                assert prev is None or np.all(values>prev),(photo,uid,prev,values)
                prev = values
                if uid=='face.slim':
                    assert peak[58]>peak[150] and peak[288]>peak[379],(photo,uid)
                if uid=='face.taper':
                    assert peak[58]<peak[150] and peak[288]<peak[379],(photo,uid)
                yield uid,lo,hi
    for sign in (1,-1):
        def strength(uid):
            # Stack face narrowing with narrowing, not with widening.
            if not FEATURES[uid].get('ends'):return 100
            return sign*(-100 if uid in ('face.jaw_width','face.cheekbones') else 100)
        m,lo,hi = measure([setting(uid,strength(uid)) for uid in TRAVEL],p)
        assert max(np.linalg.norm(m[468:],axis=1))<.05
        yield 'stack',lo,hi


def check():
    seen,ready,count = Counter(),Counter(),Counter()
    minimum,maximum = 1.,1.
    for group,view,archive,name in samples():
        if view=='outfit':break
        if not holdout(group):continue
        seen[view]+=1
        with np.load(cache_file(group,view),allow_pickle=False) as data:
            if 'face' not in data:continue
            p = data['face'].astype(float)
        image = cv.imdecode(np.frombuffer(archive.read(name),np.uint8),cv.IMREAD_GRAYSCALE)
        h,w = image.shape
        axes = face_axes(p,w,h,image)
        if not axes:continue
        ready[view]+=1
        for uid,lo,hi in run((group,view),p,axes):
            count[uid]+=1
            minimum = min(minimum,lo)
            maximum = max(maximum,hi)
    print('views',dict(seen),'eligible',dict(ready))
    print('axes',dict(count),'trials',sum(count.values()),'cell area',round(minimum,4),round(maximum,4))
    assert len(count)==18 and not any('profile' in view for view in ready)


if __name__=='__main__':
    check()
