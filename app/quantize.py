"""Consistent 16-to-8 conversion across raster, layer planes and proof overlays."""
from functools import lru_cache

import numpy as np


def mode(doc, dither=False):
    if dither:
        return 'dither'
    return 'round'


@lru_cache(maxsize=1)
def _thresholds():
    # A seamless, deterministic high-pass pattern. Balance all 257 phases
    # exactly. Use the same threshold per channel to keep grays neutral.
    n=257
    noise=np.random.default_rng(2020).standard_normal((n,n))
    high=noise-.25*sum(np.roll(noise,step,axis) for step in (-1,1) for axis in (0,1))
    order=np.argsort(high,axis=None)
    ranks=np.empty(n*n,np.uint32)
    ranks[order]=np.arange(n*n,dtype=np.uint32)//n
    ranks.flags.writeable=False
    return ranks.reshape(n,n)


def reduce8(source, method, x=0, y=0):
    """Apply only to device color or data planes. x,y index the full output."""
    if source.dtype!=np.uint16 or source.ndim not in (2,3):
        raise ValueError('8 位量化需要 16 位输入')
    if method=='legacy':
        return (source>>8).astype(np.uint8)
    if method not in ('round','dither'):
        raise ValueError('未知的量化方式')
    h,w=source.shape[:2]
    dst=np.empty(source.shape,np.uint8)
    if method=='dither':
        offsets=_thresholds()
        columns=(x+np.arange(w))%len(offsets)
    for j in range(0,h,128):
        stripe=source[j:j+128].astype(np.uint32)
        if method=='dither':
            rows=(y+j+np.arange(len(stripe)))%len(offsets)
            noise=offsets[rows[:,None],columns]
            stripe+=noise[:,:,None] if stripe.ndim==3 else noise
        else:
            stripe+=128
        stripe//=257
        dst[j:j+128]=stripe
    return dst
