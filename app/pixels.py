"""16-bit tile render, editable paths, constrained layers and checkpointed protection."""
import hashlib
import json
import threading
from pathlib import Path
from .native import native
from .masks import alpha
from . import warp,compute,custom,repair,icc
from .media import (np,cv,EXPORT,array,proxy,uuid,size_fit,display_source,display_region,blob)
def linear_key(doc):
    s=doc['state']
    if (s.get('rt') or {}).get('wide'):return s['rt']['wide']
    if s.get('inputICC'):return s['inputICC'].get('wide')
    if s['master']==doc['meta']['master']:return doc['meta'].get('info',{}).get('wide')
    return None

big_lock=threading.RLock()
def resized(key,w,h):
    a=array(key)
    if a.ndim==3 and a.shape[2]==1:a=a[:,:,0]
    if a.shape[:2]==(h,w):return a
    return cv.resize(a,(w,h),interpolation=cv.INTER_AREA if a.shape[1]>w else cv.INTER_LINEAR)
def blend(dst,src,m,opacity=1,mode='normal'):
    solid=src.shape==(1,1,3)
    if (dst.ndim!=3 or dst.shape[2]!=3 or (not solid and src.shape!=dst.shape) or
            m.shape!=dst.shape[:2] or m.dtype!=np.uint16 or
            dst.dtype!=src.dtype or src.dtype not in (np.uint16,np.float32) or
            not dst.flags.c_contiguous or not dst.flags.writeable):
        raise ValueError('图层或 Alpha 与画布不匹配')
    src=np.ascontiguousarray(src);m=np.ascontiguousarray(m)
    if solid:fn=native.fill16 if dst.dtype==np.uint16 else native.fillFloat
    else:fn=native.blend16 if dst.dtype==np.uint16 else native.blendFloat
    fn(dst.ctypes.data,src.ctypes.data,m.ctypes.data,m.size,opacity,['normal','screen','multiply'].index(mode))
def execute_custom(img,op,document=None):
    return custom.pool.render(img,op,document)
def _float_algorithm(s):
    return (s.get('custom') or {}).get('colorSpace')=='linear-rec2020'


def compatibility_steps(doc):
    """List the points that require display RGB16. Used for export and diagnostics."""
    s=doc['state']
    steps=[]
    if s['custom'] and not _float_algorithm(s):steps.append('custom')
    if s.get('look') and s['look']['strength']:steps.append('lut')
    if steps:
        if any(x['enabled'] and x['opacity'] for x in s['layers']):steps.append('layers')
        if s['protection']:steps.append('protection')
    return steps


def has_composite(s):
    return bool(s['protection']) or any(x['enabled'] and x['opacity'] for x in s['layers'])


def layer_stack(s, d, img, w, h, rect, convert=None, *, resident=None):
    """Yield RGB planes in the composite's space, keeping masks untransformed.

    Healing samples the lower stack in document coordinates.
    """
    bounds=rect or (0,0,w,h)
    x,y,tw,th=bounds
    def texture(layer):
        if layer['rgb']:
            over=resized(layer['rgb'],w,h)[y:y+th,x:x+tw]
            if over.shape!=img.shape or over.dtype!=np.uint16:
                raise ValueError('图层格式不正确')
            return over
        # A colour fill only needs three samples, even on a 42 MP canvas.
        return np.array([int(layer['color'][i:i+2],16)*257 for i in (1,3,5)],np.uint16).reshape(1,1,3)
    for layer in s['layers']:
        if not layer['enabled'] or layer['opacity']==0:continue
        if layer.get('heal'):
            repair.apply(img,layer,d,w,h,bounds,blend)
            continue
        if resident:
            # Only whole, interactive sRGB frames without sample-dependent
            # healing use this path. Reordering or opacity needs no re-upload.
            digest=hashlib.sha256(json.dumps(layer['mask'],sort_keys=True).encode()).digest()
            a=resident(('layer-mask',d['w'],d['h'],w,h,digest),lambda:alpha(layer['mask'],d,w,h))
            if a is None:continue
            key=('layer-rgb',w,h,layer['rgb'] or layer['color'])
            over=resident(key,lambda:texture(layer))
        else:
            a=alpha(layer['mask'],d,w,h,rect)
            if a is None:continue
            over=texture(layer)
            if convert:over=convert(over)
        mode=['normal','screen','multiply'].index(layer['mode'])
        yield over,a,layer['opacity'],mode


def composite(img, layers):
    for over,a,opacity,mode in layers:
        blend(img,over,a,opacity,['normal','screen','multiply'][mode])
    return img


def _ptr(a):
    return a.ctypes.data if a is not None and a.size else None


def _local(key,src,bounds,ev,sat,packed,base,moving,gate,field,extent,mask,*,interactive=False):
    x,y,tw,th=bounds
    if mask is not None and (mask.shape!=(th,tw) or mask.dtype!=np.uint16 or not mask.flags.c_contiguous):
        raise ValueError('局部合成的蒙版与画布不匹配')
    if src.dtype!=np.float32 or src.ndim!=3 or src.shape[-1]!=3 or not src.flags.c_contiguous:
        raise ValueError('局部合成需要连续的 RGB Float32 底图')
    h,w=src.shape[:2]
    out=np.empty((th,tw,3),np.float32)
    gain=2.**ev-1.
    if not ((w*h>=100000 or interactive or compute.mode()=='gpu') and
            compute.try_render(key,src,bounds,gain,sat*.01,packed,base,moving,gate,field,extent,mask,out)):
        native.renderLocal(_ptr(src),w,h,x,y,tw,th,gain,sat*.01,_ptr(packed),base,moving,len(packed),
                           _ptr(gate),_ptr(field),*extent,_ptr(mask),_ptr(out))
    return out


def render(doc,edge=1600,rect=None,source='current',*,linear=False):
    if rect and doc['state'].get('custom'):
        with big_lock:return _render(doc,edge,rect,source,linear)
    return _render(doc,edge,rect,source,linear)


def _render(doc,edge,rect,source,linear):
    s,d=doc['state'],doc['meta']
    floating=_float_algorithm(s)
    if linear and (source!='current' or compatibility_steps(doc)):
        raise ValueError('此流程需要 sRGB 16 位合成')
    if linear and has_composite(s):
        # Use the same float composite as a 32-bit TIFF. The destination
        # renderer strips the stack before rendering its underlying image.
        from .color import output
        return output(doc,edge,'linear-rec2020',depth=32,rect=rect)
    if source=='warp_diff':
        baseline={**doc,'state':{**s,'warp':None}}
        delta=cv.absdiff(render(doc,edge,rect),render(baseline,edge,rect))
        return cv.convertScaleAbs(delta,alpha=6/257.).astype('uint16')*257
    if rect:edge=0
    if source=='mask':
        w,h=size_fit(d['w'],d['h'],edge) if edge else (d['w'],d['h'])
        m=alpha(s['mask'],d,w,h,rect)
        if m is not None:return m
        return np.zeros((rect[3],rect[2]) if rect else (h,w),'uint16')
    draft=doc.get('_draft') if source not in ('original','base') else None
    wide=linear_key(doc) if draft is None and source not in ('original','base') else None
    key=d['master'] if source=='original' else s['master']
    # Float operations can go straight to the linear master. Do not build an
    # unused full-resolution display view before a crop, proof or export.
    src=draft
    derived=display_source(key) if rect else None
    if src is None and not wide and not derived:src=proxy(key,edge)
    if src is None:
        w,h=size_fit(d['w'],d['h'],edge) if edge else (d['w'],d['h'])
    else:h,w=src.shape[:2]
    crop=window=None
    healing=any(l.get('heal') and l['enabled'] and l['opacity'] for l in s['layers'])
    if rect:
        x,y,tw,th=rect
        if min(x,y)<0 or min(tw,th)<1 or x+tw>w or y+th>h:raise ValueError('裁片超出原尺寸画布')
        if source not in ('original','base'):
            if healing:rect=repair.expand(rect,s['layers'],d)
            if (x,y,tw,th)!=rect:
                u,v=x-rect[0],y-rect[1]
                crop=np.s_[v:v+th,u:u+tw]
                x,y,tw,th=rect
            if s['custom']:
                # An arbitrary operation may need global context. Once it
                # finishes, only process the ROI and required healing donors.
                window=(x,y,tw,th)
                rect=None
                x,y,tw,th=0,0,w,h
    else:x,y,tw,th=0,0,w,h
    roi=np.s_[y:y+th,x:x+tw]
    native_effect=doc.get('nativePreview') or 'nativePreview' in (s.get('custom') or {})
    def base_pixels():
        if src is not None:return src[roi]
        if derived and doc.get('_viewport') and native_effect:
            return array(key)[roi]
        if derived:return icc.convert(array(derived)[roi],'linear-rec2020','srgb')
        if interactive and s['custom'] and display_source(key):
            return proxy(key,edge,draft=True)[roi]
        return proxy(key,edge)[roi]
    interactive=bool(doc.get('_interactive') and source in ('current','overlay') and not rect and not linear and 0<edge<=1280)
    if source in ('original','base'):return np.ascontiguousarray(base_pixels())
    usemask=source=='overlay' or s['tone']['localEV'] or s['tone']['localSat']
    post_mask=bool(window and s['custom'].get('toneStage')=='after')
    m=alpha(s['mask'],d,w,h,window if post_mask else rect) if usemask else None
    bounds=(x,y,tw,th)
    packed,base,moving,gate,field=warp.compile_motion(s,d,w,h,bounds)
    if field is not None:
        fx,fy,field=field
        extent=(fx,fy,field.shape[1],field.shape[0])
    else:extent=(0,0,0,0)
    ev,sat=(s['tone'][k] if m is not None else 0 for k in ('localEV','localSat'))
    after=bool(s['custom'] and s['custom'].get('toneStage')=='after' and (ev or sat))
    painted=any(a.get('paints') for a in s.get('axes',()))
    motion=bool(moving or field is not None or painted)
    def working(a):
        result=compute.try_preview(a) if interactive else None
        return result if result is not None else icc.convert(a,'srgb','linear-rec2020',np.float32)
    def display(a):
        result=compute.try_preview(a) if interactive else None
        return result if result is not None else icc.convert(a,'linear-rec2020','srgb')
    # A normal, unedited sRGB frame is the cached ICC conversion of RT's result.
    # Floating algorithms, masked work and wide exports consume the linear master.
    work=linear or floating or motion or (not after and (ev or sat))
    look=s.get('look')
    early=bool(look and look['strength'] and not look.get('afterCustom') and s['custom'] and not floating)
    # Only a plain immutable input can use the viewport cache. Changes to
    # geometry, upstream masks, LUTs, and RT drafts must run their usual path.
    inspect=bool(window and doc.get('_viewport') and draft is None and not early
                 and not motion and (after or not (ev or sat))
                 and (not work or floating and wide)
                 and blob(wide if floating else derived or key).is_file())
    if inspect:
        img=None
    elif work:
        rgb=proxy(wide,edge,memory=bool(s.get('rt'))) if wide else None
        if rgb is not None and (rgb.shape!=(h,w,3) or rgb.dtype!=np.float32):
            raise ValueError('显影底图尺寸或精度错误')
        if motion or ((ev or sat) and not after):
            if rgb is None:rgb=working(src if src is not None else proxy(key,edge))
            resident=wide or (key if draft is None else None)
            if painted:
                from .portrait_fx import paint
                rgb=paint(rgb,s['axes'],w,h,d)
                resident=None
            img=_local(resident,rgb,bounds,ev,sat,packed,base,moving,
                       gate,field,extent,None if after or post_mask else m,interactive=interactive)
        elif rgb is not None:
            # The algorithm worker already copies into its private mapping.
            img=rgb[roi] if floating else rgb[roi].copy()
        else:img=working(src[roi])
    else:
        img=base_pixels().copy()
    def apply_lut():
        lut=array(look['asset'])
        if lut.ndim!=4 or lut.shape!=(lut.shape[0],)*3+(3,) or lut.dtype!=np.float32 or not lut.flags.c_contiguous or not 2<=lut.shape[0]<=65:
            raise ValueError('无效 LUT 格式')
        native.cube16(_ptr(img),tw*th,_ptr(lut),len(lut),look['strength'])
    if s['custom']:
        if not inspect and not floating and img.dtype==np.float32:img=display(img)
        if early:apply_lut()
        cached=None
        if inspect:
            ix,iy,iw,ih=window
            region=np.s_[iy:iy+ih,ix:ix+iw]
            def read_region(bounds):
                if floating:return array(wide)[bounds]
                return display_region(key,bounds)
            img=custom.pool.render((lambda: array(wide)) if floating else base_pixels,
                                   s['custom'],d['id'],inspection=(wide if floating else key,region),
                                   tile_source=(w,h,read_region),interactive=bool(native_effect))
        elif native_effect and (interactive or doc.get('_display')) and 0<edge<=3200:
            img=custom.pool.render(img,s['custom'],d['id'],native=True,
                                   interactive=interactive and not doc.get('_refining'))
        elif interactive and not motion and not early and draft is None and (not floating or wide) and s['custom'].get('toneStage')=='after':
            op=s['custom']
            cache_key=(d['id'],wide if floating else key,w,h,op['hash'],tuple(sorted(op['params'].items())))
            img=custom.pool.render(img,op,d['id'],preview_key=cache_key,interactive=not doc.get('_refining'))
            if floating:cached=cache_key
        elif interactive:
            img=custom.pool.render(img,s['custom'],d['id'],interactive=not doc.get('_refining'))
        else:
            img=execute_custom(img,s['custom'],d['id'])
        if window:
            x,y,tw,th=rect=window
            roi=np.s_[y:y+th,x:x+tw]
            if not inspect:img=img[roi].copy()
            if m is not None and not post_mask:m=m[roi].copy()
        if after:
            if not floating:img=working(img)
            preview=compute.try_preview(img,(m,ev,sat),cached) if interactive else None
            if preview is not None:img=preview
            else:img=_local(None,img,(0,0,tw,th),ev,sat,np.empty(0,np.float32),0,0,None,None,(0,0,0,0),m)
    if linear:return img[crop].copy() if crop is not None else img
    if img.dtype==np.float32:
        img=display(img)
        if not motion and not s['custom'] and m is not None:
            cv.copyTo(base_pixels(),(m==0).astype('uint8'),img)
    if not early and look and look['strength']:apply_lut()
    def stack(resident=None):
        return layer_stack(s,d,img,w,h,rect,resident=resident)
    if interactive and not healing and s['layers']:
        result=compute.try_preview(img,layers=stack)
        if result is not None:img=result
        else:composite(img,stack())
    else:composite(img,stack())
    if s['protection']:
        lock=s['protection']
        preserved=resized(lock['rgb'],w,h)[roi]
        locked=resized(lock['mask'],w,h)[roi]
        cv.copyTo(preserved,(locked>0).astype('uint8'),img)
    if source=='overlay' and m is not None:
        blend(img,np.array([[[59750,12079,21845]]],np.uint16),m,.52)
    if source=='diff':img=cv.convertScaleAbs(cv.absdiff(img,base_pixels()),alpha=4/257.).astype('uint16')*257
    return img[crop].copy() if crop is not None else img
def export(doc,fmt,options=None):
    if fmt=='pp3':
        if options:raise ValueError('PP3 不接受图像输出参数')
        from .rawtherapee import export as save_profile
        return save_profile(doc)
    from .exporting import save_image
    return save_image(doc,fmt,options)
