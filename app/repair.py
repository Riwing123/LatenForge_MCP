"""Neighbour-based repair in small document windows, with no external image input."""
from . import masks
from .media import cv, np


def _union(a, b):
    return min(a[0],b[0]), min(a[1],b[1]), max(a[2],b[2]), max(a[3],b[3])


def windows(mask, meta, w, h):
    """Group overlapping strokes and their donor pixels. Distant spots stay independent."""
    boxes = []
    for stroke in mask['strokes']:
        left,top,right,bottom = masks._stroke(stroke,w/meta['w'],h/meta['h'])[0]
        # The antialiased stroke needs clean neighbours for the radius-3 stencil.
        region = max(0,left-6), max(0,top-6), min(w,right+6), min(h,bottom+6)
        i = 0
        while i < len(boxes):
            if masks._overlap(region,boxes[i]):
                region = _union(region,boxes.pop(i))
                i = 0
            else:
                i += 1
        boxes.append(region)
    return boxes


def check(layer, meta):
    m = layer.mask
    if layer.rgb or m.asset or m.invert or m.feather or not 1 <= len(m.strokes) <= 64:
        raise ValueError('局部修复需使用 1 至 64 个独立点或短笔触')
    w,h = meta['w'],meta['h']
    for s in m.strokes:
        if (s.kind != 'brush' or s.mode != 'add' or not s.opacity or s.path
                or not 1 <= s.radius <= 96 or not 1 <= len(s.points) <= 512
                or any(not (0 <= x < w and 0 <= y < h) for x,y in s.points)):
            raise ValueError('修复笔触必须在画布内，半径为 1 至 96 像素，每笔最多 512 点')
    mask = m.model_dump()
    boxes = windows(mask, meta, w, h)
    if sum((r-l)*(b-t) for l,t,r,b in boxes) > 4_000_000:
        raise ValueError('局部修复范围过大，请分段处理')
    if (0,0,w,h) in boxes and masks.alpha(mask,meta,w,h).all():
        raise ValueError('请为局部修复保留周边取样像素')


def expand(rect, layers, meta):
    """Include donor pixels from lower layers when rendering a 1:1 crop."""
    x,y,w,h = rect
    area = x,y,x+w,y+h
    for layer in reversed(layers):
        if layer.get('heal') and layer['enabled'] and layer['opacity']:
            for box in windows(layer['mask'], meta, meta['w'], meta['h']):
                if masks._overlap(box,area):
                    area = _union(area,box)
    l,t,r,b = area
    return l,t,r-l,b-t


def apply(img, layer, meta, w, h, bounds, blend=None):
    """Paint onto the underlying composite. PSD supplies mask and opacity separately."""
    x,y,tw,th = bounds
    for l,t,r,b in windows(layer['mask'], meta, w, h):
        if l < x or t < y or r > x+tw or b > y+th:
            continue  # Outside the requested pixels and any downstream sampling.
        coverage = masks.alpha(layer['mask'],meta,w,h,(l,t,r-l,b-t))
        holes = (coverage > 0).astype('uint8')
        if not holes.any() or holes.all():
            continue  # A tiny thumbnail may have no donor pixels.
        target = img[t-y:b-y,l-x:r-x]
        # OpenCV accepts uint16 only in single-channel mode. Avoid an 8-bit round trip.
        filled = cv.merge([cv.inpaint(ch,holes,3,cv.INPAINT_NS) for ch in cv.split(target)])
        if blend is None:
            target[:] = filled
        else:
            buf = target.copy()
            blend(buf,filled,coverage,layer['opacity'],layer['mode'])
            target[:] = buf
