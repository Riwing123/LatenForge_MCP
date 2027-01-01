"""16-bit tile render, editable paths, constrained layers and checkpointed protection."""
import threading
from pathlib import Path
from .native import native
from .masks import alpha
from . import warp,compute,custom,repair,icc
from .media import (np,cv,EXPORT,array,proxy,uuid,size_fit)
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


def layer_stack(s, d, img, w, h, rect, convert=None, *, opencl=False):
    """Yield RGB planes in the composite's space, keeping masks untransformed.

    Healing samples the lower stack in document coordinates.
    """
    bounds=rect or (0,0,w,h)
    x,y,tw,th=bounds
    for layer in s['layers']:
        if not layer['enabled'] or layer['opacity']==0:continue
        if layer.get('heal'):
            repair.apply(img,layer,d,w,h,bounds,blend)
            continue
        a=alpha(layer['mask'],d,w,h,rect)
        if a is None:continue
        if layer['rgb']:
            over=resized(layer['rgb'],w,h)[y:y+th,x:x+tw]
            if over.shape!=img.shape or over.dtype!=np.uint16:
                raise ValueError('图层格式不正确')
            if convert:over=convert(over)
        else:
            value=np.array([int(layer['color'][i:i+2],16)*257 for i in (1,3,5)],np.uint16).reshape(1,1,3)
            # A colour fill only needs three samples, even on a 42 MP canvas.
            over=convert(value) if convert else value
        mode=['normal','screen','multiply'].index(layer['mode'])
        yield over,a,layer['opacity'],mode


def composite(img, layers):
    for over,a,opacity,mode in layers:
        blend(img,over,a,opacity,['normal','screen','multiply'][mode])
    return img


def _ptr(a):
    return a.ctypes.data if a is not None and a.size else None


def _local(key,src,bounds,ev,sat,packed,base,moving,gate,field,extent,mask):
    x,y,tw,th=bounds
    if src.dtype!=np.float32 or src.ndim!=3 or src.shape[-1]!=3 or not src.flags.c_contiguous:
        raise ValueError('局部合成需要连续的 RGB Float32 底图')
    h,w=src.shape[:2]
    out=np.empty((th,tw,3),np.float32)
    gain=2.**ev-1.
    if not (key and (w*h>=100000 or compute.mode()=='gpu') and
            compute.try_render(key,src,bounds,gain,sat*.01,packed,base,moving,gate,field,extent,mask,out)):
        native.renderLocal(_ptr(src),w,h,x,y,tw,th,gain,sat*.01,_ptr(packed),base,moving,len(packed),
                           _ptr(gate),_ptr(field),*extent,_ptr(mask),_ptr(out))
    return out


def render(doc,edge=1600,rect=None,source='current',*,linear=False):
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
    src=draft if draft is not None else proxy(key,edge)
    h,w=src.shape[:2];sx=w/d['w'];sy=h/d['h']
    crop=None
    healing=any(l.get('heal') and l['enabled'] and l['opacity'] for l in s['layers'])
    if rect:
        x,y,tw,th=rect
        if min(x,y)<0 or min(tw,th)<1 or x+tw>w or y+th>h:raise ValueError('裁片超出原尺寸画布')
        if s['custom'] and source not in ('original','mask','base'):
            with big_lock:return render(doc,0,source=source,linear=linear)[y:y+th,x:x+tw].copy()
        if source not in ('original','base'):
            if healing:rect=repair.expand(rect,s['layers'],d)
            if (x,y,tw,th)!=rect:
                u,v=x-rect[0],y-rect[1]
                crop=np.s_[v:v+th,u:u+tw]
                x,y,tw,th=rect
    else:x,y,tw,th=0,0,w,h
    roi=np.s_[y:y+th,x:x+tw]
    if source in ('original','base'):return np.ascontiguousarray(src[roi])
    usemask=source=='overlay' or s['tone']['localEV'] or s['tone']['localSat']
    m=alpha(s['mask'],d,w,h,rect) if usemask else None
    bounds=(x,y,tw,th)
    packed,base,moving,gate,field=warp.compile_motion(s,d,w,h,bounds)
    if field is not None:
        fx,fy,field=field
        extent=(fx,fy,field.shape[1],field.shape[0])
    else:extent=(0,0,0,0)
    ev,sat=(s['tone'][k] if m is not None else 0 for k in ('localEV','localSat'))
    after=bool(s['custom'] and s['custom'].get('toneStage')=='after' and (ev or sat))
    motion=bool(moving or field is not None)
    # A normal, unedited sRGB frame is the cached ICC conversion of RT's result.
    # Floating algorithms, masked work and wide exports consume the linear master.
    work=linear or floating or motion or (not after and (ev or sat))
    if work:
        rgb=proxy(wide,edge) if wide else None
        if rgb is not None and (rgb.shape!=src.shape or rgb.dtype!=np.float32):
            raise ValueError('显影底图尺寸或精度错误')
        if motion or ((ev or sat) and not after):
            if rgb is None:rgb=icc.convert(src,'srgb','linear-rec2020',np.float32)
            img=_local(wide or (key if draft is None else None),rgb,bounds,ev,sat,packed,base,moving,
                       gate,field,extent,None if after else m)
        elif rgb is not None:img=rgb[roi].copy()
        else:img=icc.convert(src[roi],'srgb','linear-rec2020',np.float32)
    else:img=src[roi].copy()
    look=s.get('look')
    def apply_lut():
        lut=array(look['asset'])
        if lut.ndim!=4 or lut.shape!=(lut.shape[0],)*3+(3,) or lut.dtype!=np.float32 or not lut.flags.c_contiguous or not 2<=lut.shape[0]<=65:
            raise ValueError('无效 LUT 格式')
        native.cube16(_ptr(img),tw*th,_ptr(lut),len(lut),look['strength'])
    early=bool(look and look['strength'] and not look.get('afterCustom') and s['custom'] and not floating)
    if s['custom']:
        if not floating and img.dtype==np.float32:img=icc.convert(img,'linear-rec2020','srgb')
        if early:apply_lut()
        img=execute_custom(img,s['custom'],d['id'])
        if after:
            if not floating:img=icc.convert(img,'srgb','linear-rec2020',np.float32)
            img=_local(None,img,(0,0,tw,th),ev,sat,np.empty(0,np.float32),0,0,None,None,(0,0,0,0),m)
    if linear:return img[crop].copy() if crop is not None else img
    if img.dtype==np.float32:
        img=icc.convert(img,'linear-rec2020','srgb')
        if not motion and not s['custom'] and m is not None:
            cv.copyTo(src[roi],(m==0).astype('uint8'),img)
    if not early and look and look['strength']:apply_lut()
    composite(img,layer_stack(s,d,img,w,h,rect))
    if s['protection']:
        lock=s['protection']
        preserved=resized(lock['rgb'],w,h)[roi]
        locked=resized(lock['mask'],w,h)[roi]
        cv.copyTo(preserved,(locked>0).astype('uint8'),img)
    if source=='overlay' and m is not None:
        blend(img,np.array([[[59750,12079,21845]]],np.uint16),m,.52)
    if source=='diff':img=cv.convertScaleAbs(cv.absdiff(img,proxy(s['master'],edge)[roi]),alpha=4/257.).astype('uint16')*257
    return img[crop].copy() if crop is not None else img
def export(doc,fmt,options=None):
    if fmt=='pp3':
        if options:raise ValueError('PP3 不接受图像输出参数')
        from .rawtherapee import export as save_profile
        return save_profile(doc)
    from .exporting import save_image
    return save_image(doc,fmt,options)
