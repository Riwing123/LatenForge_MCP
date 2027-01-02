"""Measure production development on a read-only RAW revision, in disposable projects."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
from statistics import median
import subprocess
import sys
import tempfile
from contextlib import closing, ExitStack
from time import perf_counter
from unittest.mock import patch

import numpy as np

ROOT = Path(__file__).resolve().parents[1]


def prepare(project, revision, target):
    with closing(sqlite3.connect((project/'project.sqlite').as_uri()+'?mode=ro', uri=True)) as db:
        row = db.execute('SELECT metadata, state FROM revisions JOIN docs ON docs.id=revisions.doc '
                         'WHERE revisions.id=?', (revision,)).fetchone()
    if row is None:
        raise ValueError('Revision not found')
    meta, state = map(json.loads, row)
    if not meta['raw'] or state['rt'].get('pending'):
        raise ValueError('Expected a developed RAW revision')
    src = Path(meta['path'])
    file = target.parent/src.name
    shutil.copyfile(src, file)
    if sha(file) != meta['hash']:
        raise ValueError('Source hash mismatch')
    meta['path'] = str(file)
    def asset_id(value):
        if not re.fullmatch('[0-9a-f]{64}',value):
            raise ValueError('Invalid object identifier')
        return value
    recipe = Path('develop')/(asset_id(state['rt']['recipe'])+'.pp3')
    files = [recipe]
    if state['custom']:
        files.append(Path('operations')/(asset_id(state['custom']['hash'])+'.py'))
    # Recreate from RAW, retaining just the operation, layer and mask assets.
    extras = {k:v for k,v in state.items() if k not in ('rt','master','panel','develop','custom')}
    for key in set(re.findall(r'[0-9a-f]{64}',json.dumps(extras))):
        asset = Path('objects')/(key+'.npy')
        if (project/asset).is_file():
            files.append(asset)
    for path in files:
        (target/path.parent).mkdir(exist_ok=True, parents=True)
        shutil.copyfile(project/path, target/path)
    return dict(meta=meta,state=state,head=revision),src


def sha(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()


def sample(doc, verify):
    from app import rawtherapee as rt, media, pixels, icc, custom, compute
    import tifffile
    m, s = doc['meta'],doc['state']
    times = {}
    sizes = {}
    def timed(key,fn,*args,**kwargs):
        start=perf_counter()
        value=fn(*args,**kwargs)
        times[key]=times.get(key,0)+(perf_counter()-start)*1000
        return value

    def instrument(stack,mod,name,label):
        original=getattr(mod,name)
        def wrapper(*args,**kwargs):
            key=label(*args,**kwargs) if callable(label) else label
            return timed(key,original,*args,**kwargs)
        stack.enter_context(patch.object(mod,name,wrapper))

    def sizes_of(folder):
        return sum(x.stat().st_size for x in folder.rglob('*') if x.is_file())
    objs=sizes_of(media.OBJECTS)
    with ExitStack() as stack:
        instrument(stack,media,'filehash','sourceCheck')
        instrument(stack,media,'put',lambda a:'storeWide' if a.dtype==np.float32 else 'storeDisplay')
        instrument(stack,icc,'convert',lambda a,src,dst,*args,**kw:'inputICC' if dst=='linear-rec2020' else 'displayICC')
        result=timed('develop',rt.develop,m,s,{'exposure':s['develop']['exposure']})
    sizes['objects']=sizes_of(media.OBJECTS)-objs
    sizes['recipeIndex']=sizes_of(rt.CACHE)
    data=rt.status()['last'].copy()
    sizes['tempTiff']=sum(p.stat().st_size for p in rt.quality.dir.rglob('*.tif'))
    hits=[]
    for _ in range(5):
        again=timed('hit',rt.develop,m,s,{'exposure':s['develop']['exposure']})
        assert result==again
        hits.append(times.pop('hit'))
    times['hit']=median(hits)
    d={**doc,'state':{**s,**result}}
    first=timed('view1800',pixels.render,d,1800)
    repeat=timed('repeat1800',pixels.render,d,1800)
    assert np.array_equal(first,repeat)
    sizes['proxies']=sum(f.stat().st_size for f in media.CACHE.glob('*.npy'))
    checks={'wide':result['rt']['wide'],'profile':result['rt']['recipe'],
            'view':hashlib.sha256(first).hexdigest()}
    if verify:
        display=timed('base',pixels.render,d,0,source='base')
        checks['base']=hashlib.sha256(display).hexdigest()
        assert np.array_equal(display,timed('repeatBase',pixels.render,d,0,source='base'))
        del display
        rect=(820,1950,224,160) if min(m['h'],m['w'])>2300 else (0,0,min(160,m['w']),min(160,m['h']))
        roi=timed('crop',pixels.render,d,0,rect)
        exported=timed('export',pixels.export,d,'tif',{'space':'srgb','depth':16})
        full=tifffile.imread(exported['path'])
        x,y,w,h=rect
        assert np.array_equal(full[y:y+h,x:x+w],roi)
        checks['tiff']=hashlib.sha256(full).hexdigest()
        sizes['objectsAfterExport']=sizes_of(media.OBJECTS)-objs
        del full
    change=.65 if s['develop']['exposure']!=.65 else .3
    other=timed('nextRecipe',rt.develop,m,s,{'exposure':change,'temperature':5800})
    checks['nextProfile']=other['rt']['recipe']
    checks['nextWide']=other['rt']['wide']
    subsequent=rt.status()['last'].copy()
    custom.pool.close()
    rt.quality.close()
    return dict(ms={k:round(v,2) for k,v in times.items()},bytes=sizes,checks=checks,
                runtime=data,nextRuntime=subsequent,compute=compute.status())


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('project',type=Path)
    parser.add_argument('revision',type=int)
    parser.add_argument('--runs',type=int,default=3)
    parser.add_argument('--verify',action='store_true')
    args=parser.parse_args()
    if not 1<=args.runs<=10:parser.error('Use 1–10 samples')
    for i in range(args.runs):
        with tempfile.TemporaryDirectory(dir=ROOT/'.runtime') as tmp:
            target=Path(tmp)/'Measure.pcore'
            doc,src=prepare(args.project.resolve(),args.revision,target)
            # A new interpreter prevents a hit on the previous run's memory caches.
            env=dict(os.environ,PHOTOCORE_PROJECT=str(target),PHOTOCORE_AUTO_UI='0')
            cmd=[sys.executable,'-c','import sys,json; from scripts.bench_develop import sample; '
                 'print(json.dumps(sample(json.load(sys.stdin.buffer),bool(int(sys.argv[1])))))',
                 str(int(args.verify))]
            proc=subprocess.run(cmd,input=json.dumps(doc).encode(),env=env,cwd=ROOT,
                                stdout=subprocess.PIPE,check=True)
            if sha(src)!=doc['meta']['hash']:raise RuntimeError('Source changed')
            result=json.loads(proc.stdout.splitlines()[-1])
            print(json.dumps(result),flush=True)


if __name__=='__main__':
    main()
