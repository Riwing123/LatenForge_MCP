"""Full-resolution rtengine jobs. Independent of the interactive preview lock."""
import atexit
from concurrent.futures import CancelledError
import queue
from time import monotonic, perf_counter

import numpy as np

from . import icc, rt_profile as pp
from .rt_preview import Engine, CAPACITY


class Quality(Engine):
    def __init__(self):
        super().__init__()
        self.completed = self.cancelled = 0
        self.last = {}

    def status(self):
        p = self.proc
        return dict(transport='shared-memory', active=p is not None and p.poll() is None,
                    starts=self.starts, jobs=self.completed, cancelled=self.cancelled, **self.last)

    def run(self, src, raw, key, profile, shape, stop=None):
        if not 0 < len(profile) <= 1 << 20 or b'\0' in profile:
            raise ValueError('PP3 无效')
        with self.lock:
            try:
                start = perf_counter()
                cold = self.connect(src, raw, key, '--develop')
                self.shared.buf[:len(profile)+1] = profile + b'\0'
                self._send(len(profile))
                result = self._read(shape, stop, start, cold)
                self.completed += 1
                self.deadline = monotonic()+120
                self._schedule()
                return result
            except BaseException as exc:
                # An interrupted producer may still own either slot. Never
                # deliver a partial image or its messages to the next job.
                if isinstance(exc, CancelledError):
                    self.cancelled += 1
                if self.proc is not None and self.proc.poll() is None:
                    self.proc.kill()
                self.close()
                if isinstance(exc, OSError):
                    raise ValueError('rtengine 通信失败，请检查原生引擎的安装') from exc
                raise

    def _send(self, value):
        self.proc.stdin.write(f'{value}\n'.encode())
        self.proc.stdin.flush()

    def _read(self, shape, stop, start, cold):
        def receive(tag):
            while True:
                if stop is not None and stop.is_set():
                    raise CancelledError()
                if perf_counter()-start > 240:
                    raise ValueError('rtengine 显影超时')
                try:
                    line = self.results.get(timeout=.08 if stop is not None else 1)
                except queue.Empty:
                    continue
                if not line:
                    raise ValueError(f'rtengine 显影进程退出 ({self.proc.poll()})')
                kind, *values = line.split()
                if kind != tag:
                    raise ValueError('rtengine 显影帧顺序无效')
                return values

        width, height, icc_len, pp_len, load, process = receive(b'LF_RESULT')
        ready = perf_counter()
        w,h,n,k = map(int,(width,height,icc_len,pp_len))
        if min(w,h)<1 or w*h>130000000 or (shape[0] and shape!=(h,w)):
            raise ValueError('RT 输出尺寸已变化，请检查方向和构图')
        if not 132<=n<=icc.MAX_ICC or not 0<k<=1<<20:
            raise ValueError('RT 配方或 ICC 长度无效')
        profile = bytes(self.shared.buf[:n])
        full = bytes(self.shared.buf[n:n+k]).replace(b'\r\n',b'\n').replace(b'\n',b'\r\n')
        if pp.parse(full).get('Version','AppVersion',fallback='') != pp.VERSION:
            raise ValueError('RawTherapee 版本与工程不匹配')
        if icc.model(profile) != 'RGB':
            raise ValueError('显影输出 ICC 异常')
        name = icc.description(profile)
        slot = CAPACITY//2
        rows = slot//(w*12)
        if not rows:
            raise ValueError('显影行宽超出共享内存上限')
        wide = np.empty((h,w,3),np.float32)
        self._send(-1)
        convert = 0.
        for i,y in enumerate(range(0,h,rows)):
            j,count = map(int,receive(b'LF_ROWS'))
            if j!=i or count!=min(rows,h-y):
                raise ValueError('显影行数据不完整')
            block = np.ndarray((count,w,3),np.float32,buffer=self.shared.buf,offset=(i%2)*slot)
            now = perf_counter()
            if not icc.finite(block):
                raise ValueError('显影像素无效')
            icc.convert(block,profile,'linear-rec2020',np.float32,out=wide[y:y+count])
            convert += perf_counter()-now
            del block
            self._send(i)
        receive(b'LF_DONE')
        self.last = dict(cold=cold, loadMs=float(load), processMs=float(process),
                         readyMs=round((ready-start)*1000,2), iccMs=round(convert*1000,2),
                         transferAndColorMs=round((perf_counter()-ready)*1000,2))
        return wide,full,name


quality = Quality()
atexit.register(quality.close)
