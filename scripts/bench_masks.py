"""Isolated 24 MP mask benchmark. Run each case in a fresh process for peak RSS."""
import ctypes,os,sys,time,statistics,tempfile,json
from pathlib import Path


def peak_mib():
    if os.name=='nt':
        counters=(ctypes.c_size_t*10)()
        ps=ctypes.windll.psapi
        if not ps.GetProcessMemoryInfo(ctypes.c_void_p(-1),ctypes.byref(counters),ctypes.sizeof(counters)):
            raise ctypes.WinError()
        return round(counters[1]/(1024*1024),1)
    import resource
    return round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024,1)

def run(case):
    import numpy as np
    from app import pixels,compute
    from app.state import Mask
    from app.media import put
    rng=np.random.default_rng(22)
    w,h=6000,4000
    meta=dict(w=w,h=h)
    base=put(rng.integers(0,65536,(680,1020),dtype=np.uint16))
    strokes=[dict(kind='path',path='M 2300 780 C 2600 500 3100 750 3650 1110 L 3220 1980 L 2210 1530 Z')]
    for i in range(8):
        x=600+i*618
        strokes.append(dict(kind='brush',radius=28,opacity=.63,points=[[x,1120],[x+49,1280],[x+101,1520]],
                            mode='subtract' if i%2 else 'add'))
    mask=Mask(asset=base,strokes=strokes,feather=13).model_dump()
    rect=(2400,1040,512,384)
    def read():
        if case=='roi':
            return pixels.alpha(mask,meta,w,h,rect)
        return pixels.alpha(mask,meta,w,h)
    if case not in ('full','roi','edit'):raise ValueError(case)
    before=peak_mib()
    times=[]
    for i in range(6):
        if case=='edit':mask['strokes'][4]['points'][0]=(3072+i,1120)
        t=time.perf_counter()
        a=read()
        times.append(round((time.perf_counter()-t)*1e3,2))
        check=int(a.sum())
        del a
    print(json.dumps(dict(case=case,device=compute.mode(),firstMs=times[0],medianMs=statistics.median(times[1:]),
                          peakDeltaMiB=round(peak_mib()-before,1),checksum=check,
                          masks=compute.status().get('masks',{}))))

if __name__=='__main__':
    with tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parents[1]/'.runtime') as folder:
        os.environ['PHOTOCORE_PROJECT']=folder
        run(sys.argv[1])
