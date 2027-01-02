"""Document-space masks. Cache only immutable tile interiors, never caller buffers."""
from collections import OrderedDict
from functools import lru_cache
import hashlib,math,re,threading
import aggdraw
from PIL import Image
from .media import np,cv,array
from .native import native
from . import compute

TILE=1024
LIMIT=96*1024**2
_tiles=OrderedDict()
_lock=threading.Lock()
_bytes=0
_stats=dict(hits=0,misses=0,cppTiles=0,gpuTiles=0)

def status():
    with _lock:return dict(_stats,tiles=len(_tiles),cachedMiB=round(_bytes/1024**2,2))

def _cached(key):
    with _lock:
        a=_tiles.get(key)
        if a is not None:
            _tiles.move_to_end(key)
            _stats['hits']+=1
        else:_stats['misses']+=1
        return a

def _remember(key,tile,gpu):
    global _bytes
    tile.flags.writeable=False
    with _lock:
        _stats['gpuTiles' if gpu else 'cppTiles']+=1
        if key in _tiles:return
        while _tiles and (_bytes+tile.nbytes>LIMIT or len(_tiles)>=1024):
            _bytes-=_tiles.popitem(last=False)[1].nbytes
        _tiles[key]=tile
        _bytes+=tile.nbytes

@lru_cache(maxsize=24)
def _commands(path):
    parts=re.findall(r'[MLCZ]|[-+]?(?:\d*\.?\d+)(?:[eE][-+]?\d+)?|[^\s,]',path)
    if not parts or parts[0]!='M' or parts[-1]!='Z':raise ValueError('请提供闭合的绝对 SVG 路径 M L C Z')
    commands=[]
    ix=0
    while ix<len(parts):
        kind=parts[ix];ix+=1
        n={'M':2,'L':2,'C':6,'Z':0}.get(kind)
        if n is None or ix+n>len(parts):raise ValueError('暂只支持绝对命令 M L C Z')
        vals=tuple(map(float,parts[ix:ix+n]))
        if not all(abs(v)<=1e6 for v in vals):raise ValueError('SVG 坐标过大')
        commands.append((kind,vals))
        ix+=n
    coords=np.array([v for _,args in commands for v in args]).reshape(-1,2)
    return commands,coords.min(axis=0),coords.max(axis=0)

def validate_path(path):
    _commands(path)

def vector(path,sx,sy,x=0,y=0):
    shape=aggdraw.Path()
    for kind,args in _commands(path)[0]:
        if kind=='Z':shape.close();continue
        vals=[v*sy-y if i%2 else v*sx-x for i,v in enumerate(args)]
        {'M':shape.moveto,'L':shape.lineto,'C':shape.curveto}[kind](*vals)
    return shape

@lru_cache(maxsize=256)
def _opacity(value):
    return cv.convertScaleAbs(np.arange(256,dtype=np.uint8),alpha=value)

def _stroke(stroke,sx,sy):
    kind=stroke['kind']
    if kind=='path':
        data=stroke['path']
        _,lo,hi=_commands(data)
        lo=lo*[sx,sy];hi=hi*[sx,sy]
        digest=hashlib.sha256(data.encode()).digest()
    else:
        data=np.rint(np.asarray(stroke['points'])*[sx,sy]).astype('int32')
        lo=data.min(axis=0);hi=data.max(axis=0)
        digest=hashlib.sha256(data).digest()
    r=max(1,round(stroke['radius']*sx)) if kind=='brush' else 0
    bounds=(math.floor(lo[0])-r-4,math.floor(lo[1])-r-4,
            math.ceil(hi[0])+r+5,math.ceil(hi[1])+r+5)
    return bounds,(kind,r,stroke['mode'],stroke['opacity'],digest),data

def _raster(stroke,w,h,sx,sy):
    # Clipping a long AA segment at a tile edge changes its slope in OpenCV.
    # Rasterize its own bounds once, then crop the coverage, not the geometry.
    (l,t,right,bottom),(kind,r,_,_,_),data=stroke
    left,top=max(l,0),max(t,0)
    width,height=min(right,w)-left,min(bottom,h)-top
    if kind=='path':
        img=Image.new('L',(width,height))
        pen=aggdraw.Draw(img)
        pen.path(vector(data,sx,sy,left,top),aggdraw.Brush('white'))
        pen.flush()
        ink=np.asarray(img)
    else:
        ink=np.zeros((height,width),'uint8')
        pts=data-np.array([left,top],dtype='int32')
        if kind=='polygon':cv.fillPoly(ink,[pts],255,lineType=cv.LINE_AA)
        else:
            cv.polylines(ink,[pts],False,255,r*2,lineType=cv.LINE_AA)
            for pt in (pts[0],pts[-1]):cv.circle(ink,tuple(pt),r,255,-1,lineType=cv.LINE_AA)
    return left,top,ink

def _stamp(out,stroke,x,y,raster):
    _,_,mode,opacity,_=stroke[1]
    l,t,ink=raster
    h,w=out.shape
    left,top=max(l,x),max(t,y)
    width=min(l+ink.shape[1],x+w)-left
    height=min(t+ink.shape[0],y+h)-top
    strength=_opacity(opacity)
    native.mask_stamp16(out[top-y:,left-x:].ctypes.data,w,ink[top-t:,left-l:].ctypes.data,
                        ink.shape[1],width,height,strength.ctypes.data,mode=='subtract')

def _source(asset,w,h):
    src=array(asset)
    if src.ndim==3 and src.shape[2]==1:src=src[:,:,0]
    if src.ndim!=2 or src.dtype!=np.uint16 or min(src.shape)<1:raise ValueError('蒙版格式不正确')
    if src.shape[1]>w:src=cv.resize(src,(w,h),interpolation=cv.INTER_AREA)
    return np.ascontiguousarray(src)

def _finish(a,r,invert):
    if r:
        out=compute.try_feather(a,r,invert)
        if out is not None:return out,True
    if invert:native.mask_invert16(a.ctypes.data,a.size)
    if not r:return a,False
    out=np.empty_like(a)
    native.mask_feather16(a.ctypes.data,out.ctypes.data,a.shape[1],a.shape[0],r)
    return out,False

def _initial(src,w,h,x,y,tw,th):
    if src is None:return np.zeros((th,tw),'uint16')
    if src.shape==(h,w):return src[y:y+th,x:x+tw].copy()
    a=np.empty((th,tw),'uint16')
    native.mask_sample16(src.ctypes.data,src.shape[1],src.shape[0],w,h,x,y,tw,th,a.ctypes.data)
    return a

def _overlap(a,b):
    return a[0]<b[2] and a[1]<b[3] and a[2]>b[0] and a[3]>b[1]

def alpha(m,d,w,h,rect=None):
    x,y,tw,th=rect or (0,0,w,h)
    if min(x,y)<0 or min(tw,th)<1 or x+tw>w or y+th>h:raise ValueError('蒙版区域超出画布')
    if not m['asset'] and not m['strokes'] and not m['invert']:return None
    sx,sy=w/d['w'],h/d['h']
    radius=round(m['feather']*sx)
    if not 0<=radius<=200:raise ValueError('羽化半径超出范围')
    halo=3*radius
    inverse=m['invert']
    strokes=[_stroke(s,sx,sy) for s in m['strokes'] if s['opacity']]
    src=None
    # Native-size crops can copy directly. A preview must reuse the existing
    # tile cache instead of downsampling the entire mask on every RT frame.
    if not strokes and m['asset'] and not radius and (w,h)==(d['w'],d['h']):
        src=_source(m['asset'],w,h)
        if src.shape==(h,w):
            return _finish(src[y:y+th,x:x+tw].copy(),0,inverse)[0]
    rasters=OrderedDict()
    ink_bytes=0
    base=(m['asset'],w,h,sx,sy,radius,inverse)
    result=np.empty((th,tw),'uint16')
    pending=[]
    # Tile coordinates never depend on the requested crop or on edit history.
    for top in range(y//TILE*TILE,y+th,TILE):
        for left in range(x//TILE*TILE,x+tw,TILE):
            right,bottom=min(w,left+TILE),min(h,top+TILE)
            padded=(max(0,left-halo),max(0,top-halo),min(w,right+halo),min(h,bottom+halo))
            relevant=[s for s in strokes if _overlap(s[0],padded)]
            u,v,i,j=max(left,x),max(top,y),min(right,x+tw),min(bottom,y+th)
            dest=result[v-y:j-y,u-x:i-x]
            if not relevant and not m['asset']:
                dest.fill(65535 if inverse else 0)
                continue
            # Include order and ink/opacity but ignore labels, revision numbers
            # and distant strokes. A changed stroke invalidates its old area too.
            key=base,left,top,tuple(s[1] for s in relevant)
            tile=_cached(key)
            crop=np.s_[v-top:j-top,u-left:i-left]
            if tile is None:
                interior=np.s_[top-padded[1]:bottom-padded[1],left-padded[0]:right-padded[0]]
                pending.append((key,dest,crop,interior,padded,relevant))
            else:dest[:]=tile[crop]
    # Copy all hits before inserting misses. Otherwise a photo larger than
    # the LRU would evict its own next tile on every sequential render.
    for key,dest,crop,interior,(l,t,right,bottom),relevant in pending:
        if src is None and m['asset']:src=_source(m['asset'],w,h)
        a=_initial(src,w,h,l,t,right-l,bottom-t)
        for stroke in relevant:
            name=stroke[1]
            if name not in rasters:
                ink=_raster(stroke,w,h,sx,sy)
                while rasters and ink_bytes+ink[2].nbytes>32*1024**2:
                    ink_bytes-=rasters.popitem(last=False)[1][2].nbytes
                rasters[name]=ink
                ink_bytes+=ink[2].nbytes
            rasters.move_to_end(name)
            _stamp(a,stroke,l,t,rasters[name])
        a,gpu=_finish(a,radius,inverse)
        tile=a[interior].copy() if halo else a
        _remember(key,tile,gpu)
        dest[:]=tile[crop]
    return result
