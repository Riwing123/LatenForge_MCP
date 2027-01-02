"""ICC colour transforms for RGB, CMYK and gray input and high-precision proofing.

Pillow's ImageCms RGB path uses 8-bit buffers. Use the Little CMS shipped with
the pinned RawTherapee runtime for contiguous RGB16 and float32 transforms.
Profile names are display metadata, never a substitute for reading the tags.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import ctypes as ct
import ctypes.util
from functools import lru_cache
import hashlib
from io import BytesIO
import os
from pathlib import Path
import re
import struct
from threading import local, Lock, RLock
from uuid import uuid4

import numpy as np
from PIL import ImageCms

ROOT = Path(__file__).resolve().parents[1]
MAX_ICC = 8 * 1024**2
WINDOWS_DLL = ROOT/'.runtime/rawtherapee/app/liblcms2-2.dll'
SPACES = {
    'srgb': 'sRGB',
    'display-p3': 'Display P3',
    'adobe-rgb': 'Adobe RGB (1998)',
    'prophoto-rgb': 'ProPhoto RGB',
    'linear-rec2020': 'Linear Rec.2020',
}
INTENTS = {'perceptual': 0, 'relative': 1, 'saturation': 2, 'absolute': 3}
# ICC parametric tone curve type 3, Little CMS function 4, encoded -> linear.
_SRGB_TRC = (2.4, 1/1.055, .055/1.055, 1/12.92, .04045)
_D65 = (.3127, .3290)
_RGB = {
    'display-p3': (_D65, ((.68,.32), (.265,.69), (.15,.06)), _SRGB_TRC),
    'adobe-rgb': (_D65, ((.64,.33), (.21,.71), (.15,.06)), (563/256,)),
    'prophoto-rgb': ((.3457,.3585), ((.7347,.2653), (.1596,.8404), (.0366,.0001)),
                     (1.8, 1., 0., 1/16, 1/32)),
    'linear-rec2020': (_D65, ((.708,.292), (.170,.797), (.131,.046)), (1.,)),
}
_P, _I, _U, _D = ct.c_void_p, ct.c_int, ct.c_uint32, ct.c_double
# PT_RGB, three components, native byte order. Float samples can exceed [0,1].
_FMT = {np.dtype(np.uint8): 0x40019, np.dtype(np.uint16): 0x4001a,
        np.dtype(np.float32): 0x44001c}
_MODELS = {
    b'RGB ': (3, _FMT),
    b'CMYK': (4, {np.dtype(np.uint8):0x60021, np.dtype(np.uint16):0x60022}),
    b'GRAY': (1, {np.dtype(np.uint8):0x30009, np.dtype(np.uint16):0x3000a}),
}
_CUSTOM = re.compile(r'icc-[a-f0-9]{64}\Z')
_lock = RLock()
# Shared by preview, analysis and export. Threads start only for large images.
_WORKERS = min(8, max(1, (os.cpu_count() or 2) // 2))
_pool = ThreadPoolExecutor(_WORKERS, thread_name_prefix='icc')


def _stable(blob):
    # Deterministic generated profiles across worker restarts. A zero ID is
    # permitted by ICC and prevents retaining a digest for the old timestamp.
    return (blob[:24] + struct.pack('>6H', 2026,1,1,0,0,0) + blob[36:84]
            + bytes(16) + blob[100:])


SRGB = _stable(ImageCms.ImageCmsProfile(ImageCms.createProfile('sRGB')).tobytes())


@lru_cache(maxsize=1)
def _lib():
    path = (WINDOWS_DLL if os.name == 'nt'
            else ctypes.util.find_library('lcms2'))
    try:
        if not path:
            raise OSError()
        lib = ct.CDLL(str(path))
    except OSError as exc:
        raise ValueError('找不到 Little CMS 2，请检查 RawTherapee 运行库') from exc

    def bind(name, result, *args):
        f = getattr(lib, 'cms' + name)
        f.restype, f.argtypes = result, args
    bind('GetEncodedCMMversion', _U)
    bind('OpenProfileFromMem', _P, _P, _U)
    bind('CloseProfile', _I, _P)
    bind('BuildParametricToneCurve', _P, _P, _I, _P)
    bind('FreeToneCurve', None, _P)
    bind('CreateRGBProfile', _P, _P, _P, _P)
    bind('MLUalloc', _P, _P, _U)
    bind('MLUfree', None, _P)
    bind('MLUsetASCII', _I, _P, ct.c_char_p, ct.c_char_p, ct.c_char_p)
    bind('WriteTag', _I, _P, _U, _P)
    bind('SaveProfileToMem', _I, _P, _P, _P)
    bind('CreateTransform', _P, _P, _U, _P, _U, _U, _U)
    bind('DeleteTransform', None, _P)
    bind('DoTransform', None, _P, _P, _P, _U)
    bind('CIE2000DeltaE', _D, _P, _P, _D, _D, _D)
    return lib


def runtime_status():
    """No DLL load or profile reads on the prompt/status path."""
    loaded = bool(_lib.cache_info().currsize)
    return dict(loaded=loaded,missing=[] if loaded or os.name!='nt' or WINDOWS_DLL.is_file()
                else [WINDOWS_DLL.name])


def version():
    v = _lib().cmsGetEncodedCMMversion()
    return f'{v//1000}.{v%1000//10}.{v%10}'


@lru_cache(maxsize=5)
def builtin(space):
    if space == 'srgb':
        return SRGB
    if space not in _RGB:
        raise ValueError('未知的 RGB 色彩空间')
    lib = _lib()
    white, primaries, trc = _RGB[space]
    w = (_D*3)(*white, 1.)
    p = (_D*9)(*(v for x,y in primaries for v in (x,y,1.)))
    params = (_D*len(trc))(*trc)
    curve = lib.cmsBuildParametricToneCurve(None, 1 if len(trc)==1 else 4, params)
    if not curve:
        raise ValueError('无法构建 ICC 传递曲线')
    try:
        handle = lib.cmsCreateRGBProfile(w, p, (_P*3)(curve,curve,curve))
    finally:
        lib.cmsFreeToneCurve(curve)
    if not handle:
        raise ValueError('无法创建 RGB 配置文件')
    try:
        name = lib.cmsMLUalloc(None, 1)
        if not name:
            raise ValueError('ICC 描述分配失败')
        try:
            if not (lib.cmsMLUsetASCII(name, b'en', b'US', SPACES[space].encode('ascii'))
                    and lib.cmsWriteTag(handle, 0x64657363, name)):
                raise ValueError('无法设置 ICC 描述')
        finally:
            lib.cmsMLUfree(name)
        n = _U()
        if not lib.cmsSaveProfileToMem(handle, None, ct.byref(n)) or not 128 <= n.value <= MAX_ICC:
            raise ValueError('ICC 配置文件大小异常')
        data = ct.create_string_buffer(n.value)
        if not lib.cmsSaveProfileToMem(handle, data, ct.byref(n)):
            raise ValueError('无法编码 ICC 配置文件')
        return _stable(data.raw[:n.value])
    finally:
        lib.cmsCloseProfile(handle)


def check(data):
    if (not isinstance(data, bytes) or not 132 <= len(data) <= MAX_ICC
            or data[36:40] != b'acsp' or not 132 <= int.from_bytes(data[:4],'big') <= len(data)):
        raise ValueError('ICC 配置文件损坏或超过 8 MiB')
    if (data[16:20] not in _MODELS or data[12:16] not in (b'mntr', b'prtr', b'scnr', b'spac')
            or data[16:20]==b'CMYK' and data[12:16]!=b'prtr'):
        raise ValueError('请使用 RGB 配置、CMYK 印刷配置或灰度输入配置')


def model(data):
    if isinstance(data,str):
        data=profile(data)
    check(data)
    return data[16:20].decode('ascii').strip()


def _format(data, dtype, samples=None):
    channels,formats=_MODELS[data[16:20]]
    if (dtype not in formats or (samples is not None and
            (samples.ndim!=3 or samples.shape[2]!=channels or not samples.size))):
        raise ValueError('图像通道或位深与 ICC 配置不匹配')
    return channels,formats[dtype]


def description(data):
    check(data)
    try:
        name = ImageCms.getProfileDescription(ImageCms.ImageCmsProfile(BytesIO(data)))
    except (ValueError, OSError, ImageCms.PyCMSError) as exc:
        raise ValueError('ICC 配置文件无法读取') from exc
    return ' '.join(name.replace('\x00','').split())[:100] or model(data)+' ICC'


def is_srgb(data):
    return not data or data == SRGB or _stable(data) == SRGB


class _Transform:
    def __init__(self, src, dst, in_format, out_format, intent, bpc):
        lib = _lib()
        self._config = (src, dst, in_format, out_format, intent, bpc)
        self._workers = local()
        self._lock = Lock()
        self._free = lib.cmsDeleteTransform
        self._run = lib.cmsDoTransform
        self.handle = None
        a = lib.cmsOpenProfileFromMem(src, len(src))
        b = lib.cmsOpenProfileFromMem(dst, len(dst))
        try:
            if a and b:
                # Disable the shared pixel cache. Do not approximate the transform
                # with an 8-bit or low-resolution sampled RGB table.
                flags = 0x0040 | 0x0100
                if bpc and intent != 'absolute':
                    flags |= 0x2000
                self.handle = lib.cmsCreateTransform(a, in_format, b, out_format, INTENTS[intent], flags)
        finally:
            if a:
                lib.cmsCloseProfile(a)
            if b:
                lib.cmsCloseProfile(b)
        if not self.handle:
            raise ValueError('不能用这些配置文件建立颜色转换')

    def __del__(self):
        if getattr(self, 'handle', None):
            self._free(self.handle)

    def apply(self, src, dst):
        # A shared 12-entry cache owns these thread-local handles. Don't
        # multiply the memory cost of large printer LUTs by the worker count.
        height, width = src.shape[:2]
        n = min(_WORKERS, height, height * width // 32768)
        if n < 2 or sum(map(len, self._config[:2])) > 512 * 1024:
            with self._lock:
                self._serial(src, dst)
            return
        rows = (height + n - 1) // n
        jobs = [_pool.submit(self._stripe, src[y:y+rows], dst[y:y+rows])
                for y in range(0, height, rows)]
        for job in jobs:
            job.result()

    def _stripe(self, src, dst):
        # ctypes releases the GIL. Give each worker its own transform handle
        # and disjoint destination rows, even for concurrent API requests.
        op = getattr(self._workers, 'transform', None)
        if op is None:
            self._workers.transform = op = _Transform(*self._config)
        op._serial(src, dst)

    def _serial(self, src, dst):
        # Keep sample rows contiguous without materializing huge broadcast layers.
        for y in range(0,len(src),256):
            p = np.ascontiguousarray(src[y:y+256])
            self._run(self.handle, p.ctypes.data, dst[y:].ctypes.data, p.shape[0]*p.shape[1])


_transform = lru_cache(maxsize=12)(_Transform)


def convert(rgb, src, dst, dtype=np.uint16, intent='relative', bpc=False, *, out=None):
    """Transform colour samples. Alpha and masks must stay outside the CMM."""
    if isinstance(src, str):
        src = profile(src)
    if isinstance(dst, str):
        dst = profile(dst)
    check(src)
    check(dst)
    dtype = np.dtype(dtype)
    _,source_type=_format(src,rgb.dtype,rgb)
    channels,dest_type=_format(dst,dtype)
    shape=(*rgb.shape[:2],channels)
    if out is not None and (out.shape!=shape or out.dtype!=dtype or not out.flags.c_contiguous
                            or not out.flags.writeable or np.shares_memory(rgb,out)):
        raise ValueError('ICC 输出缓冲区无效')
    if not isinstance(intent,str) or intent not in INTENTS:
        raise ValueError('无效的色彩转换意图')
    if src == dst and dtype == rgb.dtype:
        if out is None:return rgb
        np.copyto(out,rgb)
        return out
    if src == dst and rgb.dtype == np.uint8 and dtype == np.uint16:
        return np.multiply(rgb,257,dtype=np.uint16,out=out)
    op = _transform(src, dst, source_type, dest_type, intent, bpc)
    if out is None:out = np.empty(shape,dtype)
    op.apply(rgb, out)
    if dtype == np.float32 and not finite(out):
        raise ValueError('颜色转换得到无效的浮点颜色')
    return out


def finite(rgb):
    """Bound temporary storage even for a full-frame float image."""
    return all(np.isfinite(rgb[y:y+256]).all() for y in range(0,len(rgb),256))


@lru_cache(maxsize=1)
def _lab_profile():
    return ImageCms.ImageCmsProfile(ImageCms.createProfile('LAB')).tobytes()


def lab(samples, space):
    """ICC PCS D50 Lab, doubles, for a bounded sample grid only."""
    data=profile(space) if isinstance(space,str) else space
    check(data)
    _,sample_type=_format(data,samples.dtype,samples)
    if samples.shape[0]*samples.shape[1]>65536:
        raise ValueError('需要不超过 65536 个颜色样本')
    out=np.empty((*samples.shape[:2],3),np.float64)
    # TYPE_Lab_DBL: floating point, PT_Lab = 10, 3 channels, double samples.
    _transform(data,_lab_profile(),sample_type,0x4a0018,'relative',False).apply(samples,out)
    return out


def delta_e(a,b):
    """CIEDE2000, KL=KC=KH=1. Limit work to diagnostics, never per preview pixel."""
    a,b=np.ascontiguousarray(a,np.float64),np.ascontiguousarray(b,np.float64)
    if (a.shape!=b.shape or not a.ndim or a.shape[-1]!=3 or a.size>3*65536 or
            not np.isfinite(a).all() or not np.isfinite(b).all()):
        raise ValueError('Lab 样本无效')
    from .native import native
    d=np.empty(a.shape[:-1],np.float64)
    native.deltaE00(_lib().cmsCIE2000DeltaE,a.ctypes.data,b.ctypes.data,d.size,d.ctypes.data)
    return d


def directory():
    from .media import PROJECT
    folder = PROJECT/'icc'
    folder.mkdir(exist_ok=True)
    if folder.resolve() != folder or folder.is_symlink() or folder.is_junction():
        raise ValueError('ICC 目录不可用')
    return folder


def profile(space):
    if not isinstance(space,str):
        raise ValueError('未知的色彩空间')
    if space in SPACES:
        return builtin(space)
    if not _CUSTOM.fullmatch(space):
        raise ValueError('未知的色彩空间')
    f = directory()/(space + '.icc')
    if not f.is_file() or f.is_symlink() or f.stat().st_size > MAX_ICC:
        raise ValueError('找不到已导入的 ICC 配置文件')
    data = f.read_bytes()
    if 'icc-'+hashlib.sha256(data).hexdigest() != space:
        raise ValueError('ICC 文件校验失败')
    if model(data)=='GRAY':raise ValueError('灰度配置暂时只支持嵌入式输入')
    return data


def register(data):
    name = description(data)
    family=model(data)
    if family=='GRAY':
        raise ValueError('灰度配置仅支持嵌入式输入')
    # A proof requires a working transform in both directions.
    test = np.array([[[0,0,0], [65535,65535,65535], [40000,30000,20000]]], np.uint16)
    convert(convert(test, SRGB, data), data, SRGB)
    for key in SPACES:
        if _stable(data) == builtin(key):
            return {'id':key, 'name':SPACES[key]}
    key = 'icc-'+hashlib.sha256(data).hexdigest()
    with _lock:
        f = directory()/(key+'.icc')
        if not f.exists():
            temp = f.with_suffix('.'+uuid4().hex+'.tmp')
            try:
                with temp.open('xb') as stream:
                    stream.write(data)
                temp.replace(f)
            finally:
                temp.unlink(missing_ok=True)
        profile(key)
    return {'id':key, 'name':name,'model':family}


def catalog():
    items = [{'id':k,'name':v} for k,v in SPACES.items()]
    for f in sorted(directory().glob('icc-*.icc')):
        try:
            data=profile(f.stem)
            items.append({'id':f.stem, 'name':description(data), 'model':model(data),'custom':True})
        except (OSError, ValueError):
            continue
    return {'profiles':items, 'cmm':'Little CMS '+version(), 'folder':str(directory())}
