"""RawTherapee is the sole developer. Keep recipes and pixels immutable across revisions."""
import hashlib
import json
import math
import os
from pathlib import Path
import threading
import time
from concurrent.futures import CancelledError
from uuid import uuid4

import numpy as np
import tifffile
from . import compute, icc, media, rt_profile as pp
from .rt_preview import staged, WORKER
from .rt_quality import quality

LOCK = threading.RLock()
CACHE = media.CACHE/'rawtherapee'
RECIPES = media.PROJECT/'develop'
last = {}
DRAFT_EDGE = 576

def status():
    return dict(engine='RawTherapee',version=pp.VERSION,available=WORKER.is_file(),
                lensfun=(pp.HOME/'share/lensfun/mil-sony.xml').is_file(),
                preview=staged.status(),quality=quality.status(),last=last.copy())

def digest(data):
    return hashlib.sha256(data).hexdigest()

def save(path,data):
    path.parent.mkdir(parents=True,exist_ok=True)
    tmp=path.with_suffix('.'+uuid4().hex+'.tmp')
    try:
        tmp.write_bytes(data)
        os.replace(tmp,path)
    finally:tmp.unlink(missing_ok=True)

def recipe(key):
    data=(RECIPES/(media.safe_id(key)+'.pp3')).read_bytes()
    if digest(data)!=key:raise ValueError('PP3 配方内容已变化')
    return data

def store_recipe(data):
    key=digest(data)
    path=RECIPES/(key+'.pp3')
    if not path.exists():save(path,data)
    elif recipe(key)!=data:raise ValueError('PP3 配方校验失败')
    return key

def export(doc):
    s=doc['state']
    key=s['rt']['recipe']
    data=recipe(key)
    dst=media.EXPORT/(Path(doc['meta']['name']).name+'-v'+str(doc['head'])+'-'+uuid4().hex[:8]+'.pp3')
    with dst.open('xb') as out:out.write(data)
    return dict(name=dst.name,path=str(dst),bytes=len(data),recipe=key,head=doc['head'])

def prepare(m,s,patch):
    if not isinstance(patch,dict):raise ValueError('develop 需要参数对象')
    change=dict(patch)
    rt=s.get('rt') or {}
    profile=change.pop('profile',None)
    data=change.pop('pp3',None)
    if data is not None:
        if profile is not None:raise ValueError('请只选一种显影配方来源')
        cfg=pp.parse(data)
        pp.validate_import(cfg)
        profile='imported'
    elif profile is not None or not rt:
        profile=profile or ('standard' if m['raw'] else 'neutral')
        cfg=pp.profile(profile,m['raw'])
    else:
        profile=rt['profile']
        cfg=pp.parse(recipe(rt['recipe']))
    if not m['raw']:pp.put(cfg,'Color Management','InputProfile','(embedded)')
    return profile,pp.encode(pp.apply(cfg,change,m['raw']))

def input_file(m,s):
    src=Path(m['path'])
    if not src.is_file():raise ValueError('找不到显影原片')
    if m['raw']:return src
    # Feed normalized, oriented RGB for tagless, assigned, CMYK and WebP inputs.
    # No reapplication of previous RT edits. Preserve wide/high-precision data.
    info=s.get('inputICC') or m['info']
    key=info.get('wide') or (info.get('master') if s.get('inputICC') else None) or m['master']
    target=CACHE/(media.safe_id(key)+'.tif')
    if not target.exists():
        a=media.array(key)
        p=icc.profile('linear-rec2020' if a.dtype==np.float32 else 'srgb')
        temp=target.with_suffix('.'+uuid4().hex+'.tmp')
        try:
            tifffile.imwrite(temp,a,photometric='rgb',metadata=None,iccprofile=p)
            os.replace(temp,target)
        finally:temp.unlink(missing_ok=True)
    return target

def _check_cancel(stop):
    if stop is not None and stop.is_set():
        raise CancelledError()


def _identity(m,s):
    return [pp.VERSION,m['hash'],(s.get('inputICC') or {}).get('profileHash')]

def pending(s):
    return bool((s.get('rt') or {}).get('pending'))

def defer(m,s,patch):
    """Persist the exact input recipe. Never expose an older master as this edit."""
    name,data=prepare(m,s,patch)
    if not WORKER.is_file():raise ValueError('缺少 RawTherapee 原生引擎')
    if not Path(m['path']).is_file():raise ValueError('找不到显影原片')
    return dict(master='',rt=dict(profile=name,recipe=store_recipe(data),version=pp.VERSION,pending=True),
                develop=pp.read(pp.parse(data)))

def resolve(m,s,stop=None):
    rt=s['rt']
    return _quality(m,s,rt['profile'],recipe(rt['recipe']),stop)

def develop(m,s,patch,*,draft=0,moving=False):
    name,data=prepare(m,s,patch)
    CACHE.mkdir(parents=True,exist_ok=True)
    if draft:
        if not staged.available():raise ValueError('RT 快速预览暂不可用')
        src=input_file(m,s)
        stat=src.stat()
        scale=math.ceil(max(m['w'],m['h'])/min(1280,draft))
        try:
            img=staged.run(src,m['raw'],(*_identity(m,s),stat.st_size,stat.st_mtime_ns),scale,data,moving=moving)
        except RuntimeError as exc:
            raise ValueError('RT 快速预览失败，松开后将正式显影') from exc
        w,h=media.size_fit(m['w'],m['h'],draft)
        return {'_draft':media.cv.resize(img,(w,h),interpolation=media.cv.INTER_AREA).astype(np.uint16)*257}
    return _quality(m,s,name,data)

def _quality(m,s,name,data,stop=None):
    canvas=(m.get('h'),m.get('w'))
    key=_identity(m,s)
    CACHE.mkdir(parents=True,exist_ok=True)
    with LOCK:
        _check_cancel(stop)
        start=time.monotonic()
        if media.filehash(Path(m['path']))!=m['hash']:raise ValueError('显影原片指纹已变化')
        cache_id=digest(json.dumps(key).encode()+data)
        path=CACHE/(cache_id+'.json')
        if path.exists():
            hit=json.loads(path.read_text(encoding='utf8'))
            if (media.master_exists(hit['master'],hit['wide']) and media.blob(hit['wide']).is_file()
                    and (not canvas[0] or (hit['h'],hit['w'])==canvas)):
                return _state(hit,name)
        _check_cancel(stop)
        if not WORKER.is_file():raise ValueError('缺少 RawTherapee 原生引擎，请运行 scripts/build_rt_worker.ps1')
        src=input_file(m,s)
        stat=src.stat()
        session=(*key,str(src),stat.st_size,stat.st_mtime_ns)
        if s.get('warp') or s.get('points') or s.get('axes') or any(s.get('tone',{}).values()):
            compute.warm_render()
        wide,full,profile=quality.run(src,m['raw'],session,data,canvas,stop)
        _check_cancel(stop)
        h,w=wide.shape[:2]
        if media.filehash(Path(m['path']))!=m['hash']:raise ValueError('显影期间原片已变化')
        _check_cancel(stop)
        put_start=time.perf_counter()
        wide_key=media.put(wide)
        put_ms=round((time.perf_counter()-put_start)*1000,2)
        # A master resolves to exact sRGB16 on demand. One persistent pixel
        # object per development, even if multiple input profiles resolve to it.
        record=dict(master=media.display_key(wide_key),wide=wide_key,w=w,h=h,icc=profile,
                    recipe=store_recipe(full),version=pp.VERSION)
        raw=json.dumps(record).encode()
        save(path,raw)
        expanded=digest(json.dumps(key).encode()+pp.encode(pp.parse(full)))
        if expanded!=cache_id:
            save(CACHE/(expanded+'.json'),raw)
        last.update(seconds=round(time.monotonic()-start,3),profile=name,width=w,height=h,
                    storeMs=put_ms,bytes=wide.nbytes,**quality.last)
        return _state(record,name)

def _state(record,name):
    return dict(master=record['master'],rt={**record,'profile':name},
                develop=pp.saved_values(recipe(record['recipe'])))

def initial(m):
    if m['raw']:return develop(m,{},dict(profile='standard'))
    cfg=pp.apply(pp.profile('neutral',False),{},False)
    return dict(rt=dict(recipe=store_recipe(pp.encode(cfg)),profile='neutral',version=pp.VERSION),
                develop=pp.read(cfg))

def reference_state(doc,name):
    m=doc['meta']
    if name not in ('standard','neutral','unclipped'):raise ValueError('未知的参考视图')
    if name=='standard' or not m['raw']:
        return dict(master=m['master'],rt=m.get('rt'),develop=m.get('develop',{}))
    return develop(m,{},dict(profile=name))

def reference(doc,name):
    return reference_state(doc,name)['master']
