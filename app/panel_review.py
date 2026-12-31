"""Small local checks for custom controls. Layout generation never waits for them."""
import asyncio
import threading
import time
from collections import OrderedDict
from concurrent.futures import Future
from copy import deepcopy

import numpy as np

from .state import parse_panel

_lock=threading.Lock()
_reports=OrderedDict()
_pending={}
_tasks=set()
EDGE=256
MAX_FRAMES=6

def key(d):
    return d['meta']['id'],d['visual'],d['schema']

def cached(d):
    with _lock:return _reports.get(key(d))

def hard_corner(base,trial):
    """Look for *new* sustained, intersecting axis-aligned edges in the delta.
    Ignore pre-existing contours, short runs and isolated image detail.
    """
    h,w=base.shape[:2]
    if min(h,w)<32:return False
    a=base.astype(np.float32)/257.
    delta=trial.astype(np.float32)/257.-a
    def runs(axis,length):
        jump=np.max(np.abs(np.diff(delta,axis=axis)),axis=2)>10
        flat=np.max(np.abs(np.diff(a,axis=axis)),axis=2)<8
        lines=(jump&flat) if axis==0 else (jump&flat).T
        count=np.pad(lines.cumsum(axis=1),((0,0),(1,0)))
        return np.argwhere(count[:,length:]-count[:,:-length]>=length*.85)
    nx,ny=max(8,w//12),max(8,h//12)
    horizontal=runs(0,nx)
    if not len(horizontal):return False
    vertical=runs(1,ny)
    if not len(vertical):return False
    # Mark the long vertical runs and look near each horizontal run.
    hits=np.zeros((h,w),np.uint8)
    for x,y in vertical:hits[max(0,y-2):y+ny+3,x]=1
    return any(hits[y,max(0,x-2):x+nx+3].any() for y,x in horizontal)

def inspect(d):
    from .pixels import render,keys
    s=d['state']
    neutral={k:0 for k in keys[:9]}
    count=0
    flags=[]
    suggest=False
    def frame(tone,stage=None,params=None):
        nonlocal count
        trial=deepcopy(s)
        trial['tone'].update(tone)
        if stage:trial['custom']['toneStage']=stage
        if params:trial['custom']['params'].update(params)
        count+=1
        return render({**d,'state':trial},EDGE)
    def available():
        return count<MAX_FRAMES and time.monotonic()-start<.65
    try:
        base=frame(neutral)
        # The first proxy read and worker startup can be cold. Budget only
        # subsequent probes, with the worker's own timeout on each frame.
        start=time.monotonic()
        if s['custom'].get('toneStage','before')=='before':
            current={k:s['tone'][k] for k in neutral if s['tone'][k]}
            tests=[current] if current else []
            tests.extend([{'ev':.35,'temp':18,'contrast':12},{'ev':-.35,'temp':-18,'contrast':12}])
            for change in tests:
                if not available():break
                tone={**neutral,**change}
                if hard_corner(base,frame(tone)):
                    flags.append([f'tone.{k}' for k in change])
                    if available():suggest=not hard_corner(base,frame(tone,'after'))
                    break
        # Probe only declared sliders, never guess a custom parameter range.
        for block in parse_panel(s['panel'],s['custom'],s.get('warp')):
            bind=block.get('bind','')
            if not available():break
            if not bind.startswith('custom.') or block['type'] not in ('Slider','Portrait'):continue
            lo,hi,step=block['min'],block['max'],block['step']
            value=s['custom']['params'][bind[7:]]
            if not lo<=value<=hi:continue
            shift=max(1,round(.15*(hi-lo)/step))*step
            probe=min(hi,value+shift) if value<=(lo+hi)*.5 else max(lo,value-shift)
            if hard_corner(base,frame(neutral,params={bind[7:]:probe})):flags.append([bind])
        status='warning' if flags else 'ok' if count>1 else 'incomplete'
    except Exception:
        # A diagnostic never fails an edit or forwards exception text to the model.
        status='incomplete'
    return dict(status=status,frames=count,flags=flags,suggestAfter=suggest)

def review(d):
    if not d['state'].get('custom'):return None
    k=key(d)
    with _lock:
        if k in _reports:return _reports[k]
        waiter=_pending.get(k)
        if not waiter:_pending[k]=future=Future()
    if waiter:return waiter.result()
    try:
        report=inspect(d)
        if report['status']!='incomplete':
            with _lock:
                _reports[k]=report
                if len(_reports)>32:_reports.popitem(last=False)
        future.set_result(report)
        return report
    except Exception as exc:
        future.set_exception(exc)
        raise
    finally:
        with _lock:_pending.pop(k,None)

def start(d,push):
    if not d['state'].get('custom') or cached(d) or len(_tasks)>=2:return
    async def check():
        report=await asyncio.to_thread(review,d)
        await push(dict(event='panelReview',doc=d['meta']['id'],visual=d['visual'],
                        schema=d['schema'],review=report))
    task=asyncio.create_task(check())
    _tasks.add(task)
    task.add_done_callback(_tasks.discard)
