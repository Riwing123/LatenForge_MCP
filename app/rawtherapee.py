"""RawTherapee is the sole developer. Keep recipes and pixels immutable across revisions."""
import hashlib
import json
import math
import os
from pathlib import Path
import subprocess
import tempfile
import threading
import time
from uuid import uuid4

import numpy as np
import tifffile
from . import icc, media, rt_profile as pp
from .rt_preview import staged, WORKER, environment

CLI = pp.HOME/'rawtherapee-cli.exe'
LOCK = threading.RLock()
CACHE = media.CACHE/'rawtherapee'
RECIPES = media.PROJECT/'develop'
last = {}

def status():
    return dict(engine='RawTherapee',version=pp.VERSION,available=CLI.is_file(),
                lensfun=(pp.HOME/'share/lensfun/mil-sony.xml').is_file(),
                preview=staged.status(),last=last.copy())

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

def run_cli(src,profile,folder):
    if not CLI.is_file():raise ValueError('缺少 RawTherapee 5.13，请运行 scripts/rt.ps1')
    dst=folder/'master.tif'
    params=folder/'input.pp3'
    params.write_bytes(profile)
    cmd=[CLI,'-q','-O',dst,'-t','-b32','-Y','-p',params,'-c',src]
    try:
        proc=subprocess.run(cmd,env=environment(folder),cwd=pp.HOME,timeout=240,
                creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0),capture_output=True)
    except subprocess.TimeoutExpired as exc:raise ValueError('RawTherapee 显影超时，原版本保持不变') from exc
    if proc.returncode or not dst.exists():
        detail=(proc.stderr or proc.stdout).decode('utf8',errors='replace')[-240:]
        raise ValueError(f'RawTherapee 显影失败 ({proc.returncode}) {detail}')
    full=Path(str(dst)+'.pp3').read_bytes()
    cfg=pp.parse(full)
    if cfg.get('Version','AppVersion',fallback='')!=pp.VERSION:
        raise ValueError('RawTherapee 版本与工程不匹配')
    with tifffile.TiffFile(dst) as image:
        page=image.pages[0]
        tag=page.tags.get(34675)
        if (len(image.pages)!=1 or page.dtype!=np.float32 or page.photometric!=2
                or page.samplesperpixel!=3 or page.planarconfig!=1 or not tag
                or page.imagelength*page.imagewidth>130000000):
            raise ValueError('显影输出须是带 ICC 的 Float32 RGB TIFF')
        src_icc=tag.value
        if icc.model(src_icc)!='RGB':raise ValueError('显影输出 ICC 异常')
        a=tifffile.memmap(dst,mode='r') if page.is_memmappable else page.asarray()
        if not icc.finite(a):raise ValueError('显影像素无效')
        wide=icc.convert(a,src_icc,'linear-rec2020',np.float32)
        del a
    if not icc.finite(wide):raise ValueError('显影转换包含非有限值')
    return wide,full,icc.description(src_icc)

def _identity(m,s):
    return [pp.VERSION,m['hash'],(s.get('inputICC') or {}).get('profileHash')]

def develop(m,s,patch,*,draft=0):
    name,data=prepare(m,s,patch)
    canvas=(m.get('h'),m.get('w'))
    key=_identity(m,s)
    CACHE.mkdir(parents=True,exist_ok=True)
    if draft and staged.available():
        src=input_file(m,s)
        stat=src.stat()
        scale=math.ceil(max(canvas)/min(1280,draft))
        try:
            img=staged.run(src,m['raw'],(*key,stat.st_size,stat.st_mtime_ns),scale,data)
        except RuntimeError:
            pass   # The same RT recipe can always use the quality path.
        else:
            w,h=media.size_fit(m['w'],m['h'],draft)
            return {'_draft':media.cv.resize(img,(w,h),interpolation=media.cv.INTER_AREA).astype(np.uint16)*257}
    with LOCK:
        start=time.monotonic()
        if media.filehash(Path(m['path']))!=m['hash']:raise ValueError('显影原片指纹已变化')
        cache_id=digest(json.dumps(key).encode()+data)
        path=CACHE/(cache_id+'.json')
        if path.exists():
            hit=json.loads(path.read_text(encoding='utf8'))
            if (media.blob(hit['master']).exists() and media.blob(hit['wide']).exists()
                    and (not canvas[0] or (hit['h'],hit['w'])==canvas)):
                recipe(hit['recipe'])
                return _state(hit,name)
        with tempfile.TemporaryDirectory(dir=CACHE,prefix='develop-') as folder:
            wide,full,profile=run_cli(input_file(m,s),data,Path(folder))
            h,w=wide.shape[:2]
            if canvas[0] and (h,w)!=canvas:raise ValueError('RT 输出尺寸已变化，请检查方向和构图')
            if media.filehash(Path(m['path']))!=m['hash']:raise ValueError('显影期间原片已变化')
            display=icc.convert(wide,'linear-rec2020','srgb',np.uint16)
            record=dict(master=media.put(display),wide=media.put(wide),w=w,h=h,icc=profile,
                        recipe=store_recipe(full),version=pp.VERSION)
            raw=json.dumps(record).encode()
            save(path,raw)
            # RT expands bundled and partial profiles to a complete snapshot.
            save(CACHE/(digest(json.dumps(key).encode()+pp.encode(pp.parse(full)))+'.json'),raw)
            last.update(seconds=round(time.monotonic()-start,3),profile=name,width=w,height=h)
            return _state(record,name)

def _state(record,name):
    return dict(master=record['master'],rt={**record,'profile':name},
                develop=pp.read(pp.parse(recipe(record['recipe']))))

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
