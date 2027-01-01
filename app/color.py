"""Colour-managed output, soft proofing and non-destructive diagnostics."""
from __future__ import annotations

from functools import lru_cache
import colorsys
import hashlib
from io import BytesIO

import numpy as np
from PIL import ImageCms

from . import diagnostics, icc, quantize
from .media import proxy, cv, size_fit
from .masks import alpha
from .native import native
from .pixels import compatibility_steps, composite, has_composite, layer_stack, render, resized, linear_key


def describe(doc):
    s, d = doc['state'], doc['meta']
    info = s.get('inputICC') or d.get('info', {})
    rt = s.get('rt') or {}
    return dict(working='linear-rec2020',engine='RawTherapee',profile=rt.get('profile'),
                scene=bool(rt.get('wide')),hasScene=bool(rt.get('wide')),
                assigned=info.get('space'),input=info.get('inputProfile') or ('RAW' if d.get('raw') else 'sRGB'),
                inputModel='RAW' if d.get('raw') else info.get('inputModel'),
                tagged=info.get('tagged',info.get('icc')), bits=info.get('bits'),
                wide=bool(linear_key(doc)), compatibility=compatibility_steps(doc),
                managedLayers=has_composite(s) and not compatibility_steps(doc),
                algorithm=(s.get('custom') or {}).get('colorSpace','srgb') if s.get('custom') else None)


@lru_cache(maxsize=12)
def _matrix(data):
    if icc.model(data)!='RGB':
        return None
    p = ImageCms.ImageCmsProfile(BytesIO(data)).profile
    if not p.is_matrix_shaper:
        return None
    return np.asarray([p.red_colorant[0],p.green_colorant[0],p.blue_colorant[0]],np.float64).T


@lru_cache(maxsize=12)
def matrices(profile):
    dest = _matrix(profile)
    if dest is None or abs(np.linalg.det(dest)) < 1.e-7:
        return None
    m = np.linalg.solve(dest, _matrix(icc.builtin('linear-rec2020')))
    return np.ascontiguousarray(m,np.float32),np.ascontiguousarray(np.linalg.inv(m),np.float32)


def from_display(image, space, intent='relative', bpc=True):
    if space == 'srgb':
        return image
    return icc.convert(image,icc.SRGB,space,intent=intent,bpc=bpc)


def _linear_asset(doc,edge):
    key = (doc['state'].get('rt') or {}).get('wide')
    if not key:raise ValueError('缺少 RT 浮点底图')
    return proxy(key,edge)


def protected_output(doc,edge,space,intent,bpc,depth,rect=None):
    """Restore a previous native revision in the *same* destination profile."""
    from .state import get
    s,meta=doc['state'],doc['meta']
    lock=s['protection']
    head=lock.get('colorHead')
    if head and not compatibility_steps(doc) and not (space=='srgb' and intent=='perceptual'):
        frozen=get(meta['id'],head)
        if frozen['state']['protection'] or frozen['state']['custom']:
            raise ValueError('保护区引用的原始版本无效')
        return output(frozen,edge,space,intent,bpc,depth,rect=rect)
    w,h=size_fit(meta['w'],meta['h'],edge) if edge and not rect else (meta['w'],meta['h'])
    x,y,tw,th=rect or (0,0,w,h)
    src=resized(lock['rgb'],w,h)[y:y+th,x:x+tw]
    return icc.convert(src,'srgb',space,np.float32 if depth==32 else np.uint16,intent,bpc)


def _stack(doc,edge,space,intent,bpc,depth,rect):
    """Compose in the output RGB profile, like the matching PSD layer planes.

    Never round-trip a wide background through sRGB to draw a local edit.
    Print conversion follows the float stack, not a blend of ink percentages.
    """
    from . import repair
    s,meta=doc['state'],doc['meta']
    if icc.model(space)=='CMYK':
        rgb=_stack(doc,edge,'linear-rec2020',intent,bpc,32,rect)
        return icc.convert(rgb,'linear-rec2020',space,np.uint16,intent,bpc)
    w,h=meta['w'],meta['h']
    crop=None
    if rect:
        edge=0
        x,y,tw,th=rect
        if min(x,y)<0 or min(tw,th)<1 or x+tw>w or y+th>h:
            raise ValueError('裁片超出原尺寸画布')
        rect=repair.expand(rect,s['layers'],meta)
        if (x,y,tw,th)!=rect:
            u,v=x-rect[0],y-rect[1]
            crop=np.s_[v:v+th,u:u+tw]
    elif edge:
        w,h=size_fit(w,h,edge)
    base={**doc,'state':{**s,'layers':[],'protection':None}}
    img=output(base,edge,space,intent,bpc,depth,rect=rect)
    if not img.flags.writeable or not img.flags.c_contiguous:
        img=img.copy()
    def convert(over):
        return icc.convert(over,'srgb',space,img.dtype,intent,bpc)
    composite(img,layer_stack(s,meta,img,w,h,rect,convert))
    if s['protection']:
        x,y,tw,th=rect or (0,0,w,h)
        mask=resized(s['protection']['mask'],w,h)[y:y+th,x:x+tw]
        if mask.any():
            frozen=protected_output(doc,edge,space,intent,bpc,depth,rect)
            cv.copyTo(frozen,(mask>0).astype('uint8'),img)
    if img.dtype==np.float32 and not icc.finite(img):
        raise ValueError('图层合成得到无效的浮点颜色')
    return img[crop].copy() if crop is not None else img


def output(doc, edge, space='srgb', intent='perceptual', bpc=True, depth=16, scene=False, *, rect=None):
    """Render toward a destination before quantization, unless an RGB16 stage is required."""
    if scene:
        return _linear_asset(doc,edge)
    steps = compatibility_steps(doc)
    if space=='srgb' and (steps or intent=='perceptual'):
        return render(doc,edge,rect)
    if steps:
        display = render(doc,edge,rect)
        if depth==32:
            return icc.convert(display,'srgb',space,np.float32,intent,bpc)
        return from_display(display,space,intent,bpc)
    if has_composite(doc['state']):
        return _stack(doc,edge,space,intent,bpc,depth,rect)
    target = icc.profile(space)
    rgb = render(doc,edge,rect,linear=True)
    if depth==32:
        return rgb
    return icc.convert(rgb,'linear-rec2020',target,np.uint16,intent,bpc)


def proof(doc, edge, space, intent='perceptual', bpc=True, rect=None, *, canvas='srgb', paper=False):
    if paper and icc.model(space)!='CMYK':
        raise ValueError('纸白模拟需要 CMYK 印刷配置')
    target = output(doc,edge,space,intent,bpc,rect=rect)
    if space==canvas:
        return target
    # Use the print profile's media white and ink black on the return leg
    # only. The separation itself and the exported file never change.
    if paper:
        return icc.convert(target,space,canvas,np.uint16,'absolute',False)
    return icc.convert(target,space,canvas,np.uint16,'relative',bpc)


def canvas_view(doc,edge,source,canvas,rect=None):
    """Pass a tagged display space to the browser. No monitor transform here."""
    if source=='original':
        from .state import State
        base=State(master=doc['meta']['master'],rt=doc['meta'].get('rt')).model_dump()
        doc={**doc,'state':base}
    return output(doc,edge,canvas,rect=rect)


def _gamut_mask(rgb, profile, *, mark=True):
    mat = matrices(profile)
    if mat is not None:
        return diagnostics.gamut(rgb,mat[0],None,mark)
    # LUT-backed profiles may clip internally. For them report a round-trip
    # estimate instead of claiming that a physical device gamut was measured.
    mapped = icc.convert(rgb,'linear-rec2020',profile,np.uint16)
    back = icc.convert(mapped,profile,'linear-rec2020',np.float32)
    return diagnostics.gamut(rgb,None,back,mark)


def _linear_feedback(doc, edge, display, rect):
    if compatibility_steps(doc):
        return icc.convert(display,'srgb','linear-rec2020',np.float32)
    return render(doc,edge,rect,linear=True)


def _ends(rgb):
    r,g,b = rgb[:,:,0],rgb[:,:,1],rgb[:,:,2]
    return np.minimum(np.minimum(r,g),b),np.maximum(np.maximum(r,g),b)


def overlay(doc,edge,kind,space='srgb',rect=None,*,intent='perceptual',bpc=True,dither=False):
    """Only the preview is marked. A mask never enters the layer stack."""
    if kind=='gamut':
        a=render(doc,edge,rect)
        marked = _gamut_mask(_linear_feedback(doc,edge,a,rect),icc.profile(space))
        out=a.copy()
        out[marked]=(65535,9500,48500)
        return out
    if kind not in ('clipping','clipping8'):
        raise ValueError('未知校样方式')
    a=output(doc,edge,space,intent,bpc,rect=rect)
    out=a.copy() if space=='srgb' else icc.convert(a,space,'srgb',np.uint16,'relative',bpc)
    # CMYK endpoints have an entirely different meaning. The displayed proof
    # supplies the RGB clipping diagnostic, while the report retains ink histograms.
    lo,hi=_ends(out if a.shape[2]==4 else a)
    if kind=='clipping8':
        method=quantize.mode(doc,dither and a.shape[2]!=4)
        x,y=rect[:2] if rect else (0,0)
        lo=quantize.reduce8(lo,method,x,y).astype(np.uint16)*257
        hi=quantize.reduce8(hi,method,x,y).astype(np.uint16)*257
    out[lo==0]=(11000,36500,65535)
    out[hi==65535]=(65535,32000,0)
    out[hi==0]=(0,0,65535)
    out[lo==65535]=(65535,0,0)
    return out


def _neutral(doc):
    """Retain coordinates and input transforms without creative adjustments."""
    s=doc['state']
    m=doc['meta']
    return {**doc,'state':{**s,'master':m['master'],'rt':m.get('rt'),'tone':dict.fromkeys(s['tone'],0),
                           'look':None,'layers':[],'custom':None,'protection':None}}


def _sample_bounds(doc,x,y,radius):
    w,h=doc['meta']['w'],doc['meta']['h']
    if (type(x) is not int or type(y) is not int or type(radius) is not int or
            not 0<=x<w or not 0<=y<h or not 0<=radius<=10):
        raise ValueError('取样中心必须在画面内，半径为 0 至 10 像素')
    x0,y0=max(x-radius,0),max(y-radius,0)
    return (x0,y0,min(w,x+radius+1)-x0,min(h,y+radius+1)-y0)


def sample(doc,x,y,radius=2,space='srgb',intent='perceptual',bpc=True,paper=False):
    """A click, not a mouse-move stream. Sample native pixels without the overlay."""
    rect=_sample_bounds(doc,x,y,radius)
    if intent not in icc.INTENTS:
        raise ValueError('未知的转换意图')
    profile=icc.profile(space)
    model=icc.model(profile)
    if paper and model!='CMYK':
        raise ValueError('纸白模拟需要 CMYK 印刷配置')
    if compatibility_steps(doc):
        source=render(doc,0,rect)
        source_space='srgb'
        destination=from_display(source,space,intent,bpc)
    else:
        source=render(doc,0,rect,linear=True)
        source_space='linear-rec2020'
        destination=output(doc,0,space,intent,bpc,rect=rect)
    lab=icc.lab(destination,profile)
    loss=icc.delta_e(icc.lab(source,source_space),lab)
    display=icc.convert(destination,profile,'srgb',np.uint16,
                        'absolute' if paper else 'relative',False if paper else bpc)
    color=display.mean(axis=(0,1))
    means=destination.mean(axis=(0,1))
    return dict(head=doc.get('head'),x=x,y=y,rect=list(rect),pixels=rect[2]*rect[3],
                model=model,profile=icc.description(profile),space=space,
                rgb16=means.round().astype(int).tolist() if model=='RGB' else None,
                cmyk=(means*100/65535).round(2).tolist() if model=='CMYK' else None,
                lab=lab.mean(axis=(0,1)).round(3).tolist(),
                deltaE00=round(float(loss.mean()),4),
                swatch='#'+''.join(f'{v:02x}' for v in np.rint(color/257).astype(int)),
                balance=None)


def analyze(doc,space='srgb',full=False,intent='perceptual',bpc=True,dither=False):
    """Explicit, bounded analysis. Nothing runs on the panel generation path."""
    if intent not in icc.INTENTS:
        raise ValueError('未知的转换意图')
    target=icc.profile(space)
    edge=0 if full else 1200
    out=output(doc,edge,space,intent,bpc)
    h,w=out.shape[:2]
    # Use the same geometry and processing version as the edited frame so
    # clipping due to motion or a different import transform is not conflated.
    ref=output(_neutral(doc),edge,space,intent,bpc)
    printing=out.shape[2]==4
    method=quantize.mode(doc,dither and not printing)
    def display_block(block):
        return icc.convert(block,target,'srgb',np.uint16,'relative',bpc)
    counts,hist,ink_max=diagnostics.endpoints(out,ref,method,display_block if printing else None)
    del ref
    # Keep only the destination Lab samples before allocating the linear
    # frame. In the legacy sRGB case the output itself is the display input.
    grid=np.s_[::max(1,(h+63)//64),::max(1,(w+63)//64)]
    destination=icc.lab(out[grid],target)
    legacy=compatibility_steps(doc)
    display=out if legacy and space=='srgb' else None
    del out
    linear=None if legacy else render(doc,edge,linear=True)
    if legacy and display is None:
        display=render(doc,edge)
    # A matrix-profile count reads the linear frame once with no RGB copy.
    # LUT profiles and legacy conversions still need bounded ICC stripes.
    stripe=h if linear is not None and linear.flags.c_contiguous and matrices(target) is not None else 128
    counts['outOfGamut']=0
    for i in range(0,h,stripe):
        block=(linear[i:i+stripe] if linear is not None
               else icc.convert(display[i:i+stripe],'srgb','linear-rec2020',np.float32))
        counts['outOfGamut']+=_gamut_mask(block,target,mark=False)
    # Measure colour loss relative to the actual input to the output transform,
    # not scene radiance or an unprofiled monitor. No second full-resolution pass.
    source=(icc.lab(linear[grid],'linear-rec2020') if linear is not None
            else icc.lab(display[grid],'srgb'))
    delta=icc.delta_e(source,destination)
    p50,p95,maximum=np.percentile(delta,[50,95,100])
    change=dict(samples=delta.size,p50=round(float(p50),4),p95=round(float(p95),4),
                maximum=round(float(maximum),4))
    return dict(color=describe(doc),space=space,intent=intent,profile=icc.description(target),
                deltaE00=change,model=icc.model(target),quantization=method,
                inkMax=round(ink_max*100/65535,2) if printing else None,
                head=doc.get('head'),full=full,width=w,height=h,pixels=w*h,counts=counts,
                gamutMethod='matrix' if matrices(target) is not None else 'roundtrip',
                histogram=hist.tolist())
