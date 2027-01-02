"""Shared native process lifecycle and RT's interactive staged processor."""
import atexit
from contextlib import suppress
from functools import lru_cache
from multiprocessing.shared_memory import SharedMemory
import os
from pathlib import Path
import queue
import subprocess
import tempfile
import threading
import time

import numpy as np

from .rt_profile import ROOT, HOME

BUILD = ROOT/'.runtime/rt-build'
WORKER = BUILD/'lf-rt-engine.exe'
CAPACITY=32 << 20  # Must match the native exchange. One frame at a time.
GROUPS={'white':{'White Balance'},'detail':{'Sharpening','Defringing'},
        'shadows':{'Shadows & Highlights'},'vibrance':{'Vibrance'},
        'exposure':{'Exposure','RGB Curves','HSV Equalizer','Vibrance','Black & White'},
        'rgb':{'Directional Pyramid Denoising','Dehaze'}}

@lru_cache(maxsize=4)
def _sections(data):
    # Only compare canonical rt_profile.encode output. RT parses all values.
    sections={}
    for block in (b'\n'+data).split(b'\n[')[1:]:
        name,_,body=block.partition(b']')
        sections[name.decode('utf8')]=body.rstrip(b'\r\n')
    return sections

def event(previous, data):
    if previous is None:return 'all'
    a,b=map(_sections,(previous,data))
    sections={k for k in set(a)|set(b) if a.get(k)!=b.get(k)}
    for key,group in GROUPS.items():
        if sections and sections<=group:return key
    # The higher RT stage also refreshes everything downstream. A quick
    # switch between two controls must not cause another RAW demosaic.
    if sections and sections<=set().union(*GROUPS.values()):
        if 'White Balance' in sections:return 'white'
        if sections&GROUPS['rgb']:return 'rgb'
        if sections&GROUPS['exposure']:return 'exposure'
        return 'shadows'
    return 'all'

def environment(folder):
    return dict(os.environ,RT_SETTINGS=str(folder/'settings'),RT_CACHE=str(folder/'cache'),
                OMP_NUM_THREADS=str(max(1,min(8,(os.cpu_count() or 4)-2))),TEMP=str(folder),TMP=str(folder))

def _pump(pipe,frames):
    try:
        for line in pipe:
            if line.startswith(b'LF_'):frames.put(line)
    finally:
        frames.put(None)

class Engine:
    """A private RT process and exchange, independently owned by each pipeline."""
    def __init__(self):
        self.lock=threading.RLock()
        self.proc=self.key=self.temp=self.shared=None
        self.starts=0
        self.idle=None
        self.deadline=0

    def connect(self,src,raw,key,*args):
        if self.key==key and self.proc is not None and self.proc.poll() is None:
            return False
        self.close()
        self.temp=tempfile.TemporaryDirectory(dir=BUILD,prefix='engine-',ignore_cleanup_errors=True)
        self.dir=Path(self.temp.name)
        env=environment(self.dir)
        if '--develop' in args:env['OMP_WAIT_POLICY']='PASSIVE'
        env['PATH']=os.pathsep.join((str(BUILD/'ucrt64/bin'),'C:/msys64/ucrt64/bin',env['PATH']))
        self.results=queue.Queue()
        self.shared=SharedMemory(create=True,size=CAPACITY)
        self.proc=subprocess.Popen([WORKER,*args],cwd=self.dir,env=env,stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        threading.Thread(target=_pump,args=(self.proc.stdout,self.results),daemon=True).start()
        self.proc.stdin.write(f'{HOME}\n{src}\n{int(raw)} {self.shared.name}\n'.encode())
        self.key=key
        self.starts+=1
        return True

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
                with suppress(OSError):p.stdin.close()
                with suppress(OSError):p.stdout.close()
            self.key=None
            if self.shared:
                self.shared.close()
                self.shared.unlink()
                self.shared=None
            if self.temp:self.temp.cleanup()
            self.temp=None

class Staged(Engine):
    def __init__(self):
        super().__init__()
        self.prev=self.image=self.scale=self.action=None
        self.white_dirty=False
        self.hits=self.frames=self.retry=0
        self.error=self.ms=None

    def available(self):
        return WORKER.is_file() and self.retry<=time.monotonic()

    def close(self):
        with self.lock:
            super().close()
            self.prev=self.image=self.scale=None
            self.white_dirty=False

    def run(self,src,raw,key,scale,data,*,moving=False):
        with self.lock:
            start=time.perf_counter()
            try:
                if not 0<len(data)<=1<<20 or b'\0' in data:raise ValueError('PP3 无效')
                cold=self.connect(src,raw,key)
                if not cold and data==self.prev and self.scale==scale and (moving or not self.white_dirty):
                    self.hits+=1
                    self.deadline=time.monotonic()+120
                    return self.image
                self.action='rgb' if data==self.prev else event(self.prev,data)
                # RT's opposed highlight reconstruction depends on white balance.
                # Keep its previous demosaic during motion. On settle explicitly
                # request WB, even if the last pointer value equals this recipe.
                if self.action=='all':
                    self.white_dirty=False
                elif moving and self.action=='white':
                    self.white_dirty=True
                    self.action='rgb'
                elif self.white_dirty and not moving:
                    self.action='white'
                    self.white_dirty=False
                self.shared.buf[:len(data)+1]=data+b'\0'
                self.proc.stdin.write(f'{self.action} {scale} {len(data)}\n'.encode())
                self.proc.stdin.flush()
                packet=self.results.get(timeout=80)
                if not packet:raise ValueError('RT 预览进程退出 '+str(self.proc.wait(timeout=2)))
                _,w,h=packet.split()
                w,h=int(w),int(h)
                if min(w,h)<1 or w*h*3>CAPACITY:raise ValueError('RT 预览尺寸无效')
                # The next request can arrive while this frame is composited.
                image=np.ndarray((h,w,3),np.uint8,buffer=self.shared.buf).copy()
                image.flags.writeable=False
                self.image=image
                self.scale=scale
                self.prev=data
                self.frames+=1
                self.deadline=time.monotonic()+120
                self._schedule()
                self.error=None
                self.ms=round((time.perf_counter()-start)*1000,2)
                return image
            except (OSError,ValueError,queue.Empty,subprocess.TimeoutExpired) as exc:
                self.error=str(exc)[:220] or 'RT preview timeout'
                self.retry=time.monotonic()+60
                self.close()
                raise RuntimeError(self.error) from exc

    def status(self):
        return dict(installed=WORKER.is_file(),active=self.proc is not None and self.proc.poll() is None,
                    frames=self.frames,lastMs=self.ms,error=self.error,transport='shared-memory',
                    starts=self.starts,cacheHits=self.hits,scale=self.scale,update=self.action)

staged=Staged()
atexit.register(staged.close)
