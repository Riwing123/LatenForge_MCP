"""Frozen local portrait primitives. No per-frame detection or agent calls."""
from functools import lru_cache
from typing import Literal

import cv2 as cv
import numpy as np
from pydantic import Field

from .portrait_assets import array, put
from .warp import Strict

# x, y, x-radius, y-radius, cos, sin, full-weight core
Region = tuple[float,float,float,float,float,float,float]


class Lens(Strict):
    area: Region
    side: Literal['left','right','both']
    # Translation and two local basis vectors, all in document pixels.
    motion: tuple[float,float,float,float,float,float]


class Paint(Strict):
    area: Region
    op: Literal['tone','texture','smooth','shine','volume','spot','crease','balance',
                'eye','teeth','sculpt','shadow','brow','contour','definition','surface','whiten']
    colour: str|None = Field(default=None,pattern='^[0-9a-f]{64}$',exclude_if=lambda v:v is None)
    # L*, red/green, yellow/blue or operation-specific relative strengths.
    params: tuple[float,float,float]
    mask: str|None = Field(default=None,pattern='^[0-9a-f]{64}$')
    side: Literal['left','right','both']


def weights(area,x,y):
    cx,cy,rx,ry,c,s,core = area
    dx,dy = x-cx,y-cy
    u,v = (dx*c+dy*s)/rx,(dy*c-dx*s)/ry
    f = np.clip((1-np.sqrt(u*u+v*v))/(1-core),0,1)
    return u,v,f*f*(3-2*f)


@lru_cache(80)
def affine(pitch,area,motion):
    cx,cy,rx,ry,c,s,core = area
    r = np.array([np.hypot(c*rx,s*ry),np.hypot(s*rx,c*ry)])
    lo = np.floor((np.array([cx,cy])-r)/pitch).astype(int)-2
    hi = np.ceil((np.array([cx,cy])+r)/pitch).astype(int)+3
    if max(hi-lo)>1500 or min(rx,ry,pitch)<=0 or not 0<=core<1:
        raise ValueError('人像局部范围无效')
    x = np.arange(lo[0],hi[0],dtype='float32')[None,:]*pitch
    y = np.arange(lo[1],hi[1],dtype='float32')[:,None]*pitch
    u,v,f = weights(area,x,y)
    tx,ty,ax,ay,bx,by = motion
    a = np.stack(((tx+ax*u+bx*v)*f,(ty+ay*u+by*v)*f),axis=2).astype('float32')
    a.flags.writeable = False
    return int(lo[0]),int(lo[1]),a


class Matte:
    """A proxy mask is persisted once, only if the user uses that region."""
    def __init__(self,alpha):
        self.alpha = np.ascontiguousarray(alpha,dtype='uint8')
        self.key = None

    def freeze(self):
        if self.key is None:
            self.key = put(self.alpha)
        return self.key

    def covers(self,area,w,h):
        # A valid mask elsewhere in the portrait is not evidence that this
        # particular cheek, neck, or eyelid is visible.
        cx,cy,rx,ry,c,s,_=area
        offsets=np.linspace(-.8,.8,11)
        u,v=np.meshgrid(offsets,offsets)
        x=np.rint((cx+rx*c*u-ry*s*v)*self.alpha.shape[1]/w).astype(int)
        y=np.rint((cy+rx*s*u+ry*c*v)*self.alpha.shape[0]/h).astype(int)
        ok=(u*u+v*v<.68)&(x>=0)&(x<self.alpha.shape[1])&(y>=0)&(y<self.alpha.shape[0])
        return bool(np.any(self.alpha[y[ok],x[ok]]>48))


def _blur(a,sigma):
    sigma=max(.55,min(32.,float(sigma)))
    if sigma<6:return cv.GaussianBlur(a,(0,0),sigma)
    # Three box passes approximate the optical low pass in constant work per
    # pixel. Avoid hundreds of filter taps per channel on a high-res export.
    size=2*int(sigma)+1
    for _ in range(3):
        a=cv.blur(a,(size,size))
    return a


def _effect(rgb,op,q,ref,alpha,colour=None):
    # RGB is float, linear Rec.2020. Preserve signed values and unbounded
    # highlights. Do not convert the rest of the document through display RGB.
    a,b,c = q
    if op in ('surface','whiten'):
        from . import icc
        encoded=icc.convert(np.ascontiguousarray(rgb),'linear-rec2020','srgb',np.float32)
        x=np.clip(encoded,0,1)
        if op=='surface':
            # Contrast confidence and luminance gating on a nine-tap mean.
            # Scale the tap spacing with the face at the render resolution.
            step=max(.5,min(4.,ref/335))
            d=int(np.ceil(4*step))
            kernel=np.zeros(2*d+1,'float32')
            for tap in range(-4,5):
                p=d+tap*step
                j=int(p)
                kernel[j]+=(1-p+j)/9
                if j+1<len(kernel):kernel[j+1]+=(p-j)/9
            def filt(t):return cv.sepFilter2D(t,-1,kernel,kernel)
            avg=filt(x)
            contrast=filt(np.minimum(1,((x-avg)*7.07)**2).mean(axis=2))
            gate=np.clip((np.minimum(x[:,:,0],avg[:,:,0]-.1)-.2)*4,0,1)
            target=x+(avg-x)*np.minimum(.92,gate*a/(1+10*contrast))[:,:,None]
        else:
            lut=array(colour)
            if lut.shape!=(32,32,32,3) or lut.dtype!=np.float32:raise ValueError('肤色映射异常')
            # The local fit averages pairs of bins in each dimension.
            pos=np.clip((x*63-.5)/2,0,31)
            ix=np.minimum(pos.astype('int32'),30)
            frac=pos-ix.astype('float32')
            target=np.zeros_like(x)
            for i in range(8):
                point=[(i>>k)&1 for k in range(3)]
                coeff=np.ones(x.shape[:2],'float32')
                for k,hi in enumerate(point):coeff*=frac[:,:,k] if hi else 1-frac[:,:,k]
                target+=lut[tuple(ix[:,:,k]+v for k,v in enumerate(point))]*coeff[:,:,None]
            target=x+(target-x)*a
        out=icc.convert(np.ascontiguousarray(target),'srgb','linear-rec2020',np.float32)
        gate=np.all((encoded>=0)&(encoded<=1),axis=2)
        return (out-rgb)*(alpha*gate)[:,:,None]
    Y = cv.transform(rgb,np.array([[.2627,.6780,.0593]],'float32'))
    light = np.maximum(Y,.0001)
    vis = np.clip(light*25,0,1)*np.clip((1.15-light)*4,0,1)
    if op in ('smooth','texture','spot','crease','shine','volume','balance','shadow','definition'):
        fine = _blur(rgb,ref*.010)
        mean = cv.transform(fine,np.array([[.2627,.6780,.0593]],'float32'))
        detail = (Y-mean)/(light+.052)
        protect = 1/(1+(detail*4.8)**2)
        if op in ('balance','shine','volume','shadow','definition'):
            low = _blur(fine,ref*(.054 if op!='shine' else .106))
            base = cv.transform(low,np.array([[.2627,.6780,.0593]],'float32'))
            residual = (Y-base)/(light+.055)
        if op=='smooth':
            # Do not blur across high-contrast edges. Keep part of the
            # microtexture even under a strong skin finish.
            return (fine-rgb)*(alpha*vis*protect*a)[:,:,None]
        if op=='texture':
            return (rgb-fine)*(alpha*vis*protect*a)[:,:,None]
        if op=='balance':
            local = low*(light/(base.clip(.002)+.002))[:,:,None]
            return (local-rgb)*(alpha*vis*protect*a)[:,:,None]
        if op=='spot':
            redness = rgb[:,:,0]-fine[:,:,0]-(Y-mean)
            candidate = np.maximum(-detail,redness/(light+.035)*1.7)
            cover = np.clip((candidate-.025)*7,0,1)*np.clip((.60-np.abs(detail))*4,0,1)
            return (fine-rgb)*(alpha*vis*cover*a)[:,:,None]
        if op=='crease':
            correction = np.clip(-detail,0,.24)*a
        elif op=='shine':
            correction = -np.clip(residual,0,.55)*np.clip((Y-.17)*3,0,1)*a
        elif op=='definition':
            correction = np.clip((mean-base)/(light+.08),-.18,.18)*a
        else:
            correction = np.clip(-residual,0,.44)*a
            if op=='volume':correction += .052*a
        return rgb*(alpha*vis*correction*protect)[:,:,None]
    if op in ('eye','teeth'):
        chroma = (rgb.max(2)-rgb.min(2))/(light+.03)
        select = np.clip((Y-.07)*7,0,1)*np.clip((.98-chroma)*1.85,0,1)
        if op=='teeth':
            # Neutralize yellow on bright enamel. Red lips and dark gaps
            # are excluded both by the inner-lip polygon and by colour.
            target = (Y[:,:,None]-rgb)*a+rgb*(.21*a)
        else:
            target = rgb*(.52*a)+(Y[:,:,None]-rgb)*(.34*a)
        return target*(alpha*select*vis)[:,:,None]
    if op=='brow':
        vis = np.clip((.42-Y)*3.1,0,1)
        return rgb*(-a*alpha*vis)[:,:,None]
    if op in ('contour','sculpt'):
        return rgb*(alpha*vis*a)[:,:,None]
    # Local lightness in perceptual units, plus two opponent-colour
    # directions with nearly zero change in linear luminance.
    d = np.clip(3*a/(116*np.cbrt(light)), -.50,.70)
    tint = np.array([.013*b+.004*c,-.005*b+.0006*c,-.024*c],'float32')
    return (rgb*d[:,:,None]+light[:,:,None]*tint)*(alpha*vis)[:,:,None]


def paint(source,axes,w,h,meta,*,block=1024):
    """Apply source-space masks before the single geometric sampling stage."""
    actions = [(a,p) for a in axes for p in a.get('paints',())]
    if not actions:return source
    out = source.copy()
    sx,sy = w/meta['w'],h/meta['h']
    # Stable order for a saved edit, irrespective of which slider moved last.
    def order(pair):
        a,p = pair
        return (a['person'],a['id'],p['side'])
    for a,p in sorted(actions,key=order):
        area = p['area']
        cx,cy,rx,ry,c,s,_ = area
        ex,ey = np.hypot(c*rx,s*ry),np.hypot(s*rx,c*ry)
        l,t = max(0,int((cx-ex)*sx)),max(0,int((cy-ey)*sy))
        r,b = min(w,int((cx+ex)*sx)+2),min(h,int((cy+ey)*sy)+2)
        if l>=r or t>=b:continue
        m = array(p['mask']) if p.get('mask') else None
        q = np.array(p['params'],'float32')*a['gain']
        ref = a['pitch']*440*min(sx,sy)
        # Bound temporary float buffers on large originals. The halo includes
        # both filter supports. Read immutable source, write each core once.
        op=p['op']
        halo=34 if op=='surface' else 0
        if op in ('smooth','texture','spot','crease','shine','volume','balance','shadow','definition'):
            halo=int(np.ceil(4*min(32.,max(.55,ref*.010))))+2
            if op in ('balance','shine','volume','shadow','definition'):
                halo+=int(np.ceil(4*min(32.,max(.55,ref*(.106 if op=='shine' else .054)))))+2
        for top in range(t,b,block):
            bottom=min(top+block,b)
            y0,y1=max(t,top-halo),min(b,bottom+halo)
            y=np.arange(y0,y1,dtype='float32')[:,None]/sy
            for left in range(l,r,block):
                right=min(left+block,r)
                x0,x1=max(l,left-halo),min(r,right+halo)
                x=np.arange(x0,x1,dtype='float32')[None,:]/sx
                _,_,alpha=weights(area,x,y)
                if m is not None:
                    mx,my=np.broadcast_arrays(x*m.shape[1]/meta['w'],y*m.shape[0]/meta['h'])
                    alpha*=cv.remap(m,mx,my,cv.INTER_LINEAR).astype('float32')/255.
                if not alpha.any():continue
                delta=_effect(source[y0:y1,x0:x1],op,q,ref,alpha,p.get('colour'))
                out[top:bottom,left:right]+=delta[top-y0:bottom-y0,left-x0:right-x0]
    return out
