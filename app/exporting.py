"""Resize, proof and encode a committed revision. Never write to a source path."""
from functools import lru_cache
from io import BytesIO
import os
from pathlib import Path
import re
from struct import pack
from typing import Literal
from uuid import uuid4
import zlib

from PIL import Image
from pydantic import BaseModel, ConfigDict, Field, PrivateAttr, ValidationError

from . import psd, repair, icc, color, quantize
from .media import PROJECT, EXPORT, SRGB, cv, np, size_fit, tifffile
from .pixels import big_lock, render, resized
from .masks import alpha
from .state import get, State

FORMATS = {'jpg', 'png', 'tif', 'psd', 'webp', 'cutout', 'alpha'}
MAX_PIXELS = 100_000_000
INVALID = re.compile(r'[<>:"/\\|?*\x00-\x1f]|^(?:con|prn|aux|nul|com[1-9¹²³]|lpt[1-9¹²³]) *(?:\.|$)', re.I)


class Options(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    name: str | None = Field(None, max_length=120)
    width: int | None = Field(None, ge=1, le=30000)
    height: int | None = Field(None, ge=1, le=30000)
    resample: Literal['auto','bicubic','lanczos','bilinear','nearest'] = 'auto'
    ppi: int = Field(300, ge=1, le=2400)
    depth: Literal[8, 16, 32] | None = None
    space: str = Field('srgb', max_length=68)
    intent: Literal['perceptual','relative','absolute','saturation'] = 'perceptual'
    bpc: bool = True
    scene: bool = False
    embedProfile: bool = True
    dither: bool = False
    _quantize: str = PrivateAttr(default='legacy')
    quality: int = Field(94, ge=1, le=100)
    progressive: bool = False
    subsample: bool = False
    pngCompression: int = Field(6, ge=0, le=9)
    lossless: bool = False
    zip: bool = False
    layers: bool = True
    includeOriginal: bool = False


def options(doc, fmt, settings):
    if fmt not in FORMATS:
        raise ValueError('不支持的导出格式')
    try:
        o = Options.model_validate({} if settings is None else settings)
    except ValidationError:
        raise ValueError('请检查导出参数') from None
    if o.name is not None:
        if (not o.name.strip() or o.name != o.name.strip() or o.name.endswith('.')
                or INVALID.search(o.name) or len(o.name.encode('utf8')) > 230):
            raise ValueError('请输入有效的文件名，不含路径或结尾空格')
    w,h = doc['meta']['w'],doc['meta']['h']
    if o.width is None:
        o.width = max(1, round(w*o.height/h)) if o.height else w
    if o.height is None:
        o.height = max(1, round(h*o.width/w))
    limit = 16383 if fmt == 'webp' else 30000
    if max(o.width,o.height) > limit or o.width*o.height > MAX_PIXELS:
        raise ValueError('导出尺寸过大，请缩小尺寸')
    if o.depth is None:
        o.depth = 8 if fmt in ('jpg','webp') else 16
    if fmt in ('jpg','webp') and o.depth != 8:
        raise ValueError('JPEG 和 WebP 仅支持 8 位')
    if o.includeOriginal and (fmt != 'psd' or not o.layers):
        raise ValueError('原始底图仅可用于分层 PSD')
    if fmt == 'alpha':
        o.embedProfile = False
        o.space = 'srgb'
    if o.scene and (fmt != 'tif' or o.depth!=32 or not color.describe(doc)['scene']):
        raise ValueError('RT 高精度底图仅支持 32 位 TIFF')
    if o.depth==32 and (fmt!='tif' or o.space!='linear-rec2020'):
        raise ValueError('32 位导出仅支持线性 Rec.2020 TIFF')
    if o.space=='linear-rec2020' and o.depth==8:
        raise ValueError('线性 RGB 请使用 16 或 32 位导出')
    if o.space!='srgb' and not o.embedProfile:
        raise ValueError('非 sRGB 输出需嵌入 ICC，避免其他软件错误解释颜色')
    if icc.model(o.space)=='CMYK' and fmt!='tif':
        raise ValueError('CMYK 印刷配置仅用于 8/16 位 TIFF')
    if o.dither and (o.depth!=8 or fmt=='alpha' or icc.model(o.space)=='CMYK'):
        raise ValueError('抖动仅用于 8 位 RGB 输出')
    o._quantize=quantize.mode(doc,o.dither)
    return o


def _resize(pixels, size, method):
    h,w = pixels.shape[:2]
    if (w,h) == size:
        return pixels
    interp = {'auto': cv.INTER_AREA if size[0]<=w and size[1]<=h else cv.INTER_CUBIC,
              'bicubic':cv.INTER_CUBIC, 'lanczos':cv.INTER_LANCZOS4,
              'bilinear':cv.INTER_LINEAR, 'nearest':cv.INTER_NEAREST}[method]
    return cv.resize(pixels, size, interpolation=interp)


def _psd_layers(doc, o, composite):
    if not o.layers:
        return []
    s, meta = doc['state'], doc['meta']
    w,h = meta['w'],meta['h']
    def fit(p):
        return _resize(p, (o.width, o.height), o.resample)
    def convert(p):
        return color.from_display(p,o.space,o.intent,o.bpc)
    def original():
        state=State(master=meta['master'],rt=meta.get('rt')).model_dump()
        return fit(color_output({**doc,'state':state},o,0))
    def developed():
        if not s['layers'] and not s['protection']:
            return composite
        state = {**s, 'layers':[], 'protection':None}
        return fit(color_output({**doc,'state':state},o,0))
    def layer_pixels(row,index):
        if row.get('heal'):
            state = {**s, 'layers':s['layers'][:index], 'protection':None}
            under={**doc,'state':state}
            managed=not color.compatibility_steps(doc)
            pixels=color_output(under,o,0) if managed else render(under,0)
            repair.apply(pixels,row,meta,w,h,(0,0,w,h))
            return fit(pixels) if managed else convert(fit(pixels))
        if row['rgb']:
            return fit(convert(resized(row['rgb'], w, h)))
        value = np.array([int(row['color'][i:i+2],16)*257 for i in (1,3,5)],dtype='uint16')
        return np.broadcast_to(convert(value.reshape((1,1,3))), (o.height, o.width, 3))
    def selection(row):
        mask = alpha(row['mask'], meta, w, h)
        return fit(mask) if mask is not None else np.zeros((o.height, o.width),'uint16')
    result = []
    if o.includeOriginal:
        result.append(psd.PlaneLayer('原始底图', original, visible=False))
    result.append(psd.PlaneLayer('Latent Forge · 已调整底图', developed))
    for index,row in enumerate(s['layers']):
        result.append(psd.PlaneLayer(row['name'], lambda r=row,i=index:layer_pixels(r,i), lambda r=row:selection(r),
                                     row['mode'], row['opacity'], row['enabled']))
    lock = s['protection']
    if lock:
        result.append(psd.PlaneLayer('保护区域', lambda:fit(color.protected_output(doc,0,o.space,o.intent,o.bpc,o.depth)),
                      lambda:fit(cv.compare(resized(lock['mask'], w, h), 0, cv.CMP_GT).astype('uint16')*257)))
    return result


def _psd_args(doc, o, image=None):
    return o.depth, o.ppi, icc.profile(o.space) if o.embedProfile else None, _psd_layers(doc, o, image)


def color_output(doc, o, edge):
    return color.output(doc,edge,o.space,o.intent,o.bpc,o.depth,o.scene)


def _raster(doc, kind, o, edge=0):
    if kind == 'alpha':
        return render(doc, edge, source='mask')
    rgb = color_output(doc,o,edge)
    if kind == 'cutout':
        mask = render(doc, edge, source='mask')
        if not mask.any():
            raise ValueError('请先建立选区')
        return np.dstack((rgb, mask))
    return rgb


def _scaled(p, o, size):
    if p.ndim == 3 and p.shape[2] == 4 and p.shape[1::-1] != size and icc.model(o.space)!='CMYK':
        # Filter transparency together with premultiplied RGB to avoid matte fringes.
        f = p.astype('float32')
        f[:,:,:3] *= f[:,:,3:]/65535
        f = _resize(f, size, o.resample)
        f[:,:,:3] *= 65535/np.maximum(f[:,:,3:], 1.)
        p = np.rint(f.clip(0,65535)).astype('uint16')
    else:
        p = _resize(p, size, o.resample)
    if o.depth==32 and not icc.finite(p):
        raise ValueError('32 位导出包含无效的浮点颜色')
    if o.depth!=8:
        return p
    if p.ndim==2:
        return quantize.reduce8(p,'legacy')
    if p.shape[2]==4 and icc.model(o.space)!='CMYK':
        return np.dstack((quantize.reduce8(p[:,:,:3],o._quantize),quantize.reduce8(p[:,:,3],'legacy')))
    return quantize.reduce8(p,o._quantize)


def _chunk(tag, data):
    return pack('>I',len(data)) + tag + data + pack('>I',zlib.crc32(tag+data))


def _png(image, o):
    # Pillow reduces RGB16 to RGB8. Keep all bits, including user alpha,
    # and insert the standard profile and density chunks before IDAT.
    if image.ndim == 3:
        image = cv.cvtColor(image, cv.COLOR_RGBA2BGRA if image.shape[2]==4 else cv.COLOR_RGB2BGR)
    ok, buf = cv.imencode('.png', image, [cv.IMWRITE_PNG_COMPRESSION, o.pngCompression])
    if not ok:
        raise ValueError('PNG 编码失败')
    density = round(o.ppi / .0254)
    chunks = _chunk(b'pHYs', pack('>IIB', density, density, 1))
    if o.embedProfile:
        chunks += _chunk(b'iCCP', o.space.encode('ascii') + b'\0\0' + zlib.compress(icc.profile(o.space)))
    return buf[:33].tobytes() + chunks + buf[33:].tobytes()


def _encode(fp, image, fmt, o):
    profile = icc.profile(o.space) if o.embedProfile else None
    if fmt in ('jpg','webp'):
        args = dict(quality=o.quality)
        if profile:
            args['icc_profile'] = profile
        if fmt == 'jpg':
            args.update(dpi=(o.ppi,o.ppi), progressive=o.progressive, subsampling=2 if o.subsample else 0)
        else:
            args.update(lossless=o.lossless)
        Image.fromarray(image).save(fp, 'JPEG' if fmt=='jpg' else 'WEBP', **args)
    elif fmt == 'tif':
        tifffile.imwrite(fp, image, photometric='separated' if image.shape[2]==4 else 'rgb',
                         iccprofile=profile, metadata=None,
                         compression='deflate' if o.zip else None,
                         resolution=(o.ppi,o.ppi), resolutionunit='inch')
    else:
        fp.write(_png(image, o))

def _verify(path, fmt, o):
    if fmt == 'psd':  # psd.write already checks the complete section lengths
        return
    if fmt == 'tif':
        with tifffile.TiffFile(path) as f:
            p = f.pages[0]
            printing = icc.model(o.space)=='CMYK'
            if (p.dtype.itemsize*8 != o.depth or p.shape != (o.height,o.width,4 if printing else 3)
                    or p.photometric != (5 if printing else 2) or p.extrasamples
                    or (34675 in p.tags) != o.embedProfile
                    or (o.embedProfile and p.tags[34675].value!=icc.profile(o.space))
                    or (o.depth==32 and p.dtype!=np.float32)):
                raise ValueError('TIFF 回读失败')
    else:
        with Image.open(path) as im:
            if im.size != (o.width,o.height):
                raise ValueError('尺寸回读失败')
            if im.info.get('icc_profile')!=(icc.profile(o.space) if o.embedProfile else None):
                raise ValueError('ICC 颜色配置文件回读失败')
            im.verify()


def _publish(tmp, stem, ext):
    # Reserve a fresh name atomically, including when another studio exports.
    for number in range(1, 10001):
        path = EXPORT / (stem + (f' ({number})' if number>1 else '') + '.' + ext)
        try:
            with path.open('xb'):
                pass
        except FileExistsError:
            continue
        try:
            os.replace(tmp, path)
        except OSError:
            path.unlink(missing_ok=True)
            raise
        return path
    raise ValueError('同名文件过多，请修改文件名')


def save_image(doc, fmt, settings=None):
    o = options(doc, fmt, settings)
    if EXPORT.resolve(strict=True) != PROJECT/'exports' or EXPORT.is_symlink() or EXPORT.is_junction():
        raise ValueError('导出目录不可用')
    ext = 'png' if fmt in ('alpha','cutout') else fmt
    stem = o.name or f"{Path(doc['meta']['name']).stem[:60]}-{fmt}-v{doc['head']}-{uuid4().hex[:8]}"
    if not o.name:
        stem = re.sub(r'[<>:"/\\|?*\x00-\x1f]', '_', stem)
    tmp = EXPORT/(uuid4().hex+'.tmp')
    size = o.width,o.height
    with big_lock:
        if fmt == 'psd':
            psd.size(*size, *_psd_args(doc, o))
        try:
            with tmp.open('xb') as fp:
                data = _raster(doc, fmt, o)
                if fmt == 'psd':
                    image = _resize(data, size, o.resample)
                    psd.write(fp, image, *_psd_args(doc, o, image),quantization=o._quantize)
                else:
                    _encode(fp, _scaled(data, o, size), fmt, o)
            _verify(tmp, fmt, o)
            dst = _publish(tmp, stem, ext)
        finally:
            tmp.unlink(missing_ok=True)
    return dict(name=dst.name, path=str(dst), bytes=dst.stat().st_size, head=doc['head'],
                width=o.width, height=o.height, depth=o.depth, format=fmt, space=o.space,
                colorModel='GRAY' if fmt=='alpha' else icc.model(o.space),
                quantization=o._quantize if o.depth==8 and fmt!='alpha' else None,
                embedded=o.embedProfile,scene=o.scene,compatibility=color.describe(doc)['compatibility'])


@lru_cache(maxsize=1)
def _proof_source(doc_id, head, kind, space, intent, bpc, depth, scene):
    # Immutable committed version, one bounded proxy only. Never create an export.
    o = Options(space=space,intent=intent,bpc=bpc,depth=depth,scene=scene)
    return _raster(get(doc_id,head), kind, o, 1200)


def proof(doc, fmt, settings=None):
    o = options(doc, fmt, settings)
    kind = fmt if fmt in ('alpha','cutout') else 'rgb'
    w,h = size_fit(o.width,o.height,1200)
    if fmt == 'psd':
        estimate = psd.size(o.width, o.height, *_psd_args(doc, o))
    with big_lock:
        source = _proof_source(doc['meta']['id'],doc['head'],kind,o.space,o.intent,o.bpc,o.depth,o.scene)
        img = _scaled(source, o, (w,h))
        if fmt != 'psd':
            buf = BytesIO()
            _encode(buf, img, fmt, o)
            data = buf.getvalue()
            estimate = round(len(data) * o.width*o.height/(w*h))
            if fmt != 'tif':
                mime = {'jpg':'image/jpeg','webp':'image/webp'}.get(fmt,'image/png')
                return data, mime, estimate
        if icc.model(o.space)=='CMYK':
            view=icc.convert(img,o.space,'srgb',np.uint16,'relative',o.bpc)
            return _png(view,Options()),'image/png',estimate
        if o.depth==32 or o.space=='linear-rec2020':
            # The preview is a display proxy, never reinterpret float bytes as a PNG.
            img = icc.convert(img,o.space,'srgb',np.uint16)
            return _png(img,Options()),'image/png',estimate
        return _png(img, o), 'image/png', estimate
