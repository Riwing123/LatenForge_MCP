"""Repeatable colour regression and timing on synthetic data or a read-only RGB16 master.

Run via the project's Python: python -m scripts.bench_color [--master ...npy].
No live project, UI, commercial applications, network or camera files required.
"""
from pathlib import Path
import argparse
import gc
import json
import os
import platform
import tempfile
from time import perf_counter

import numpy as np

ROOT=Path(__file__).resolve().parents[1]
QUANTILES=(1,10,25,50,75,90,99,99.9)


def encoded_luma(rgb):
    a=rgb.astype(np.float32)/257.
    return a[:,:,0]*.2126+a[:,:,1]*.7152+a[:,:,2]*.0722


def measure(image,stride=8):
    """Count all endpoints. Quantiles and saturation use the same fixed grid across runs."""
    from app.color import _ends
    # Preserve historical high-byte counts for reproducibility, and report
    # the rounded delivery endpoints separately. Neither includes JPEG compression.
    totals=np.zeros(8,np.int64)
    for start in range(0,len(image),256):
        low,high=_ends(image[start:start+256])
        totals+=[np.count_nonzero(m) for m in
                 (high==65535,low==65535,low==0,high==0,high>=65280,low>=65280,high>=65407,low>=65407)]
    sample=image[::stride,::stride]
    y=encoded_luma(sample)
    low,high=_ends(sample)
    saturation=(high-low)/np.maximum(1,high)
    return dict(pixels=image.shape[0]*image.shape[1],stride=stride,
                **dict(zip(('anyWhite','allWhite','anyBlack','allBlack','any8','all8','roundedWhite8','roundedAll8'),map(int,totals))),
                qCode8=np.percentile(y,QUANTILES).round(4).tolist(),
                medianSaturation=round(float(np.median(saturation)),5),
                meanChroma=round(float((high-low).mean()/257),4))


def chart():
    # 1600 x 1067. Fine ramps, neutral patches, hue edges, tiny chromatic noise.
    y,x=np.mgrid[0:1067,0:1600].astype(np.float32)
    a=np.stack((x/1599,y/1066,.5+.48*np.sin((x+2*y)/340)),axis=-1)
    a[:120]=2.**(np.floor(x[:120,:,None]/1600*48)/4-11.75)
    a[120:280]=x[120:280,:,None]/1599
    return np.rint(65535*a.clip(0,1)).astype(np.uint16)


def run(folder,master,samples):
    from app import media, state, actions, rawtherapee as rt, pixels
    import tifffile
    source=chart() if master is None else np.load(master,allow_pickle=False,mmap_mode='r')
    if source.dtype!=np.uint16 or source.ndim!=3 or source.shape[-1]!=3:
        raise ValueError('Expected RGB16')
    path=folder/'chart.tif'
    tifffile.imwrite(path,source,photometric='rgb',iccprofile=media.SRGB,metadata=None)
    d=state.get(state.add(media.import_master(path)))
    def trial(ev,edge=0):
        start=perf_counter()
        result=actions.clean_preview(d,{'develop':{'exposure':ev}},draft=edge)
        image=pixels.render(result,edge)
        if edge and '_draft' not in result:raise RuntimeError(rt.staged.status())
        return round((perf_counter()-start)*1000,2),image
    times=[]
    if rt.WORKER.is_file():
        try:
            for ev in np.linspace(0,1,samples+1):times.append(trial(float(ev),1152)[0])
        finally:rt.staged.close()
    quality,image=trial(.65)
    hit,replay=trial(.65)
    assert np.array_equal(image,replay)
    return dict(engine=rt.status(),system=platform.machine(),qualityMs=quality,hitMs=hit,
                coldDraftMs=times[0] if times else None,
                warmDraftMsP50P95=np.percentile(times[1:],[50,95]).round(2).tolist() if times else None,
                quantiles=QUANTILES,before=measure(source),after=measure(image))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--master',type=Path)
    parser.add_argument('--samples',type=int,default=20)
    args=parser.parse_args()
    if not 1<=args.samples<=500:parser.error('Use 1 to 500 drafts')
    with tempfile.TemporaryDirectory(dir=ROOT/'.runtime') as name:
        folder=Path(name)
        os.environ['PHOTOCORE_PROJECT']=str(folder/'Benchmark.pcore')
        print(json.dumps(run(folder,args.master,args.samples),indent=2))
        gc.collect()
