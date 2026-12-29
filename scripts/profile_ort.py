"""Profile real ONNX nodes on synthetic inputs, no user media required."""
from pathlib import Path
import sys,time,json,collections,os,gc
import numpy as np
root=Path(__file__).resolve().parents[1]
from app.inference import create,runtime,providers as names
ort,chosen=runtime()
print(ort.__version__,ort.get_available_providers(),flush=True)
rng=np.random.default_rng(42)
def bench(name,provider,feed):
    tic=time.perf_counter()
    s=create(name,chosen if provider!='CPUExecutionProvider' else 'cpu',root/'.runtime'/('profile-'+name))
    print(name,provider,s.get_providers(),round(time.perf_counter()-tic,3),'init',flush=True)
    assert provider in s.get_providers()
    times=[]
    for i in range(2 if provider!='CPUExecutionProvider' or name=='decoder' else 1):
        t=time.perf_counter();out=s.run(None,feed);times.append(round(time.perf_counter()-t,4))
        assert all(np.isfinite(t).all() for t in out)
    p=Path(s.end_profiling())
    counts=collections.Counter(e['args']['provider'] for e in json.loads(p.read_text(encoding='utf8')) if e.get('args',{}).get('provider'))
    p.unlink()
    print(name,provider,times,counts,flush=True)
    del s;gc.collect()
    assert counts[provider]
    return out
if __name__=='__main__':
    providers=[names[chosen],'CPUExecutionProvider']
    assert chosen!='cpu','install GPU runtime first'
    enc_in={'input_image':rng.integers(0,256,(1024,683,3),dtype=np.uint8).astype('float32')}
    mat_in={'pixel_values':rng.random((1,4,1024,1024),dtype=np.float32)}
    for name in ('encoder','decoder','matte'):
        if name=='encoder':data=enc_in
        elif name=='decoder':
            data={'image_embeddings':ref[0],'interm_embeddings':np.stack(ref[1:]),
                  'point_coords':np.array([[[300,480],[0,0]]],'float32'),'point_labels':np.array([[1,-1]],'float32'),
                  'mask_input':np.zeros((1,1,256,256),'float32'),'has_mask_input':np.zeros(1,'float32'),'orig_im_size':np.array([1024,683],'float32')}
        else:data=mat_in
        try:gpu=bench(name,providers[0],data)
        except Exception as e:print('FAIL',name,repr(e)[:450],flush=True);raise
        ref=bench(name,providers[1],data)
        if gpu:print(name,'max error',float(np.max(abs(gpu[0]-ref[0]))),'mean',float(np.mean(abs(gpu[0]-ref[0]))),flush=True)
