"""Native counters for preview, clipping reports and gamut overlays.

Arrays remain owned by the caller during synchronous native calls. Only
non-contiguous or unaligned views require staging.
"""
import numpy as np

from . import quantize
from .native import native

# Matches measure16 in native/analysis.cpp. Last result slot is max ink.
_COUNTERS = ('anyWhite','allWhite','anyBlack','allBlack','newWhite','newBlack',
             'newPureWhite','newPureBlack','anyWhite8','anyBlack8','newWhite8',
             'newBlack8','allWhite8','allBlack8')


def _image(image, dtype, channels):
    if image.ndim!=3 or image.shape[2]!=channels or image.dtype!=dtype:
        raise ValueError('无效的分析缓冲区')
    return np.require(image,requirements=['C','A'])


def preview(img):
    h,w=img.shape[:2]
    if img.ndim==2:
        return dict(width=w,height=h,mean=float(img.mean()),rgb=[])
    img=_image(img,np.uint16,3)
    hist=np.zeros((3,256),np.uint64)
    sums=np.zeros(3,np.uint64)
    if native.measure16(img.ctypes.data,None,None,w,h,3,0,-1,None,hist.ctypes.data,sums.ctypes.data):
        raise ValueError('预览直方图计算失败')
    return dict(width=w,height=h,mean=(sums/(w*h)).tolist(),rgb=hist.tolist())


def endpoints(out, reference, method, proof=None):
    """Accumulate all 16/8-bit endpoints in a single scan per stripe.

    When printing, proof converts each stripe of ink values to the RGB
    endpoints that the user sees. Histograms remain in the original inks.
    """
    h,w=out.shape[:2]
    if out.shape!=reference.shape or min(w,h)<1:
        raise ValueError('分析图像的尺寸不一致')
    channels=4 if proof else 3
    hist=np.zeros((channels,256),np.uint64)
    totals=np.zeros(len(_COUNTERS)+1,np.uint64)
    mode=('legacy','round','dither').index(method)
    noise=quantize._thresholds() if mode==2 else None
    # Bound staging for non-contiguous input, as well as CMYK conversions.
    stripe=128 if proof or not (out.flags.c_contiguous and reference.flags.c_contiguous) else h
    for y in range(0,h,stripe):
        frame=_image(out[y:y+stripe],np.uint16,channels)
        ref=_image(reference[y:y+stripe],np.uint16,channels)
        display=frame
        if proof:
            display=_image(proof(frame),np.uint16,3)
            ref=_image(proof(ref),np.uint16,3)
            if display.shape!=ref.shape or display.shape[:2]!=frame.shape[:2]:
                raise ValueError('校样尺寸不一致')
        if native.measure16(frame.ctypes.data,display.ctypes.data,ref.ctypes.data,w,len(frame),
                            channels,y,mode,noise.ctypes.data if noise is not None else None,
                            hist.ctypes.data,totals.ctypes.data):
            raise ValueError('端点统计失败')
    return dict(zip(_COUNTERS,map(int,totals))),hist,int(totals[-1])


def sensor(frame, white, sx, sy, *, cells):
    """Inspect individual CFA sites, retaining the sensor's padded row pitch."""
    if (frame.ndim!=2 or frame.dtype!=np.uint16 or not 1<=sx<=16 or not 1<=sy<=16
            or len(white)!=sx*sy or any(not 0<=level<2**32-1 for level in white)):
        raise ValueError('无效的传感器数据或白电平')
    h,w=frame.shape
    pitch=frame.strides[0]
    if (not frame.flags.aligned or frame.strides[1]!=2 or pitch%2
            or not w*2<=pitch<2**32):
        frame=frame.copy(order='C')
    levels=np.asarray(white,np.uint32).reshape(sx*sy).copy()
    channels=np.zeros((sx*sy,258),np.uint64)
    hist=np.zeros(5,np.uint64) if cells else None
    if native.measureSensor(frame.ctypes.data,w,h,frame.strides[0]//2,sx,sy,levels.ctypes.data,
                            channels.ctypes.data,hist.ctypes.data if cells else None):
        raise ValueError('传感器统计失败')
    return channels,hist


def gamut(rgb, matrix, back, mark):
    rgb=_image(rgb,np.float32,3)
    if matrix is not None:
        if matrix.shape!=(3,3) or matrix.dtype!=np.float32:
            raise ValueError('无效的色域矩阵')
        matrix=np.require(matrix,requirements=['C','A'])
    if back is not None:
        back=_image(back,np.float32,3)
        if back.shape!=rgb.shape:
            raise ValueError('色域比较尺寸不一致')
    mask=np.empty(rgb.shape[:2],np.bool_) if mark else None
    ptr=lambda a:None if a is None else a.ctypes.data
    count=native.countGamut(ptr(rgb),rgb.size//3,ptr(matrix),ptr(back),ptr(mask))
    if count<0:
        raise ValueError('色域检查失败')
    return mask if mark else count
