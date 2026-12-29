"""Process-local model runtime. Providers are selected once per server,
sessions are reused under the vision module's inference lock."""
from pathlib import Path
from functools import lru_cache
import sys,os,logging,time
from .compute import mode,ROOT
import numpy as np
log=logging.getLogger('photocore')
providers={'cuda':'CUDAExecutionProvider','dml':'DmlExecutionProvider','cpu':'CPUExecutionProvider'}
stats={}
_dlls=[]
def requested():
    if mode()=='cpu':return 'cpu'
    preference=os.getenv('PHOTOCORE_ORT','auto').lower()
    if preference in providers:return preference
    for key in ('cuda','dml'):
        if (ROOT/'.runtime'/key/'onnxruntime/__init__.py').exists():return key
    return 'cpu'
@lru_cache(1)
def runtime():
    key=requested()
    path=ROOT/'.runtime'/key
    if key!='cpu' and path.is_dir():
        if hasattr(os,'add_dll_directory'):
            for folder in (path/'nvidia').glob('*/bin'):
                _dlls.append(os.add_dll_directory(str(folder)))
        sys.path.insert(0,str(path))
    try:
        import onnxruntime as ort
    except (OSError,ImportError) as e:
        if str(path) not in sys.path:raise
        sys.path.remove(str(path))
        log.warning('GPU runtime not available, using CPU: %s',e)
        import onnxruntime as ort
        key='cpu'
    if key=='cuda' and providers['cuda'] in ort.get_available_providers():
        try:ort.preload_dlls(directory='')
        except Exception as e:log.warning('CUDA preload: %s',e)
    return ort,key
def status():return dict(requested=requested(),sessions={k:v.copy() for k,v in tuple(stats.items())})
def create(name,key,profile=None):
    ort,_=runtime()
    opt=ort.SessionOptions()
    opt.intra_op_num_threads=5;opt.inter_op_num_threads=1
    opt.graph_optimization_level=ort.GraphOptimizationLevel.ORT_ENABLE_BASIC
    opt.execution_mode=ort.ExecutionMode.ORT_SEQUENTIAL
    opt.log_severity_level=3
    if profile is not None:
        opt.enable_profiling=True;opt.profile_file_prefix=str(profile)
    eps=[providers['cpu']]
    if key!='cpu':
        if providers[key] not in ort.get_available_providers():raise RuntimeError('Provider not available: '+key)
        if key=='dml':
            opt.enable_mem_pattern=False
            cfg={'device_id':0}
        else:
            cfg={'device_id':0,'use_tf32':0,'cudnn_conv_algo_search':'HEURISTIC','do_copy_in_default_stream':1,
                 'gpu_mem_limit':{'encoder':2600,'decoder':600,'matte':2400}[name]*1024**2,'arena_extend_strategy':'kSameAsRequested'}
        eps.insert(0,(providers[key],cfg))
    session=ort.InferenceSession(str(ROOT/'models'/(name+'.onnx')),opt,providers=eps)
    if providers[key] not in session.get_providers():raise RuntimeError('Provider failed to initialize: '+key)
    session.disable_fallback()
    return session

class Net:
    def __init__(self,name):
        self.name=name
        self.bound=None
        self.info=stats[name]=dict(runs=0,fallback='',provider='loading')
        t=time.perf_counter()
        ort,key=runtime()
        if key=='dml' and name=='matte':
            key='cpu';self.info['fallback']='ViTMatte-S is incompatible with this DirectML build'
        try:self.net=create(name,key)
        except Exception as e:
            if key=='cpu':raise
            self.fallback(e)
        self.info.update(provider=self.net.get_providers()[0],version=ort.__version__,initMs=round((time.perf_counter()-t)*1000))
    def fallback(self,e):
        self.bound=None
        self.net=None
        self.info.update(provider=providers['cpu'],fallback=str(e)[:360])
        log.warning('%s CPU fallback: %s',self.name,e)
        self.net=create(self.name,'cpu')
    def get_inputs(self):return self.net.get_inputs()
    def decode_cuda(self,data):
        # Keep only the active feature pair on device. Identity works because
        # the single-entry embedding cache owns immutable arrays.
        f,x=data['image_embeddings'],data['interm_embeddings']
        if self.bound is None or f is not self.bound[0] or x is not self.bound[1]:
            ort,_=runtime()
            self.bound=None
            buffers={k:ort.OrtValue.ortvalue_from_numpy(v,'cuda',0) for k,v in
                     [('image_embeddings',f),('interm_embeddings',x)]}
            self.bound=(f,x,buffers)
            self.info.update(embeddingMiB=round((f.nbytes+x.nbytes)/2**20,2))
        else:self.info['embeddingHits']=self.info.get('embeddingHits',0)+1
        bind=self.net.io_binding()
        for k,v in data.items():
            if k in self.bound[2]:bind.bind_ortvalue_input(k,self.bound[2][k])
            else:bind.bind_cpu_input(k,np.ascontiguousarray(v))
        for o in self.net.get_outputs():bind.bind_output(o.name,'cpu')
        self.net.run_with_iobinding(bind)
        return bind.copy_outputs_to_cpu()
    def run(self,outputs,data):
        start=time.perf_counter()
        try:
            if self.name=='decoder' and outputs is None and self.info['provider']==providers['cuda'] and not self.info.get('bindingError'):
                try:result=self.decode_cuda(data)
                except Exception as error:
                    self.info.update(bindingError=str(error)[:240])
                    self.bound=None
                    result=self.net.run(outputs,data)
            else:result=self.net.run(outputs,data)
            if not all(np.isfinite(a).all() for a in result):raise ValueError('推理出现非有限值')
        except Exception as e:
            if self.info['provider']==providers['cpu']:raise
            self.fallback(e)
            result=self.net.run(outputs,data)
        self.info.update(runs=self.info['runs']+1,lastMs=round((time.perf_counter()-start)*1000,2))
        return result
@lru_cache(3)
def session(name):return Net(name)
