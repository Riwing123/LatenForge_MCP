"""One RT staged processor per active photo. Display drafts never enter history."""
import atexit
import os
from pathlib import Path
import queue
import subprocess
import tempfile
import threading
import time

import numpy as np

from .rt_profile import ROOT, HOME, parse

BUILD = ROOT/'.runtime/rt-build'
WORKER = BUILD/'lf-rt-worker.exe'
GROUPS={'exposure':{'Exposure'}, 'white':{'White Balance'},
        'shadows':{'Shadows & Highlights'}, 'vibrance':{'Vibrance'}}
def event(previous, data):
    if previous is None:return 'all'
    a,b=map(parse,(previous,data))
    sections={k for k in set(a)|set(b) if dict(a[k] if k in a else {})!=dict(b[k] if k in b else {})}
    return next((key for key, group in GROUPS.items() if sections==group),'all')

def environment(folder):
    return dict(os.environ,RT_SETTINGS=str(folder/'settings'),RT_CACHE=str(folder/'cache'),
                OMP_NUM_THREADS=str(max(1,min(8,(os.cpu_count() or 4)-2))),TEMP=str(folder),TMP=str(folder))

def _pump(pipe,frames):
    try:
        for line in pipe:
            if line.startswith(b'LF_FRAME '):frames.put(line)
    finally:
        frames.put(None)

class Staged:
    def __init__(self):
        self.lock=threading.RLock()
        self.proc=self.key=self.temp=self.prev=None
        self.error=None
        self.frames=0
        self.ms=None
        self.retry=0
        self.idle=None
        self.deadline=0

    def available(self):
        return WORKER.is_file() and self.retry<=time.monotonic()

    def _release_idle(self):
        with self.lock:
            if self.idle is not threading.current_thread():return
            self.idle=None
            if time.monotonic()>=self.deadline:self.close()
            else:self._schedule()

    def _schedule(self):
        if not self.idle:
            self.idle=threading.Timer(max(1,self.deadline-time.monotonic()),self._release_idle)
            self.idle.daemon=True
            self.idle.start()

    def close(self):
        with self.lock:
            if self.idle:self.idle.cancel()
            self.idle=None
            if self.proc is not None:
                p,self.proc=self.proc,None
                if p.poll() is None:
                    try:
                        p.stdin.write(b'close\n')
                        p.stdin.flush()
                        p.wait(timeout=2)
                    except (OSError,subprocess.TimeoutExpired):
                        p.kill()
                        p.wait()
                p.stdin.close()
                p.stdout.close()
            self.key=self.prev=None
            if self.temp:self.temp.cleanup()
            self.temp=None

    def run(self,src,raw,key,scale,data):
        with self.lock:
            start=time.perf_counter()
            try:
                if self.key!=(key,scale):
                    self.close()
                    self.temp=tempfile.TemporaryDirectory(dir=BUILD,prefix='view-',ignore_cleanup_errors=True)
                    self.dir=Path(self.temp.name)
                    env=environment(self.dir)
                    env['PATH']=os.pathsep.join((str(BUILD/'ucrt64/bin'),'C:/msys64/ucrt64/bin',env['PATH']))
                    self.results=queue.Queue()
                    self.proc=subprocess.Popen([WORKER],cwd=self.dir,env=env,stdin=subprocess.PIPE,
                        stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
                        creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
                    threading.Thread(target=_pump,args=(self.proc.stdout,self.results),daemon=True).start()
                    self.proc.stdin.write(f'{HOME}\n{src}\n{int(raw)} {scale}\n'.encode())
                    self.key=(key,scale)
                (self.dir/'frame.pp3').write_bytes(data)
                self.proc.stdin.write((event(self.prev,data)+'\n').encode())
                self.proc.stdin.flush()
                packet=self.results.get(timeout=80)
                if not packet:raise ValueError('RT 预览进程退出 '+str(self.proc.poll()))
                _,w,h=packet.split()
                image=np.fromfile(self.dir/'preview.rgb',np.uint8).reshape(int(h),int(w),3)
                self.prev=data
                self.frames+=1
                self.deadline=time.monotonic()+120
                self._schedule()
                self.error=None
                self.ms=round((time.perf_counter()-start)*1000,2)
                return image
            except (OSError,ValueError,queue.Empty) as exc:
                self.error=str(exc)[:220] or 'RT preview timeout'
                self.retry=time.monotonic()+60
                self.close()
                raise RuntimeError(self.error) from exc

    def status(self):
        return dict(installed=WORKER.is_file(),active=self.proc is not None and self.proc.poll() is None,
                    frames=self.frames,lastMs=self.ms,error=self.error)

staged=Staged()
atexit.register(staged.close)
