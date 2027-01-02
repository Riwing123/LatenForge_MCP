"""Independent CLI replay and full-resolution QA. Only use a temporary project."""
import argparse
import gc
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time

import numpy as np
import tifffile

ROOT=Path(__file__).resolve().parents[1]


def check(src,folder):
    from app import actions, icc, media, pixels, rawtherapee as rt, state
    from app.rt_preview import environment, staged
    from app.rt_profile import HOME
    def timed(name,fn):
        start=time.perf_counter()
        result=fn()
        stats[name]=round(time.perf_counter()-start,3)
        print(name,stats[name],flush=True)
        return result

    stats={'source':src.name}
    original=media.filehash(src)
    m=timed('import',lambda:media.import_master(src))
    assert m['raw'] and m['rt']['version']=='5.13'
    d=state.get(state.add(m))
    stats['shape']=[m['w'],m['h']]
    assert rt.reference(d,'standard')==m['master']
    for name in ('neutral','unclipped'):
        key=timed(name,lambda:rt.reference(d,name))
        assert media.array(key).shape==(m['h'],m['w'],3)
    if m['info'].get('pattern'):
        ch=media.read_raw(src,'clipping')['channels']
        assert all(len(c['bins'])==256 and c['samples']>0 for c in ch)
        stats['clipped']=[c['clipped'] for c in ch]
    if rt.WORKER.is_file():
        try:
            for i,ev in enumerate((.2,.45,.2)):
                trial=timed('draft'+str(i),lambda: actions.clean_preview(d,{'develop':{'exposure':ev}},draft=1152))
                assert '_draft' in trial,staged.status()
                draft=pixels.render(trial,1152)
                if i==0:first=draft
                if i==1:assert not np.array_equal(draft,first)
                if i==2:assert np.array_equal(draft,first)
        finally:staged.close()
    patch={'develop':dict(exposure=.65,temperature=5800,highlightCompression=16,shadows=14,vibrance=12),
           'mask':{'invert':True},'tone':{'localEV':.2},'panel':'<Slider bind="develop.exposure" />'}
    trial=timed('quality',lambda:actions.clean_preview(d,patch))
    rect=(24,22,256,200)
    crop=pixels.render(trial,0,rect)
    def apply(doc,op,**kw):
        return actions.apply(m['id'],dict(base=doc['rev'],op=op,**kw),'agent')
    edited=timed('commit_cached',lambda:apply(d,'edit',patch=patch))
    assert np.array_equal(crop,pixels.render(edited,0,rect))
    assert np.array_equal(crop,pixels.render(edited,0)[22:222,24:280])
    assert edited['state']['develop']['temperature']==5800
    pp3=rt.export(edited)
    dest=folder/'official.tif'
    timed('official_replay',lambda:subprocess.run(
        [HOME/'rawtherapee-cli.exe','-q','-Y','-t','-b32','-o',dest,'-p',pp3['path'],'-c',src],
        check=True,timeout=240,cwd=HOME,env=environment(folder),capture_output=True))
    source=media.array(edited['state']['rt']['wide'])
    with tifffile.TiffFile(dest) as f:
        profile=f.pages[0].tags[34675].value
    replay=tifffile.memmap(dest,mode='r')
    assert replay.dtype==np.float32 and replay.shape==source.shape
    delta=0.
    for y in range(0,len(source),128):
        ref=icc.convert(replay[y:y+128],profile,'linear-rec2020',np.float32)
        delta=max(delta,float(np.abs(ref-source[y:y+128]).max()))
    stats['replay_max_abs']=delta
    del replay,source
    dest.unlink()
    assert delta<1e-4,stats
    out=pixels.export(edited,'tif',dict(space='srgb',depth=16))
    with tifffile.TiffFile(out['path']) as tf:
        assert tf.pages[0].tags[34675].value==icc.profile('srgb')
        assert np.array_equal(tf.asarray()[22:222,24:280],crop)
    undo=apply(edited,'undo')
    assert undo['state']==d['state']
    assert apply(undo,'redo')['state']==edited['state']
    assert media.filehash(src)==original
    print(json.dumps(stats,ensure_ascii=False),flush=True)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('raw',type=Path,nargs='+')
    args=parser.parse_args()
    with tempfile.TemporaryDirectory(dir=ROOT/'.runtime',ignore_cleanup_errors=True) as name:
        root=Path(name)
        os.environ['PHOTOCORE_PROJECT']=str(root/'RT-QA.pcore')
        for path in args.raw:
            check(path.resolve(strict=True),root)
            gc.collect()


if __name__=='__main__':main()
