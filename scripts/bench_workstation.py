"""Run on isolated 7927 QA project. Validate full-size CPU/GPU parity and local inference."""
from pathlib import Path
import json,os,time,statistics,tempfile,sys
import numpy as np
from photocore import ROOT,Studio
s=Studio(7927)
project=Path(s.request('doctor')['project']).resolve()
assert project==ROOT/'.runtime/Qa-RT.pcore'
os.environ['PHOTOCORE_PROJECT']=str(project)
from app.media import array,put
from app.pixels import render
from app.state import catalog,get,validate,initial_state
from app.actions import clean_preview
from app import vision,compute,inference
from app.looks import film
doc=get(catalog()[0]['id'])
master=doc['meta']['master']
doc['state']=initial_state(doc['meta'])
print(doc['meta']['w'],doc['meta']['h'])
if '--portrait' in sys.argv:
    from scripts.portrait_fixture import plan
    from app.warp import compile_motion
    design=plan(s)
    for ctrl in design['controls']:ctrl['value']=ctrl['suggested']
    doc['state']['warp']=design
else:
    doc['state']['points']=[dict(x=2170+i*71,y=3500+i*24,dx=(-1)**i*7.25,dy=1.25,r=203) for i in range(9)]
doc=clean_preview(doc,{'develop':dict(exposure=.34,contrast=7,shadows=4,saturation=16),
                       'mask':{'invert':True},'tone':{'localEV':.2,'localSat':10}})
doc['state']['look']={'asset':film('chrome'),'name':'test','strength':.68}
doc['state']=validate(doc['state'],doc['meta'])
if '--portrait' in sys.argv:
    w,h=doc['meta']['w'],doc['meta']['h']
    ox,oy,tile=compile_motion(doc['state'],doc['meta'],w,h,(0,0,w,h))[-1]
    print('portrait field',ox,oy,tile.shape,tile.nbytes,'bytes vs dense',w*h*8)
def timed(edge,device,n):
    os.environ['PHOTOCORE_DEVICE']=device
    elapsed=[]
    for _ in range(n+1):
        t=time.perf_counter()
        out=render(doc,edge)
        elapsed.append((time.perf_counter()-t)*1000)
    print('edge',edge,device,'first',round(elapsed[0],2),'ms','median',round(statistics.median(elapsed[1:]),2),'ms',flush=True)
    return out
for e in (1152,1800,0):
    c=timed(e,'cpu',7 if e else 5)
    g=timed(e,'gpu',7 if e else 5)
    assert compute.status()['backend']=='OpenCL',compute.status()
    total=0;maximum=0
    for i in range(0,len(c),200):
        delta=np.abs(c[i:i+200].astype('int32')-g[i:i+200])
        maximum=max(int(delta.max()),maximum)
        total+=np.sum(delta)
    print('mean error',round(total/c.size,6),'max',maximum,'out of 65535',flush=True)
    assert maximum<=1
    if not e:assert np.array_equal(g[3372:4036,1999:2929],render(doc,rect=(1999,3372,930,664)))
    del c,g
print(compute.status(),flush=True)
if '--render-only' in sys.argv:
    print('PASS')
    sys.exit(0)
# Force new embeddings in this disposable QA workspace only.
tmp=tempfile.TemporaryDirectory(dir=project/'cache')
vision.CACHE=Path(tmp.name)
key=put(np.ascontiguousarray(vision.proxy(master,2048)))
for i in range(3):
    t=time.perf_counter();mask=vision.sam(key,[[.47,.55+i*.002,1]])
    print('HQ-SAM with cache/IO',i,round((time.perf_counter()-t)*1000,2),'ms',array(mask).mean(),flush=True)
tmp.cleanup()
rough=array(vision.mp_data(master,'region','person'))
for i in range(2):
    t=time.perf_counter();mask=vision.matte(master,rough)
    print('matte with IO',i,round((time.perf_counter()-t)*1000,2),'ms',array(mask).mean(),flush=True)
print(json.dumps(inference.status()),flush=True)
assert len(inference.stats)==3 and all(n['provider']=='CUDAExecutionProvider' for n in inference.stats.values())
assert inference.stats['decoder'].get('embeddingHits')==2
print('PASS')
