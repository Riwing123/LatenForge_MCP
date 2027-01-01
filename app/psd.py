"""Photoshop v1 RGB files. Planar, uncompressed pixels with a full composite.

The layer records follow Adobe's Photoshop File Formats specification.
Keep only headers in memory and stream each channel in strips.
"""
from dataclasses import dataclass
from struct import pack
from typing import Callable

import numpy as np

from .quantize import reduce8

MODES = {'normal': b'norm', 'multiply': b'mul ', 'screen': b'scrn', 'overlay': b'over'}


@dataclass
class PlaneLayer:
    name: str
    pixels: Callable[[], np.ndarray]
    mask: Callable[[], np.ndarray] | None = None
    mode: str = 'normal'
    opacity: float = 1.
    visible: bool = True


def _pad(data, boundary=4):
    return data + b'\0' * (-len(data) % boundary)


def _block(data):
    return pack('>I', len(data)) + data


def _resource(number, data):
    return b'8BIM' + pack('>H2xI', number, len(data)) + _pad(data, 2)


def _record(layer, rect, plane_bytes, index):
    # Mask rectangles use document coordinates. Do not bake the mask into
    # transparency: it must be possible to paint it back in Photoshop.
    mask = rect + bytes(4) if layer.mask else b''
    ids = [-1, 0, 1, 2] + ([-2] if mask else [])
    channels = b''.join(pack('>hI', i, plane_bytes + 2) for i in ids)
    name = layer.name.replace('\0', '')[:255] or 'Layer'
    short = name.encode('mac_roman', 'replace')[:255]
    text = name.encode('utf-16-be')
    extra = (_block(mask) + _block(b'') + _pad(bytes([len(short)]) + short)
             + b'8BIMluni' + _block(_pad(pack('>I', len(text)//2) + text))
             + b'8BIMlyid' + _block(pack('>I', index)))
    return (rect + pack('>H', len(ids)) + channels + b'8BIM' + MODES[layer.mode]
            + bytes([round(255*layer.opacity), 0, 8 if layer.visible else 10, 0])
            + _block(extra))


def _plan(w, h, depth, ppi, profile, layers):
    if max(w, h) > 30000 or len(layers) > 8000:
        raise ValueError('超出 PSD 尺寸或图层限制')
    header = b'8BPS' + pack('>H6xHIIHH', 1, 3, h, w, depth, 3) + _block(b'')
    resources = _resource(1005, pack('>IHHIHH', ppi << 16, 1, 1, ppi << 16, 1, 1))
    if profile:
        resources += _resource(1039, profile)
    if layers:
        active = max(i for i, layer in enumerate(layers) if layer.visible)
        resources += _resource(1024, pack('>H', active))
    header += _block(resources)
    n = w*h*(depth//8)
    channel_bytes = sum(4 + int(s.mask is not None) for s in layers) * (n+2)
    if channel_bytes + n*3 >= 2**31:
        raise ValueError('PSD 超过 2 GB，请缩小尺寸、改用 8 位或合并图层')
    tail = b''
    if layers:
        rect = pack('>iiii', 0, 0, h, w)
        records = pack('>h', len(layers)) + b''.join(
            _record(layer, rect, n, i+1) for i, layer in enumerate(layers))
        length = len(records) + channel_bytes
        if depth == 16:
            # RGB16 stores layer info in the global Lr16 tagged block.
            prefix = bytes(8) + b'8BIMLr16' + pack('>I', length)
            tail = bytes(-length % 4)
        else:
            prefix = pack('>I', length + length % 2)
            tail = bytes(length % 2 + 4)  # alignment, then empty global mask
        header += pack('>I', len(prefix)+length+len(tail)) + prefix + records
    else:
        header += bytes(4)
    size = len(header) + channel_bytes + len(tail) + 2 + n*3
    if size >= 2**31:
        raise ValueError('PSD 超过 2 GB，请缩小尺寸、改用 8 位或合并图层')
    return header, tail, size


def size(w, h, depth, ppi, profile, layers):
    return _plan(w, h, depth, ppi, profile, layers)[2]


def write(fp, composite, depth, ppi, profile, layers, *, quantization='legacy'):
    h, w = composite.shape[:2]
    header, tail, expected = _plan(w, h, depth, ppi, profile, layers)

    def plane(data,method=quantization):
        if data.shape != (h, w) or data.dtype != np.uint16:
            raise ValueError('图层尺寸或位深不匹配')
        for y in range(0, h, 256):
            rows = data[y:y+256]
            fp.write((rows.astype('>u2') if depth == 16 else reduce8(rows,method,y=y)).tobytes())

    fp.write(header)
    for layer in layers:  # bottom to top, including hidden layers
        fp.write(bytes(2))  # uncompressed transparency, independent of mask
        plane(np.broadcast_to(np.uint16(65535), (h, w)))
        rgb = layer.pixels()
        for i in range(3):
            fp.write(bytes(2))
            plane(rgb[:, :, i])
        del rgb
        if layer.mask:
            fp.write(bytes(2))
            plane(layer.mask(),'legacy')
    fp.write(tail)
    fp.write(bytes(2))  # composite compression
    for i in range(3):
        plane(composite[:, :, i])
    if fp.tell() != expected:
        raise ValueError('PSD 写入不完整')
