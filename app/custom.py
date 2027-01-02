"""Resident, process-isolated renderers for locally trusted Python operations."""
import atexit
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

from .media import ROOT, PROJECT, CACHE, filehash, safe_id


TRUSTED = ROOT / '.runtime/trusted'
PREVIEW_BYTES = 24 * 1024**2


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

    def render(self, img, params):
        # Reuse a bounded preview mapping. Full-size exports need hundreds
        # of MiB and release their mapping immediately on success or failure.
        if img.nbytes <= PREVIEW_BYTES:
            if self.preview is None or self.preview.size < img.nbytes:
                if self.preview is not None:
                    _release(self.preview)
                    self.preview = None
                self.preview = SharedMemory(create=True, size=img.nbytes)
            shm = self.preview
        else:
            shm = SharedMemory(create=True, size=img.nbytes)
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
    """One request at a time per (photo, script version), bounded across photos."""
    def __init__(self, limit=2, idle=120., timeout=75.):
        self.limit, self.idle, self.timeout = limit, idle, timeout
        self._changed = threading.Condition()
        self._workers = OrderedDict()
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

    def render(self, img, op, document, *, preview_key=None):
        space = op.get('colorSpace','srgb')
        if space not in ('srgb','linear-rec2020'):
            raise ValueError('扩展颜色空间无效')
        dtype = np.float32 if space=='linear-rec2020' else np.uint16
        if img.dtype != dtype or img.ndim != 3 or img.shape[2] != 3 or not img.size:
            raise ValueError('扩展输入必须为 RGB16' if dtype==np.uint16 else '扩展输入必须为线性 RGB Float32')
        key = ((document,space), PROJECT / 'operations' / (safe_id(op['hash']) + '.py'))
        worker = self._acquire(key)
        success = False
        try:
            # Acquire first, even on a hit, to check the operation file. Only
            # an immutable, bounded preview before a downstream slider qualifies.
            if preview_key is not None and getattr(worker,'last_key',None)==preview_key:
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
            return dict(workers=len(self._workers), busy=sum(w.busy for w in self._workers.values()),
                        starts=self._starts, renders=self._renders, timeouts=self._timeouts)

    def close(self):
        with self._changed:
            for key, worker in list(self._workers.items()):
                if worker.busy:
                    worker.proc.kill()
                else:
                    self._workers.pop(key).close()
            self._changed.notify_all()


pool = WorkerPool()
atexit.register(pool.close)
