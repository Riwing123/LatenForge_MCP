"""Frozen v2 curves and v3 local transforms in master pixels. No model I/O.

Each one-dimensional stroke has a measured spine, two independent transverse
falloffs and a signed, smooth longitudinal profile. Build a stationary velocity
field first. Integrate its inverse once per person, not once per slider/pixel.
The resulting sampling offsets join the existing render in a single pass.
"""
from functools import lru_cache
import math
from typing import Literal

import cv2 as cv
import numpy as np
from pydantic import Field, model_validator

from .warp import Strict


class Stroke(Strict):
    # x, y, profile, radius on -N, radius on +N. The first and last samples
    # fade to zero. N is the clockwise normal of tangent in screen coordinates.
    side: Literal['left','right','both']
    tangent: tuple[float, float]
    delta: tuple[float, float]
    path: list[tuple[float, float, float, float, float]] = Field(min_length=3, max_length=32)
    # x, y, protected core, feather width
    locks: list[tuple[float, float, float, float]] = Field(default_factory=list, max_length=12)

    @model_validator(mode='after')
    def valid(self):
        if abs(math.hypot(*self.tangent)-1) > .001:
            raise ValueError('直调投影轴无效')
        last = -math.inf
        for x,y,q,r,s in self.path:
            t = x*self.tangent[0]+y*self.tangent[1]
            if t <= last or min(r,s)<=0 or abs(q)>1.01:
                raise ValueError('直调路径无效')
            last = t
        if any(r<0 or f<=0 for _,_,r,f in self.locks):
            raise ValueError('直调保护区无效')
        return self


def _profile(knots):
    """Shape-preserving cubic Hermite interpolation, zero slope at both ends."""
    t, values = knots[:,0], knots[:,1:]
    dt = np.diff(t)
    slopes = np.diff(values,axis=0)/dt[:,None]
    left,right = slopes[:-1],slopes[1:]
    d = np.zeros_like(values)
    np.divide(2*left*right, left+right, out=d[1:-1], where=left*right>0)
    # Tabulate at sub-pixel spacing. Never allocate proportional to sensor size.
    count = max(64,min(4096, math.ceil((t[-1]-t[0])*4)))
    index = np.linspace(t[0],t[-1],count)
    i = np.searchsorted(t[1:-1],index)
    u = ((index-t[i])/dt[i])[:,None]
    blend = u*u*(3-2*u)
    out = values[i]+blend*(values[i+1]-values[i])
    out += (d[i]*(1-u)-d[i+1]*u)*(u*(1-u)*dt[i,None])
    return out.astype('float32')


def _smooth(t):
    t = np.clip(t,0,1)
    return t*t*(3-2*t)


@lru_cache(96)
def _raster(pitch,tangent,path,locks):
    # Align all grids to the same document origin, including on export tiles.
    e = np.array(tangent)
    n = np.array([-e[1],e[0]])
    k = np.array(path)
    k[:,:2] /= pitch
    k[:,3:] /= pitch
    edges = np.vstack((k[:,:2]-k[:,3:4]*n, k[:,:2]+k[:,4:5]*n))
    lo = np.floor(edges.min(0)).astype(int)-3
    hi = np.ceil(edges.max(0)).astype(int)+4
    if max(hi-lo)>1280:
        raise ValueError('直调区域超过人物尺度')
    # Work locally to retain precision far from the top-left corner.
    k[:,:2] = (k[:,:2]-lo) @ np.array([e,n]).T
    t0,t1 = k[0,0],k[-1,0]
    table = _profile(k)
    w,h = hi-lo
    x = np.arange(w,dtype='float32')[None,:]
    y = np.arange(h,dtype='float32')[:,None]
    tx = (e[0]*x + e[1]*y-t0)*((len(table)-1)/(t1-t0))
    # One table fetch for spine, gain and both radii. End gains are zero.
    spine, gain, neg, pos = cv.split(cv.remap(table[None],tx.astype('float32'),
                         np.zeros((h,w),'float32'),cv.INTER_LINEAR,borderMode=cv.BORDER_REPLICATE))
    z = n[0]*x+n[1]*y-spine
    dist = np.abs(z)/np.where(z<0,neg,pos)
    gain *= 1-_smooth(dist)
    for cx,cy,core,fade in locks:
        radius = np.hypot(x-(cx/pitch-lo[0]),y-(cy/pitch-lo[1]))
        gain *= _smooth((radius-core/pitch)/(fade/pitch))
    gain.flags.writeable = False
    return int(lo[0]),int(lo[1]),gain


def _speed_limit(v):
    # Limit the steepest local change before integration, including co-directed
    # edits such as width + canthus. Purely independent regions stay independent.
    dx = np.diff(v,axis=1)
    dy = np.diff(v,axis=0)
    steep = np.sum(dx[:-1]**2+dy[:,:-1]**2,axis=2)
    peak = math.sqrt(float(steep.max()))
    if peak > .55:
        # Smooth knee. Even a heavily stacked adjustment retains some response.
        v *= (.55+.20*math.tanh((peak-.55)/.20))/peak


def _inverse(v):
    # exp(-v) by scaling and squaring. Displacements here are in grid cells.
    # Smooth stationary motion preserves order across adjacent contour samples.
    h,w = v.shape[:2]
    x,y = np.meshgrid(np.arange(w,dtype='float32'),np.arange(h,dtype='float32'))
    v *= .125
    for _ in range(3):
        v += cv.remap(v,x-v[:,:,0],y-v[:,:,1],cv.INTER_LINEAR,borderMode=cv.BORDER_CONSTANT)
    return v


def _bounds(tiles):
    x0=min(x for x,y,a in tiles)
    y0=min(y for x,y,a in tiles)
    w=max(x+a.shape[1] for x,y,a in tiles)-x0
    h=max(y+a.shape[0] for x,y,a in tiles)-y0
    if max(w,h)>1600:
        raise ValueError('直调组合区域超过人物尺度')
    return x0,y0,np.zeros((h,w,2),'float32')


@lru_cache(12)
def _compose(pitch,records):
    from .portrait_fx import affine
    # Cap velocity separately for each anatomical region and side. A strong
    # smile must not reduce the strength of an unrelated brow adjustment.
    groups = {}
    for region,gain,delta,tangent,path,locks in records:
        if path:
            tile = _raster(pitch,tangent,path,locks)
            weight = np.asarray(delta,'float32')*(gain/pitch)
        else:
            tile = affine(pitch,tangent,delta)
            weight = gain/pitch
        groups.setdefault(region,[]).append((tile,weight))
    parts = []
    for items in groups.values():
        x,y,v = _bounds([tile for tile,d in items])
        for (l,t,a),d in items:
            b = v[t-y:t-y+a.shape[0],l-x:l-x+a.shape[1]]
            if a.ndim==3:
                b += a*d
            else:
                b[:,:,0] += a*d[0]
                b[:,:,1] += a*d[1]
        _speed_limit(v)
        parts.append((x,y,v))
    x,y,v = _bounds(parts)
    for l,t,b in parts:
        v[t-y:t-y+b.shape[0],l-x:l-x+b.shape[1]] += b
    if any(not record[4] for record in records):
        _speed_limit(v)
    a = _inverse(v)*pitch
    a.flags.writeable = False
    return x,y,a


def grids(axes):
    """Yield immutable inverse displacements. No fitting during export/replay."""
    from .portrait_atlas import mesh_grids
    yield from mesh_grids(axes)
    people = {}
    for a in axes:
        if not a.get('strokes') and not a.get('lenses'):
            continue
        records = people.setdefault((a['person'],a['pitch'],a.get('model','face')),[])
        for lens in a.get('lenses',()):
            region = (a['id'].split('.')[0],lens['side'])
            records.append((region,a['gain'],tuple(lens['motion']),tuple(lens['area']),(),()))
        for s in a['strokes']:
            region = (a['id'].split('.')[0],s['side'])
            records.append((region,a['gain'],tuple(s['delta']),tuple(s['tangent']),
                            tuple(map(tuple,s['path'])),tuple(map(tuple,s.get('locks',())))))
    for (_,pitch,_),records in people.items():
        yield pitch,*_compose(pitch,tuple(sorted(records)))


def tiles(axes,sx,sy,roi):
    """Sample the same global displacement function at any zoom or crop."""
    x,y,w,h = roi
    for pitch,l,t,a in grids(axes):
        px,py = sx*pitch, sy*pitch
        x0,y0 = max(x,math.floor(l*px)), max(y,math.floor(t*py))
        x1,y1 = min(x+w,math.ceil((l+a.shape[1])*px)), min(y+h,math.ceil((t+a.shape[0])*py))
        if x0>=x1 or y0>=y1:
            continue
        xs = (np.arange(x0,x1,dtype='float64')/px-l).astype('float32')
        out = np.empty((y1-y0,x1-x0,2),'float32')
        for start in range(y0,y1,256):
            stop = min(start+256,y1)
            ys = (np.arange(start,stop,dtype='float64')/py-t).astype('float32')
            gx,gy = np.meshgrid(xs,ys)
            out[start-y0:stop-y0]=cv.remap(a,gx,gy,cv.INTER_LINEAR)
        out *= np.array([sx,sy],'float32')
        yield x0,y0,out
