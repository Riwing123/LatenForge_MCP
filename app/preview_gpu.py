"""OpenCL acceleration for display drafts only. The host owns the queue lock."""
import hashlib
import time
import numpy as np
from . import icc


def tables():
    # Evaluate the two built-in matrix/TRC profiles with the same CMM as
    # export. No hard-coded transfer function or alternate camera profile.
    ramp = np.arange(65536, dtype=np.uint16)
    primaries = np.eye(3, dtype=np.uint16)[:, None, :] * ramp[None, :, None]
    decoded = icc.convert(primaries, 'srgb', 'linear-rec2020', np.float32)
    matrix = decoded[:, -1].copy()
    if np.any(decoded[:, 0]) or not np.isfinite(matrix).all():
        raise ValueError('Unsupported preview profiles')
    inverse = np.ascontiguousarray(np.linalg.inv(matrix), np.float32)
    gray = (ramp.astype(np.float32) / 65535)[None, :, None] * matrix.sum(axis=0)
    curves = icc.convert(gray, 'linear-rec2020', 'srgb')
    return decoded, inverse, curves


class Preview:
    def __init__(self, renderer, root):
        self.device = renderer
        cl = renderer.cl
        code = (root/'native/preview.cl').read_text(encoding='utf8')
        program = cl.Program(renderer.ctx, code).build(options=['-cl-std=CL1.2'],
                                                        cache_dir=str(root/'.runtime/cl-cache'))
        self.decode = cl.Kernel(program, 'toWorking')
        self.encode = cl.Kernel(program, 'toDisplay')
        self.blend = cl.Kernel(program, 'blendLayer')
        self.primaries, self.inverse, self.curves = map(renderer.read, tables())
        self.buffers = {}

    def buffer(self, name, size):
        d = self.device
        buf = self.buffers.get(name)
        if buf is None or buf.size < size:
            buf = self.buffers[name] = d.cl.Buffer(d.ctx, d.cl.mem_flags.READ_WRITE, size)
        return buf

    def composite(self, src, layers, status):
        """Stage the base once. Keep ordinary masks and textures on the device."""
        if src.dtype != np.uint16 or not src.flags.c_contiguous or src.shape[-1] != 3:
            return None
        h, w, _ = src.shape
        if not 0 < w*h <= 1280**2:
            return None
        d = self.device
        start = time.perf_counter()
        rgb = self.buffer('rgb16', src.nbytes)
        count = 0
        for over, mask, opacity, mode in layers(d.resident):
            if over.size not in (6, src.nbytes) or mask.size != 2*w*h:
                return None
            if not count:
                upload = d.cl.enqueue_copy(d.queue, rgb, src, is_blocking=False)
            self.blend(d.queue, (w*h,), None, rgb, over, mask, np.float32(opacity),
                       np.int32(mode), np.int32(over.size == 6))
            count += 1
        if not count:
            return src
        # On failure the caller can replay the original stack on the CPU.
        out = np.empty_like(src)
        d.cl.enqueue_copy(d.queue, out, rgb, is_blocking=True)
        status.update(previewLayers=status.get('previewLayers', 0)+count,
                      previewLayerMs=round((time.perf_counter()-start)*1000, 2))
        return out

    def convert(self, src, status, local=None, key=None):
        d = self.device
        cl, queue = d.cl, d.queue
        h, w, channels = src.shape
        if channels != 3 or not 0 < w*h <= 1280**2 or not src.flags.c_contiguous:
            return None
        start = time.perf_counter()
        size = (w*h,)
        rgb = self.buffer('rgb16', src.size * 2)
        if src.dtype == np.uint16:
            linear = self.buffer('linear', src.size * 4)
            upload = cl.enqueue_copy(queue, rgb, src, is_blocking=False)
            self.decode(queue, size, None, rgb, self.primaries, linear)
            result, out = linear, np.empty(src.shape, np.float32)
        elif src.dtype == np.float32:
            if key is not None:
                linear = d.resident(('preview', key, w, h), src)
            else:
                linear = self.buffer('linear', src.nbytes)
                upload = cl.enqueue_copy(queue, linear, src, is_blocking=False)
            if local is not None:
                # The existing LF kernel works directly on the resident linear
                # frame. Only the final display values cross back to the host.
                mask, ev, sat = local
                if mask.shape != (h,w) or mask.dtype != np.uint16 or not mask.flags.c_contiguous:
                    return None
                matte = d.resident(('preview-mask', hashlib.sha256(mask).digest()), mask)
                adjusted = self.buffer('adjusted', src.nbytes)
                zero = np.int32(0)
                d.render(queue, (w,h), None, linear, np.int32(w), np.int32(h), zero, zero, np.int32(w),
                         np.float32(2.**ev-1.), np.float32(sat*.01), None, zero, zero, zero, None,
                         None, zero, zero, zero, zero, matte, adjusted)
                linear = adjusted
                status['previewLocal'] = status.get('previewLocal',0)+1
            self.encode(queue, size, None, linear, self.inverse, self.curves, rgb)
            result, out = rgb, np.empty(src.shape, np.uint16)
        else:
            return None
        cl.enqueue_copy(queue, out, result, is_blocking=True)
        status.update(previewMs=round((time.perf_counter()-start)*1000,2),
                      previewFrames=status.get('previewFrames',0)+1,
                      previewMiB=round(sum(b.size for b in self.buffers.values())/1024**2,1))
        return out
