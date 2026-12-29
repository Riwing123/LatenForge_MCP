"""Bounded OpenCL renderer. One queue and kernel object per process, serialized.
No half precision. A GPU failure retries the exact operation on the CPU.
"""
from collections import OrderedDict
from pathlib import Path
import threading,os,time,math,logging
import numpy as np
ROOT=Path(__file__).resolve().parents[1]
log=logging.getLogger('photocore')
lock=threading.RLock()
_backend=None
_status={'backend':'idle','device':'','frames':0,'cacheHits':0,'cachedMiB':0,'lastMs':None,'fallback':''}
def mode():
    return os.environ.get('PHOTOCORE_DEVICE','auto').lower()
def status():
    from . import masks
    return dict(_status,mode=mode(),masks=masks.status())
class Renderer:
    def __init__(self):
        import pyopencl as cl
        devices=[d for p in cl.get_platforms() for d in p.get_devices() if d.type & cl.device_type.GPU]
        if not devices:raise RuntimeError('未找到 OpenCL GPU')
        target=os.environ.get('PHOTOCORE_OPENCL_DEVICE','').lower()
        if target:devices=[d for d in devices if target in d.name.lower()]
        if not devices:raise RuntimeError('指定的 OpenCL GPU 不可用')
        device=max(devices,key=lambda d:d.global_mem_size)
        self.cl=cl
        self.ctx=cl.Context([device])
        self.queue=cl.CommandQueue(self.ctx)
        self.limit=min(512*1024**2,device.global_mem_size//10)
        self.safety=min(1536*1024**2,device.global_mem_size//3)
        self.cache=OrderedDict()
        self.total=0
        self.output=None
        self.mask_kernels=None
        path=ROOT/'native'
        source='#define PC_GLOBAL __global\n#pragma OPENCL FP_CONTRACT OFF\n'+(path/'motion.h').read_text()+'\n'+(path/'render.cl').read_text()
        cache=ROOT/'.runtime/cl-cache';cache.mkdir(exist_ok=True)
        program=cl.Program(self.ctx,source).build(options=['-cl-std=CL1.2'],cache_dir=str(cache))
        self.render=cl.Kernel(program,'render16')
        self.blend=cl.Kernel(program,'blend16')
        _status.update(backend='OpenCL',device=device.name.strip(),vramMiB=device.global_mem_size//1024**2)
    def feather(self,src,radius,invert):
        cl=self.cl
        h,w=src.shape
        if src.nbytes*4>self.safety:return None
        if self.mask_kernels is None:
            code=(ROOT/'native/masks.cl').read_text(encoding='utf8')
            program=cl.Program(self.ctx,code).build(options=['-cl-std=CL1.2'],cache_dir=str(ROOT/'.runtime/cl-cache'))
            self.mask_kernels=cl.Kernel(program,'mask_columns'),cl.Kernel(program,'mask_rows')
        columns,rows=self.mask_kernels
        flags=cl.mem_flags
        a=cl.Buffer(self.ctx,flags.READ_WRITE|flags.COPY_HOST_PTR,hostbuf=src)
        tmp=cl.Buffer(self.ctx,flags.READ_WRITE,src.nbytes*2)
        iw,ih,r=map(np.int32,(w,h,radius))
        scale=np.float32(1/(2*radius+1)**2)
        for i in range(3):
            columns(self.queue,(w,(h+31)//32),None,a,tmp,iw,ih,r,np.int32(invert and i==0))
            rows(self.queue,((w+15)//16,h),None,tmp,a,iw,r,scale)
        out=np.empty_like(src)
        cl.enqueue_copy(self.queue,out,a,is_blocking=True)
        return out
    def read(self,arr):
        if arr is None or not arr.size:return None
        cl=self.cl
        return cl.Buffer(self.ctx,cl.mem_flags.READ_ONLY|cl.mem_flags.COPY_HOST_PTR,hostbuf=np.ascontiguousarray(arr))
    def resident(self,key,a):
        if key in self.cache:
            self.cache.move_to_end(key)
            _status['cacheHits']+=1
            return self.cache[key]
        while self.cache and self.total+a.nbytes>self.limit:
            self.total-=self.cache.popitem(last=False)[1].size
        buf=self.read(a)
        if a.nbytes<=self.limit:
            self.cache[key]=buf
            self.total+=a.nbytes
        _status['cachedMiB']=round(self.total/1024**2,1)
        return buf
    def run(self,master,src,roi,args,packed,base,moving,gate,field,extent,mask,lut,amount,out,layers):
        cl=self.cl
        h,w=src.shape[:2]
        x,y,tw,th=roi
        needed=src.nbytes*(2+(2 if layers else 0))+sum(z.nbytes for z in (gate,field,mask) if z is not None)+(0 if lut is None else lut.nbytes)
        if needed>self.safety:return False
        start=time.perf_counter()
        source=self.resident((master,h,w),src)
        if self.output is None or self.output.size<out.nbytes:self.output=cl.Buffer(self.ctx,cl.mem_flags.READ_WRITE,out.nbytes)
        params=np.array([*args,math.exp2(float(args[0])/2.2),math.exp2(float(args[9])/2.2)-1],dtype=np.float32)
        ints=np.int32
        self.render(self.queue,(tw,th),None,source,ints(w),ints(h),ints(x),ints(y),ints(tw),self.read(params),
                    self.read(packed),ints(base),ints(moving),ints(len(packed)),self.read(gate),self.read(field),*map(ints,extent),self.read(mask),
                    self.read(lut),ints(0 if lut is None else len(lut)),np.float32(amount),self.output)
        if layers:
            for over,alpha,opacity,blend in layers():
                self.blend(self.queue,(tw*th,),None,self.output,self.read(over),self.read(alpha),np.float32(opacity),ints(blend))
                # Release per-layer buffers before queuing the next full image.
                if out.nbytes>32*1024**2:self.queue.finish()
        cl.enqueue_copy(self.queue,out,self.output,is_blocking=True)
        _status.update(lastMs=round((time.perf_counter()-start)*1000,2),frames=_status['frames']+1)
        return True
def try_feather(src,radius,invert):
    """A failure in the mask kernel must not disable the colour renderer."""
    global _backend
    device=mode()
    if device=='cpu' or not 1<=radius<=90:return None
    # Do not pay OpenCL cold-start and context memory for a local mask read.
    if device!='gpu' and (_backend is None or src.size<1000000):return None
    with lock:
        if _status['fallback'] or _status.get('maskFallback'):return None
        try:
            if _backend is None:_backend=Renderer()
            return _backend.feather(src,radius,invert)
        except Exception as e:
            _status['maskFallback']=str(e)[:300]
            log.warning('OpenCL mask unavailable, using C++: %s',e)
            return None

def try_render(*args):
    global _backend
    if mode()=='cpu' or _status['fallback']:return False
    with lock:
        if _status['fallback']:return False
        try:
            if _backend is None:_backend=Renderer()
            return _backend.run(*args)
        except Exception as e:
            _status.update(backend='CPU',fallback=str(e)[:450])
            log.warning('OpenCL unavailable, CPU fallback: %s',str(e))
            _backend=None
            return False
