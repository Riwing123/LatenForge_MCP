"""Resident, process-isolated renderers for locally trusted Python operations."""
import atexit
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import threading
from collections import OrderedDict
from multiprocessing.shared_memory import SharedMemory
from time import monotonic

import numpy as np
import cv2 as cv

from .media import ROOT, PROJECT, CACHE, filehash, safe_id


TRUSTED = ROOT / '.runtime/trusted'
PREVIEW_BYTES = 24 * 1024**2
# One immutable full result across the whole pool. A 42 MP RGB16 frame
# fits. Larger images still work without retaining the frame.
INSPECTION_BYTES = 256 * 1024**2


def preview_layout(layout):
    if not isinstance(layout,dict) or set(layout)-{'halo','thumbnail'}:
        raise ValueError('原生预览只接受 halo 与 thumbnail')
    pad,thumb = layout.get('halo',0),layout.get('thumbnail')
    if type(pad)!=int or not 0<=pad<=128:
        raise ValueError('图块外扩范围为 0 至 128 像素')
    if thumb is not None and (not isinstance(thumb,list) or len(thumb)!=2 or
                              not all(type(v)==int and 1<=v<=1024 for v in thumb)):
        raise ValueError('全局缩略图需要宽、高，各为 1 至 1024 像素')
    return pad,thumb


def native_profile(op):
    """Only a local SDK registration can supply companion code. Never look
    in an imported project for an accelerator path or for its trust record."""
    if not op:return None
    if 'nativePreview' in op:return op['nativePreview'],None
    try:
        folder = TRUSTED/'native'
        entry = json.loads((folder/(safe_id(op['hash'])+'.json')).read_text(encoding='utf8'))
        script = folder/(safe_id(entry.pop('digest'))+'.py')
        preview_layout(entry)
        if filehash(script)==script.stem:return entry,str(script)
    except (KeyError,ValueError,AttributeError,TypeError,OSError):
        pass
    return None


def _start(script, scratch):
    python = sys.executable
    env = None
    if os.name == 'nt' and python != sys._base_executable:
        # As in multiprocessing.spawn, bypass the venv redirector so kill()
        # targets the actual interpreter, including during a stuck import.
        env = dict(os.environ, __PYVENV_LAUNCHER__=python)
        python = sys._base_executable
    return subprocess.Popen(
        [python, '-I', '-B', str(ROOT / 'scripts/worker.py'), str(script)],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        cwd=scratch, env=env, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))


def _release(shm):
    shm.close()
    shm.unlink()


class _Worker:
    def __init__(self, script):
        self.scratch = tempfile.TemporaryDirectory(dir=CACHE, ignore_cleanup_errors=True)
        try:
            self.proc = _start(script, self.scratch.name)
        except BaseException:
            self.scratch.cleanup()
            raise
        self.preview = None
        self.native_stats = self.thumb = self.thumb_key = None
        self.native_failed = False
        self.profile = None
        self.resident = None
        self.busy = self.expired = False
        self.deadline = 0.

    def close(self):
        try:
            self.proc.stdin.close()
        except OSError:
            pass
        try:
            self.proc.wait(timeout=.5)
        except subprocess.TimeoutExpired:
            self.proc.kill()
            self.proc.wait()
        self.proc.stdout.close()
        if self.preview is not None:
            _release(self.preview)
            self.preview = None
        self.scratch.cleanup()

    def _request(self, request):
        try:
            self.proc.stdin.write(json.dumps(request).encode('ascii') + b'\n')
            self.proc.stdin.flush()
            line = self.proc.stdout.readline(8192)
            if not line or not line.endswith(b'\n'):
                raise ValueError('扩展进程异常退出或响应无效')
            reply = json.loads(line)
        except (OSError, json.JSONDecodeError) as error:
            raise ValueError('扩展进程通信失败') from error
        if not isinstance(reply, dict) or reply.get('ok') is not True:
            reason = reply.get('error') if isinstance(reply, dict) else None
            raise ValueError('扩展运行失败 ' + str(reason or '响应无效')[:350])
        return reply

    def native(self, frame, op, inspection, profile, tile_source):
        layout,program = profile
        pad,small = preview_layout(layout)
        if tile_source:
            w,h,read = tile_source
            dtype = np.dtype('float32' if op.get('colorSpace')=='linear-rec2020' else 'uint16')
        else:
            h,w = frame.shape[:2]
            dtype = frame.dtype
        if inspection is not None:
            identity,(ys,xs) = inspection
            x,y,tw,th = xs.start,ys.start,xs.stop-xs.start,ys.stop-ys.start
        else:
            frame = np.ascontiguousarray(frame)
            # Drafts may include different WB, motion, masks or LUTs with
            # exactly the same revision. Match their actual input pixels.
            identity = hashlib.sha256(memoryview(frame).cast('B')).hexdigest()
            x,y,tw,th = 0,0,w,h
        key = (identity,w,h,pad,tuple(small or ()))
        step = 384 if inspection else min(640,max(w,h))
        ox,oy = max(0,x//step*step-pad),max(0,y//step*step-pad)
        ex,ey = min(w,((x+tw+step-1)//step)*step+pad),min(h,((y+th+step-1)//step)*step+pad)
        token = (key,program,step,ox,oy,ex,ey)
        # If all the same tiles are resident, send controls only. The shared
        # buffer is then exclusively for the response, with no source pixels.
        reuse = self.resident==token
        block = thumb = None
        if not reuse:
            if small and self.thumb_key!=key:
                full = frame() if tile_source else frame
                self.thumb = cv.resize(full,tuple(small),interpolation=cv.INTER_AREA)
                self.thumb_key = key
            thumb = self.thumb if small else None
            roi = np.s_[oy:ey,ox:ex]
            block = read(roi) if tile_source else frame[roi]
            if block.dtype!=dtype or block.shape!=(ey-oy,ex-ox,3):
                raise ValueError('预览底图尺寸或精度错误')
        job = dict(key=json.dumps(key),program=program,origin=[ox,oy],size=[w,h],rect=[x,y,tw,th],step=step,
                   halo=pad,reuse=reuse,thumbnail=thumb.shape if thumb is not None else None)
        size = tw*th*3*dtype.itemsize if reuse else block.nbytes+(thumb.nbytes if thumb is not None else 0)
        shm = self._buffer(size)
        transient = shm is not self.preview
        try:
            if block is not None:
                np.ndarray(block.shape,dtype,buffer=shm.buf)[:] = block
            if thumb is not None:
                np.ndarray(thumb.shape,dtype,buffer=shm.buf,offset=block.nbytes)[:] = thumb
            reply = self._request(dict(memory=shm.name,shape=block.shape if not reuse else None,dtype=dtype.name,
                                       params=op['params'],native=job))
            self.resident = None
            if 'fallback' in reply:
                if reuse:
                    # A device failure can invalidate previously retained
                    # features. Retry once with input for the CPU backend.
                    return self.native(frame,op,inspection,profile,tile_source)
                self.native_failed = True
                self.native_stats = dict(backend='Python',fallback=reply['fallback'])
                return None
            self.native_stats = reply['native']
            if self.native_stats.get('resident'):self.resident=token
            return np.ndarray((th,tw,3),dtype=dtype,buffer=shm.buf).copy()
        finally:
            if transient:_release(shm)

    def _buffer(self, size):
        # Reuse a bounded preview mapping. Full-size exports need hundreds
        # of MiB and release their mapping immediately on success or failure.
        if size <= PREVIEW_BYTES:
            if self.preview is None or self.preview.size < size:
                if self.preview is not None:
                    _release(self.preview)
                    self.preview = None
                self.preview = SharedMemory(create=True, size=size)
            return self.preview
        return SharedMemory(create=True, size=size)

    def render(self, img, params):
        shm = self._buffer(img.nbytes)
        try:
            frame = np.ndarray(img.shape, dtype=img.dtype, buffer=shm.buf)
            frame[:] = img
            self._request(dict(memory=shm.name, shape=img.shape, dtype=img.dtype.name, params=params))
            # The next request can overwrite the mapping as soon as the slot is free.
            return frame.copy()
        finally:
            if shm is not self.preview:
                _release(shm)


class WorkerPool:
    """Serial per photo, script and lane, with one shared process limit."""
    def __init__(self, limit=2, idle=120., timeout=75.):
        self.limit, self.idle, self.timeout = limit, idle, timeout
        self._changed = threading.Condition()
        self._workers = OrderedDict()
        self._inspection = None
        self._watching = False
        self._starts = self._renders = self._timeouts = 0

    def _watch(self):
        # A single watchdog covers both blocked pipe I/O and idle eviction.
        with self._changed:
            while self._workers:
                key, worker = min(self._workers.items(), key=lambda item: item[1].deadline)
                wait = worker.deadline - monotonic()
                if wait > 0:
                    self._changed.wait(min(wait, self.timeout))
                elif worker.busy:
                    worker.expired = True
                    worker.deadline = float('inf')
                    self._timeouts += 1
                    worker.proc.kill()
                else:
                    self._workers.pop(key).close()
            self._watching = False

    def _acquire(self, key):
        _, script = key
        with self._changed:
            while True:
                worker = self._workers.get(key)
                if worker is not None:
                    if not worker.busy:
                        break
                elif len(self._workers) < self.limit or any(not w.busy for w in self._workers.values()):
                    break
                self._changed.wait()

            # Check again after queuing, including on every cache hit.
            try:
                if not script.is_file() or filehash(script) != script.stem:
                    raise ValueError('算法版本缺失或有变化')
                if not (TRUSTED / script.stem).is_file():
                    raise ValueError('需由本机 CLI 显式信任此算法')
            except (ValueError, OSError):
                if worker:
                    self._workers.pop(key).close()
                self._changed.notify_all()
                raise
            if worker and worker.proc.poll() is not None:
                self._workers.pop(key).close()
                worker = None
            if worker is None:
                if len(self._workers) >= self.limit:
                    oldest = next(k for k, w in self._workers.items() if not w.busy)
                    self._workers.pop(oldest).close()
                worker = self._workers[key] = _Worker(script)
                self._starts += 1
            worker.busy = True
            worker.deadline = monotonic() + self.timeout
            if not self._watching:
                self._watching = True
                threading.Thread(target=self._watch, name='PhotoCore-custom', daemon=True).start()
            self._changed.notify_all()
            return worker

    def render(self, img, op, document, *, preview_key=None, interactive=False, native=False,
               inspection=None, tile_source=None):
        space = op.get('colorSpace','srgb')
        if space not in ('srgb','linear-rec2020'):
            raise ValueError('扩展颜色空间无效')
        dtype = np.float32 if space=='linear-rec2020' else np.uint16
        def validate(frame):
            if frame.dtype != dtype or frame.ndim != 3 or frame.shape[2] != 3 or not frame.size:
                raise ValueError('扩展输入必须为 RGB16' if dtype==np.uint16 else '扩展输入必须为线性 RGB Float32')
        if inspection is None:
            validate(img)
        # Don't queue pointer motion behind a full-frame render or a 1:1
        # inspection. Both lanes still recheck trust on every request.
        key = ((document,space,interactive), PROJECT / 'operations' / (safe_id(op['hash']) + '.py'))
        worker = self._acquire(key)
        success = False
        try:
            # Acquire first, even on a hit, to check the operation file. Only
            # an immutable, bounded preview before a downstream slider qualifies.
            profile = native_profile(op) if native or inspection is not None else None
            if profile and profile!=worker.profile:
                worker.profile, worker.native_failed = profile, False
            if profile and not worker.native_failed:
                if tile_source:
                    frame=img
                else:
                    frame = img() if inspection is not None else img
                    validate(frame)
                result = worker.native(frame,op,inspection,profile,tile_source)
                if result is not None:
                    success = True
                    return result
            if inspection is not None:
                # img is a lazy source here. On a pan we can skip the full ICC
                # conversion, shared memory, and algorithm, not just the latter.
                master, roi = inspection
                token = (key, master, tuple(sorted(op['params'].items())))
                # The worker may idle out while the user looks at detail.
                # Retain one frame across restarts, still validated above.
                with self._changed:
                    entry = self._inspection
                    if entry is not None and entry[0] != token:
                        self._inspection = entry = None
                if entry is None:
                    frame = img()
                    validate(frame)
                    output = worker.render(frame, op['params'])
                    if output.nbytes <= INSPECTION_BYTES:
                        with self._changed:
                            self._inspection = (token, output)
                else:
                    output = entry[1]
                result = output[roi].copy()
            elif preview_key is not None and getattr(worker,'last_key',None)==preview_key:
                result = worker.last_preview.copy()
            else:
                result = worker.render(img, op['params'])
                if preview_key is not None:
                    worker.last_preview = result.copy()
                    worker.last_key = preview_key
            success = True
        finally:
            with self._changed:
                worker.busy = False
                if success and not worker.expired:
                    self._renders += 1
                    worker.deadline = monotonic() + self.idle
                    self._workers.move_to_end(key)
                else:
                    self._workers.pop(key).close()
                self._changed.notify_all()
                if worker.expired:
                    raise ValueError(f'扩展运行超时（{self.timeout:g} 秒）')
        return result

    def status(self):
        with self._changed:
            out = dict(workers=len(self._workers), busy=sum(w.busy for w in self._workers.values()),
                       starts=self._starts, renders=self._renders, timeouts=self._timeouts)
            stats = [dict(worker.native_stats,interactive=key[0][2]) for key,worker in self._workers.items()
                     if worker.native_stats]
            if stats:out['native']=stats
            return out

    def close(self):
        with self._changed:
            self._inspection = None
            for key, worker in list(self._workers.items()):
                if worker.busy:
                    worker.proc.kill()
                else:
                    self._workers.pop(key).close()
            self._changed.notify_all()


pool = WorkerPool()
atexit.register(pool.close)
