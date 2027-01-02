"""Local source I/O, private working masters and a LibRaw inspection path."""
import os,json,hashlib,math,uuid,threading,io
from collections import OrderedDict
from pathlib import Path
import cv2 as cv
import numpy as np
import rawpy
from PIL import Image,ImageOps
import tifffile
from . import icc
ROOT=Path(__file__).resolve().parents[1]
PROJECT=Path(os.getenv("PHOTOCORE_PROJECT",ROOT/'data/Studio-RT.pcore')).resolve()
OBJECTS=PROJECT/'objects'
CACHE=PROJECT/'cache'
EXPORT=PROJECT/'exports'
if (PROJECT/'manifest.json').exists() and json.loads((PROJECT/'manifest.json').read_text(encoding='utf8')).get('version')!=3:
    raise ValueError('此工程属于旧版本，请使用新的 RT 工程目录')
for d in (OBJECTS,CACHE,EXPORT):d.mkdir(parents=True,exist_ok=True)
if not (PROJECT/'manifest.json').exists():
    (PROJECT/'manifest.json').write_text(json.dumps({'format':'PhotoCore','version':3,'source':'linked','space':'linear-rec2020','engine':'RawTherapee 5.13'}))
RAW={'.arw','.nef','.cr2','.dng','.rw2','.cr3','.orf','.raf','.srw','.nrw','.pef'}
TYPES=RAW|{'.jpg','.jpeg','.png','.tiff','.tif','.webp'}
SRGB=icc.SRGB
cv.setNumThreads(4)
io_lock=threading.RLock()
def filehash(p):
    with p.open('rb') as fp: return hashlib.file_digest(fp,'sha256').hexdigest()
def safe_id(x):
    if not isinstance(x,str) or len(x)!=64 or any(c not in '0123456789abcdef' for c in x): raise ValueError('无效素材 ID')
    return x
def blob(x):
    return OBJECTS/(safe_id(x)+'.npy')
def put(arr):
    arr=np.ascontiguousarray(arr)
    key=hashlib.sha256(str((arr.shape,arr.dtype.str)).encode())
    key.update(memoryview(arr).cast('B'));k=key.hexdigest()
    dst=blob(k)
    if not dst.exists():
        tmp=dst.with_name(uuid.uuid4().hex+'.npy')
        np.save(tmp,arr,allow_pickle=False)
        try: os.replace(tmp,dst)
        except PermissionError:
            if not dst.exists(): raise
            tmp.unlink(missing_ok=True)
    return k
# An RT display master is a deterministic view of a linear object. Legacy
# revisions and ordinary imported RGB files still have a physical RGB16 key.
DISPLAY='srgb16-'
_views=OrderedDict()
_views_lock=threading.RLock()
# A 42 MP RGB16 display master and its working proxies fit together. A
# larger camera file can still render without keeping its full display.
_view_limit=320*1024**2

def display_key(wide):
    return DISPLAY+safe_id(wide)

def display_source(key):
    return safe_id(key[len(DISPLAY):]) if isinstance(key,str) and key.startswith(DISPLAY) else None

def master_exists(key,wide):
    derived=display_source(key)
    if derived and derived!=wide:return False
    return blob(derived or key).is_file()

def analysis_id(key):
    return hashlib.sha256(key.encode()).hexdigest() if display_source(key) else safe_id(key)

def array(key):
    if display_source(key):return _view(key,0)
    return np.load(blob(key),mmap_mode='r',allow_pickle=False)
def size_fit(w,h,edge):
    factor=min(1,edge/max(w,h))
    return max(1,round(w*factor)),max(1,round(h*factor))
def _view(key,edge,*,draft=False):
    # Cache only derived arrays, never a file mapping. Limit usage by bytes
    # across all photos and resolutions, including the full-size display.
    derived=display_source(key)
    token=(key,edge,'draft') if draft else (key,edge)
    with _views_lock:
        if draft and (key,edge) in _views:
            token=(key,edge)
        if token in _views and blob(derived or key).is_file():
            _views.move_to_end(token)
            return _views[token]
        if derived:
            if draft:
                # The editor already holds this ICC-correct fit view. Keep
                # second-generation proxies out of proofs and exports.
                src=_view(key,1800)
            elif edge:
                src=_view(key,0)
            else:
                src=array(derived)
                if src.dtype!=np.float32 or src.ndim!=3 or src.shape[2]!=3:
                    raise ValueError('显影底图尺寸或精度错误')
                src=icc.convert(src,'linear-rec2020','srgb',np.uint16)
        else:
            src=array(key)
        if edge:
            h,w=src.shape[:2]
            if max(w,h)<=edge:return src
            # Preserve the established ICC-before-resize order for display.
            src=cv.resize(src,size_fit(w,h,edge),interpolation=cv.INTER_AREA)
        src.flags.writeable=False
        if src.nbytes<=_view_limit:
            while _views and sum(a.nbytes for a in _views.values())+src.nbytes>_view_limit:
                _views.popitem(last=False)
            _views[token]=src
        return src

def display_region(key,roi):
    """Read a developed RGB16 window without materializing an absent master."""
    derived=display_source(key)
    if not derived:return array(key)[roi]
    with _views_lock:
        cached=_views.get((key,0))
        if cached is not None and blob(derived).is_file():
            _views.move_to_end((key,0))
            return cached[roi]
    return icc.convert(array(derived)[roi],'linear-rec2020','srgb')

def proxy(key,edge=1600,*,memory=False,draft=False):
    if not edge:return array(key)
    if not isinstance(edge,(int,np.integer)) or edge<1:raise ValueError('无效的预览尺寸')
    if memory or display_source(key):return _view(key,edge,draft=draft and 0<edge<=1280)
    path=blob(key)
    p=CACHE/f'{key}.{int(edge)}.npy'
    # A proxy is keyed by the immutable master. Reopening both memory maps
    # on every slider tick adds a second file mapping and NPY header read.
    with io_lock:
        if p.is_file() and path.is_file():
            return np.load(p,mmap_mode='r',allow_pickle=False)
        src=array(key)
        h,w=src.shape[:2]
        if max(w,h)<=edge:return src
        out=cv.resize(src,size_fit(w,h,edge),interpolation=cv.INTER_AREA)
        tmp=p.with_suffix('.tmp.npy');np.save(tmp,out);os.replace(tmp,p)
        out.flags.writeable=False
        return out
def public_metadata(p):
    with Image.open(p) as im:
        e=im.getexif()
        try: sub=e.get_ifd(34665)
        except Exception: sub={}
        def read(idx):
            val=sub.get(idx,e.get(idx))
            if val is None:return None
            try:return round(float(val),6)
            except Exception:return str(val).strip()[:80]
        return {'camera':read(272),'iso':read(34855),'aperture':read(33437),'focal':read(37386),'shutter':read(33434),'icc':bool(im.info.get('icc_profile'))}
def _orient(a, code):
    if code == 1:
        return a
    transforms = {2:lambda x:x[:,::-1], 3:lambda x:x[::-1,::-1], 4:lambda x:x[::-1],
                  5:lambda x:x.swapaxes(0,1), 6:lambda x:np.rot90(x,-1),
                  7:lambda x:x.swapaxes(0,1)[::-1,::-1], 8:lambda x:np.rot90(x)}
    if code not in transforms:
        raise ValueError('无效的照片方向')
    return np.ascontiguousarray(transforms[code](a))


def _read_samples(p, allow_alpha, *, metadata=None):
    """Return native color samples, separate straight alpha and the source ICC."""
    ext = p.suffix.lower()
    limit = 130_000_000
    if ext in ('.tif', '.tiff'):
        with tifffile.TiffFile(p) as tf:
            page = tf.pages[0]
            if metadata is not None:
                metadata['inputModel'] = {0:'GRAY',1:'GRAY',2:'RGB',5:'CMYK'}.get(page.photometric,'OTHER')
            if page.imagewidth*page.imagelength > limit:
                raise ValueError('文件超过 1.3 亿像素')
            if page.photometric==5:
                tag=page.tags.get(34675)
                if (page.samplesperpixel!=4 or page.extrasamples or page.dtype not in (np.uint8,np.uint16)
                        or tag is None or tag.count>icc.MAX_ICC or icc.model(tag.value)!='CMYK'):
                    raise ValueError('CMYK TIFF 需要四通道 8/16 位和嵌入的印刷 ICC')
                a=page.asarray()
                if page.planarconfig==2:a=np.ascontiguousarray(a.transpose(1,2,0))
                if a.ndim!=3 or a.shape[2]!=4:raise ValueError('CMYK TIFF 数据无效')
                return _orient(a,int(page.tags[274].value) if 274 in page.tags else 1),None,tag.value
            if page.photometric in (0,1,2) and page.dtype in (np.uint8,np.uint16,np.float32):
                tag = page.tags.get(34675)
                orient = int(page.tags[274].value) if 274 in page.tags else 1
                if tag and tag.count > icc.MAX_ICC:
                    raise ValueError('ICC 配置文件超过 8 MiB')
                if page.samplesperpixel not in ((3,4) if page.photometric==2 else (1,)):
                    raise ValueError('不支持此 TIFF 通道数')
                try:
                    a = page.asarray()
                except (ValueError, NotImplementedError):
                    # Some lossless codecs are optional in tifffile. Do not let
                    # OpenCV rotate an oriented TIFF a second time.
                    if orient != 1 or page.samplesperpixel == 4:
                        raise ValueError('请使用无压缩或 ZIP 压缩的 TIFF') from None
                    a = cv.imdecode(np.fromfile(p,np.uint8),cv.IMREAD_UNCHANGED)
                    if a is None or a.dtype != page.dtype:
                        raise ValueError('TIFF 未保留输入精度')
                    if a.ndim == 3:
                        a = cv.cvtColor(a,cv.COLOR_BGR2RGB)
                else:
                    if page.planarconfig == 2 and a.ndim == 3:
                        a = np.ascontiguousarray(a.transpose(1,2,0))
                    if page.photometric == 0:
                        a = (1. if a.dtype==np.float32 else np.iinfo(a.dtype).max)-a
                a = _orient(a,orient)
                if a.ndim == 2:
                    if tag and icc.model(tag.value)=='GRAY':
                        return a[:,:,None],None,tag.value
                    a = cv.cvtColor(a,cv.COLOR_GRAY2RGB)
                if a.ndim != 3 or a.shape[2] not in (3,4):
                    raise ValueError('TIFF 未提供 RGB 数据')
                alpha = a[:,:,3] if a.shape[2]==4 else None
                if alpha is not None and page.extrasamples and page.extrasamples[0] == 1:
                    # Associated alpha must be unpremultiplied before the ICC transform.
                    scale = 1. if a.dtype==np.float32 else np.iinfo(a.dtype).max
                    rgb = a[:,:,:3].astype(np.float32)
                    np.divide(rgb*scale,alpha[:,:,None],out=rgb,where=alpha[:,:,None]>0)
                    a = rgb if a.dtype==np.float32 else np.rint(rgb.clip(0,scale)).astype(a.dtype)
                return a[:,:,:3],alpha,tag.value if tag else None
            if page.dtype.itemsize > 1:
                raise ValueError('高位深 TIFF 仅支持 RGB 或灰度')
    with Image.open(p) as im:
        if metadata is not None:
            metadata['inputModel'] = ('CMYK' if im.mode=='CMYK' else 'RGB'
                                      if im.mode in ('RGB','RGBA','P') else 'GRAY'
                                      if im.mode in ('1','L','LA','I','I;16','F') else 'OTHER')
        if im.width*im.height > limit:
            raise ValueError('文件超过 1.3 亿像素')
        data = im.info.get('icc_profile')
        if data is not None and len(data) > icc.MAX_ICC:
            raise ValueError('ICC 配置文件超过 8 MiB')
        if ext == '.png':
            raw = cv.imdecode(np.fromfile(p,np.uint8),cv.IMREAD_UNCHANGED)
            if raw is not None and raw.dtype==np.uint16:
                a = _orient(raw, im.getexif().get(274,1))
                if a.ndim==2:
                    if data and icc.model(data)=='GRAY':return a[:,:,None],None,data
                    return cv.cvtColor(a,cv.COLOR_GRAY2RGB),None,data
                if a.shape[2] in (3,4):
                    alpha=a[:,:,3] if a.shape[2]==4 else None
                    if data and icc.model(data)=='GRAY' and im.mode in ('L','LA','I;16'):
                        return a[:,:,:1],alpha,data
                    return cv.cvtColor(a,cv.COLOR_BGR2RGB),alpha,data
                raise ValueError('高位深 PNG 仅支持 RGB 或灰度')
        im = ImageOps.exif_transpose(im)
        if im.mode=='CMYK':
            if not data or icc.model(data)!='CMYK':
                raise ValueError('请先为 CMYK 原片嵌入匹配的印刷 ICC')
            return np.asarray(im),None,data
        if data and im.mode in ('L','LA') and icc.model(data)=='GRAY':
            alpha=np.asarray(im.getchannel('A')) if im.mode=='LA' else None
            return np.asarray(im.getchannel('L'))[:,:,None],alpha,data
        alpha = None
        if 'A' in im.getbands() or 'transparency' in im.info:
            im = im.convert('RGBA')
            alpha = np.asarray(im.getchannel('A'))
        return np.asarray(im.convert('RGB')),alpha,data


def decode(p,allow_alpha=False,*,capture=None,assign=None):
    source={}
    rgb,alpha,data = _read_samples(p,allow_alpha,metadata=source)
    tagged=bool(data)
    if assign is not None:
        # Interpret the original samples. Assigning to the sRGB display copy
        # would apply the source transfer function twice and lose wide colours.
        if source['inputModel']!='RGB':
            raise ValueError('只能为 RGB 原片指定输入配置')
        data=icc.profile(assign)
        if icc.model(data)!='RGB':raise ValueError('源配置必须是 RGB 类型')
    if alpha is not None:
        if alpha.dtype == np.float32:
            if not np.isfinite(alpha).all():
                raise ValueError('无效的透明通道')
            alpha = np.rint(alpha.clip(0,1)*65535).astype(np.uint16)
        elif alpha.dtype==np.uint8:
            alpha = alpha.astype(np.uint16)*257
        if not allow_alpha:
            if alpha.min()!=65535:
                raise ValueError('透明素材请以补丁图层添加')
            alpha=None
    if rgb.dtype==np.float32:
        for y in range(0,len(rgb),256):
            if not (np.abs(rgb[y:y+256]) <= 1.e12).all():
                raise ValueError('浮点图像含非有限值或超过有效范围')
    if data is not None:
        icc.check(data)
    if capture is not None:
        capture.update(source,inputProfile=icc.description(data) if data else 'sRGB',
                       tagged=tagged,bits=rgb.dtype.itemsize*8,
                       profileHash=hashlib.sha256(data or SRGB).hexdigest())
    if not icc.is_srgb(data) or rgb.dtype==np.float32:
        if capture is not None:
            # Retain all wide colours separately. The display master remains
            # RGB16 sRGB for existing masks, computer vision and RGB16 algorithms.
            wide = icc.convert(rgb,data or SRGB,'linear-rec2020',np.float32)
            capture['wide']=put(wide)
            del wide
        result = icc.convert(rgb,data or SRGB,SRGB,np.uint16)
    else:
        result = rgb.astype(np.uint16)*257 if rgb.dtype==np.uint8 else np.ascontiguousarray(rgb)
    return np.dstack((result,alpha)) if alpha is not None else result

def _is_bayer(channels):
    return (len(channels)==4 and sorted(c['channel'] for c in channels)==list('BGGR')
            and {(c['x'],c['y']) for c in channels}=={(0,0),(0,1),(1,0),(1,1)})


def _bayer_clipping(frame, channels, hist=None):
    """Count complete 2x2 Bayer cells, never treating a single site as white RGB."""
    h,w=frame.shape
    height,width=h//2,w//2
    if not height or not width or not _is_bayer(channels):return None
    if hist is None:
        from .diagnostics import sensor
        levels=[c['white'] for c in sorted(channels,key=lambda c:(c['y'],c['x']))]
        _,hist=sensor(frame,levels,2,2,cells=True)
    return dict(total=width*height,partial=int(hist[1:4].sum()),full=int(hist[4]),
                bySaturatedSites=hist.tolist(),omittedSites=h*w-width*height*4)


def read_raw(p,mode='inspect',rect=None):
    if p.suffix.lower() not in RAW:raise ValueError('当前文件不是 RAW')
    with rawpy.imread(str(p)) as raw:
        if mode=='thumbnail':
            t=raw.extract_thumb()
            if t.format==rawpy.ThumbFormat.JPEG:return t.data
            return cv.imencode('.jpg',t.data[:,:,::-1])[1].tobytes()
        if mode=='unpack':
            tmp=CACHE/f'{filehash(p)}.raw.npy'
            with io_lock:
                if not tmp.exists(): np.save(tmp,raw.raw_image)
            return {'buffer':str(tmp),'shape':raw.raw_image.shape,'dtype':str(raw.raw_image.dtype)}
        frame=raw.raw_image_visible
        if mode=='sample':
            x,y,w,h=rect
            if min(x,y)<0 or min(w,h)<1 or w*h>4096 or x+w>frame.shape[1] or y+h>frame.shape[0]:raise ValueError('采样范围无效或大于 4096 个像素')
            return {'space':'raw_visible','values':frame[y:y+h,x:x+w].tolist()}
        sizes=raw.sizes
        data={'libraw':'.'.join(map(str,rawpy.libraw_version)),'sizes':sizes._asdict(),'black':raw.black_level_per_channel,
             'white':raw.white_level,'wb':raw.camera_whitebalance,'pattern':raw.raw_pattern.tolist() if raw.raw_pattern is not None else None}
        if mode in ('histogram','clipping'):
            if raw.raw_pattern is None: raise ValueError('仅支持有 CFA 的传感器直方图')
            sy,sx=raw.raw_pattern.shape
            data['channels']=[]
            for y in range(sy):
                for x in range(sx):
                    # raw_color takes coordinates in the uncropped sensor.
                    c=int(raw.raw_color(sizes.top_margin+y,sizes.left_margin+x))
                    levels=raw.camera_white_level_per_channel
                    white=(levels[c] if levels and c<len(levels) else None) or raw.white_level
                    data['channels'].append(dict(channel=chr(raw.color_desc[c]),x=x,y=y,white=white))
            from .diagnostics import sensor
            channels=data['channels']
            stats,cells=sensor(frame,[c['white'] for c in channels],sx,sy,
                               cells=mode=='clipping' and _is_bayer(channels))
            for ch,bins in zip(channels,stats):
                ch.update(clipped=int(bins[256]),samples=int(bins[257]),bins=bins[:256].tolist())
            if mode=='clipping':
                data['bayerCells']=_bayer_clipping(frame,channels,cells)
        return data
def metadata(src):
    """Read the EXIF directory, not the image. ARW is a TIFF container."""
    try:
        with Path(src).open('rb') as stream:
            if stream.read(2) in (b'II',b'MM'):
                stream.seek(0)
                ex=Image.Exif()
                ex.load_from_fp(stream)
                sub=ex.get_ifd(34665)
            else:
                stream.seek(0)
                with Image.open(stream) as im:
                    ex=im.getexif()
                    sub=ex.get_ifd(34665)
            def string(k):
                v=sub.get(k,ex.get(k))
                return (v.decode("utf8","replace").strip("\x00 ") if isinstance(v,bytes) else str(v or '').strip())[:150]
            def number(k,limit):
                try:n=float(sub.get(k,ex.get(k)))
                except (TypeError,ValueError,ZeroDivisionError,OverflowError):return None
                return round(n,5) if 0<n<=limit else None
            return dict(maker=string(271),camera=string(272),lensMaker=string(42035),lens=string(42036),
                        iso=number(34855,2000000),shutter=number(33434,7200),
                        orientation=int(number(274,8) or 1),focal=number(37386,5000),
                        equivalent=number(41989,10000),aperture=number(33437,256),distance=number(37382,10000))
    except (OSError,SyntaxError,ValueError,KeyError,TypeError,IndexError,OverflowError):
        return {}


def import_master(path):
    from . import rawtherapee
    p=Path(path).resolve(strict=True)
    if not p.is_file() or p.suffix.lower() not in TYPES:raise ValueError('不支持的素材格式')
    digest=filehash(p)
    raw=p.suffix.lower() in RAW
    info=metadata(p) if raw else {}
    m=dict(id=digest[:20],name=p.name,path=str(p),hash=digest,raw=raw,info=info)
    if raw:
        # Diagnostic support must never decide which RAW files RT can open.
        try:info.update(read_raw(p))
        except (ValueError,OSError,rawpy.LibRawError) as exc:info['sensorWarning']=str(exc)
        m.update(rawtherapee.initial(m))
        m.update(w=m['rt']['w'],h=m['rt']['h'])
    else:
        try:info.update(public_metadata(p))
        except Image.UnidentifiedImageError:
            if p.suffix.lower() not in ('.tif','.tiff'):raise
        pixels=decode(p,capture=info)
        m.update(h=pixels.shape[0],w=pixels.shape[1],master=put(pixels))
        m.update(rawtherapee.initial(m))
    if filehash(p)!=digest:raise ValueError('导入期间文件已变化')
    return m

def encode(img,fmt='jpg',*,space='srgb',quantization='legacy',png_compression=2):
    if fmt=='jpg':
        from .quantize import reduce8
        s=io.BytesIO(); Image.fromarray(reduce8(img,quantization)).save(s,'JPEG',quality=94,subsampling=0,icc_profile=icc.profile(space))
        return s.getvalue()
    if fmt=='png':
        if img.ndim==3:
            from .exporting import _png, Options
            return _png(img,Options(space=space,pngCompression=png_compression))
        return cv.imencode('.png',img)[1].tobytes()
    raise ValueError('未知类型')
