"""Check repeated CUDA prompts, switching images and reloading cached features in the QA studio."""
import os,time,statistics
from photocore import ROOT
os.environ['PHOTOCORE_PROJECT']=str(ROOT/'.runtime/Qa-RT.pcore')
from app.state import catalog
from app import vision,inference
a,b=[d['master'] for d in catalog()[:2]]
assert a!=b
times=[]
for i in range(7):
    t=time.perf_counter()
    result=vision.sam(a,[[.47,.55+i*.002,1]])
    if i==0:first=result
    else:times.append(1000*(time.perf_counter()-t))
print('cached point median (ms)', round(statistics.median(times),2),times)
net=vision.decoder()
print(inference.status())
assert net.info['provider']=='CUDAExecutionProvider' and not net.info.get('bindingError')
assert net.info['embeddingHits']==6
other=vision.sam(b,[[.47,.55,1]])
assert other!=first
assert vision.sam(a,[[.47,.55,1]])==first and net.info['embeddingHits']==6
net.info['bindingError']='Use simple CUDA path for comparison in this process only'
assert vision.sam(a,[[.47,.55,1]])==first
assert vision.sam(b,[[.47,.55,1]])==other
assert net.info['provider']=='CUDAExecutionProvider' and not net.info['fallback']
print('PASS identical masks with and without CUDA I/O binding on both images')
