"""Local source I/O, private working masters and a LibRaw inspection path."""
import os,json,hashlib,math,uuid,threading,io
from pathlib import Path
import cv2 as cv
import numpy as np
import rawpy
from PIL import Image,ImageCms,ImageOps
import tifffile
from . import darktable
ROOT=Path(__file__).resolve().parents[1]
PROJECT=Path(os.getenv("PHOTOCORE_PROJECT",ROOT/'data/Studio.pcore')).resolve()
OBJECTS=PROJECT/'objects'
CACHE=PROJECT/'cache'
EXPORT=PROJECT/'exports'
for d in (OBJECTS,CACHE,EXPORT):d.mkdir(parents=True,exist_ok=True)
if not (PROJECT/'manifest.json').exists():
    (PROJECT/'manifest.json').write_text(json.dumps({'format':'PhotoCore','version':1,'source':'linked','space':'sRGB','core':'0.1'}))
RAW={'.arw','.nef','.cr2','.dng','.rw2','.cr3','.orf','.raf','.srw','.nrw','.pef'}
TYPES=RAW|{'.jpg','.jpeg','.png','.tiff','.tif','.webp'}
SRGB=ImageCms.ImageCmsProfile(ImageCms.createProfile('sRGB')).tobytes()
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
def array(key):
    return np.load(blob(key),mmap_mode='r',allow_pickle=False)
def size_fit(w,h,edge):
    factor=min(1,edge/max(w,h))
    return max(1,round(w*factor)),max(1,round(h*factor))
def proxy(key,edge=1600):
    src=array(key)
    h,w=src.shape[:2]
    if not edge or max(w,h)<=edge:return src
    p=CACHE/f'{key}.{edge}.npy'
    with io_lock:
        if not p.exists():
            out=cv.resize(src,size_fit(w,h,edge),interpolation=cv.INTER_AREA)
            tmp=p.with_suffix('.tmp.npy');np.save(tmp,out);os.replace(tmp,p)
        return np.load(p,mmap_mode='r',allow_pickle=False)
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
def decode(p,allow_alpha=False):
    # Preserve 16-bit sRGB TIFF/PNG. Reject exotic color data instead of silently truncating it.
    with Image.open(p) as im:
        if im.width*im.height>130_000_000:raise ValueError('文件超过 1.3 亿像素')
        icc=im.info.get('icc_profile')
        profile=ImageCms.ImageCmsProfile(io.BytesIO(icc)) if icc else None
        non_srgb=profile and 'srgb' not in ImageCms.getProfileName(profile).lower().replace(' ','')
        if p.suffix.lower() in ('.tif','.tiff','.png'):
            raw=cv.imdecode(np.fromfile(p,np.uint8),cv.IMREAD_UNCHANGED)
            if raw is not None and raw.dtype==np.uint16:
                if non_srgb or im.getexif().get(274,1)!=1:raise ValueError('请先将高位深素材转换为正向 sRGB')
                if raw.ndim==2:return cv.cvtColor(raw,cv.COLOR_GRAY2RGB)
                if raw.shape[2]==4 and allow_alpha:return cv.cvtColor(raw,cv.COLOR_BGRA2RGBA)
                if raw.shape[2]!=3:raise ValueError('高位深输入仅支持 RGB 与灰度')
                return cv.cvtColor(raw,cv.COLOR_BGR2RGB)
        original=ImageOps.exif_transpose(im)
        alpha=None
        if 'A' in original.getbands() or 'transparency' in original.info:
            fg=original.convert('RGBA')
            if fg.getchannel('A').getextrema()[0]!=255:
                if not allow_alpha:raise ValueError('透明素材请以补丁图层添加')
                alpha=np.array(fg.getchannel('A'),dtype='uint16')*257
                original=fg.convert('RGB')
        if non_srgb:
            original=ImageCms.profileToProfile(original,profile,ImageCms.createProfile('sRGB'),outputMode='RGB')
        result=np.asarray(original.convert('RGB'),dtype=np.uint16)*257
        return np.dstack((result,alpha)) if alpha is not None else result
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
                    plane=frame[y::sy,x::sx]
                    c=int(raw.raw_pattern[y,x]); white=(raw.camera_white_level_per_channel or [raw.white_level]*4)[c] or raw.white_level
                    hist=np.histogram(plane,bins=256,range=(0,white+1))[0]
                    data['channels'].append(dict(channel=chr(raw.color_desc[c]),x=x,y=y,white=white,clipped=int((plane>=white).sum()),bins=hist.tolist()))
        return data
def sidecar(k):
    return PROJECT/'develop'/(safe_id(k)+'.xmp')
def dark_master(p,stack,xmp=None):
    t=CACHE/(uuid.uuid4().hex+'.ppm')
    try:
        recipe=darktable.develop(p,t,stack,xmp)
        recipe_id=hashlib.sha256(recipe).hexdigest()
        dst=sidecar(recipe_id)
        dst.parent.mkdir(exist_ok=True)
        if not dst.exists():
            tmp=dst.with_suffix('.'+uuid.uuid4().hex+'.tmp')
            tmp.write_bytes(recipe);tmp.replace(dst)
        raw=cv.imdecode(np.fromfile(t,np.uint8),cv.IMREAD_UNCHANGED)
        if raw is None or raw.dtype!=np.uint16 or raw.ndim!=3:raise ValueError('darktable 未输出 16 位 RGB')
        return cv.cvtColor(raw,cv.COLOR_BGR2RGB),recipe_id
    finally:t.unlink(missing_ok=True)
def import_master(path):
    p=Path(path).resolve(strict=True)
    if not p.is_file() or p.suffix.lower() not in TYPES:raise ValueError('不支持的素材格式')
    digest=filehash(p)
    raw=p.suffix.lower() in RAW
    info=read_raw(p) if raw else public_metadata(p)
    if raw:
        try:info.update(public_metadata(p))
        except Exception:pass
    pixels,recipe=dark_master(p,[]) if raw else (decode(p),None)
    h,w=pixels.shape[:2];key=put(pixels)
    if filehash(p)!=digest:raise ValueError('导入期间文件已变化')
    return dict(id=digest[:20],name=p.name,path=str(p),hash=digest,master=key,xmp=recipe,raw=raw,info=info,w=w,h=h)
def encode(img,fmt='jpg'):
    if fmt=='jpg':
        s=io.BytesIO(); Image.fromarray((img>>8).astype('uint8')).save(s,'JPEG',quality=94,subsampling=0,icc_profile=SRGB)
        return s.getvalue()
    if fmt=='png':
        return cv.imencode('.png',cv.cvtColor(img,cv.COLOR_RGB2BGR) if img.ndim==3 else img)[1].tobytes()
    raise ValueError('未知类型')
