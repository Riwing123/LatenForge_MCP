"""Private to the isolated script process. No untrusted HTTP input is code."""
from collections import OrderedDict
from pathlib import Path
from time import perf_counter
import ctypes as ct
import os, shutil, subprocess, tempfile
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
NATIVE = ROOT/'native'
MIB = 1024**2


class Cpp:
    name = 'C++'
    limit = 144*MIB
    def __init__(self, source, planes, dtype):
        # The worker owns its private current directory. Never reuse a DLL
        # found in a project or let one algorithm share code with another.
        compiler = shutil.which('g++') or shutil.which('clang++')
        if not compiler:
            raise RuntimeError('No C++ compiler for native fallback')
        self.planes = planes
        # The parent reclaims the worker directory after Windows unloads
        # the DLL when this process exits.
        self.scratch = tempfile.TemporaryDirectory(dir=Path.cwd() if Path.cwd()!=ROOT else ROOT/'.runtime',
                                                   ignore_cleanup_errors=True)
        work = Path(self.scratch.name).resolve()
        (work/'program.h').write_text(source,encoding='utf8')
        output = work/('effect.dll' if os.name=='nt' else 'effect.so')
        args = [compiler,'-std=c++17','-O3','-ffp-contract=off','-fno-math-errno','-shared',
                '-DPC_PLANES='+str(planes),'-DPC_PIXEL='+('float' if dtype==np.float32 else 'uint16_t'),
                '-I',str(work),str(NATIVE/'effect.cpp'),'-o',str(output)]
        args += ['-static-libstdc++','-static-libgcc'] if os.name=='nt' else ['-fPIC']
        for omp in (['-fopenmp'],[]):
            r = subprocess.run(args+omp,stdin=subprocess.DEVNULL,capture_output=True,timeout=20,
                               creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
            if r.returncode==0:break
        else:raise RuntimeError(r.stderr.decode(errors='replace')[-280:])
        if os.name=='nt':
            with os.add_dll_directory(str(Path(compiler).parent)):
                self.lib = ct.CDLL(str(output))
        else:self.lib = ct.CDLL(str(output))
        self.lib.prepare_tile.argtypes = [ct.c_void_p]*3+[ct.c_int]*7
        self.lib.apply_tile.argtypes = [ct.c_void_p]*3+[ct.c_int]
        self.lib.prepare_tile.restype = self.lib.apply_tile.restype = None

    def prepare(self, src, aux, geometry):
        h,w = src.shape[:2]
        data = np.empty((h,w,self.planes),np.float32)
        self.lib.prepare_tile(src.ctypes.data,aux.ctypes.data,data.ctypes.data,*geometry,w,h,aux.shape[2])
        return data

    def apply(self, data, values, result):
        self.lib.apply_tile(data.ctypes.data,values.ctypes.data,result.ctypes.data,result.size//3)


class OpenCL:
    def __init__(self, source, planes, dtype):
        import pyopencl as cl
        target = os.getenv('PHOTOCORE_OPENCL_DEVICE','').lower()
        devices = [d for p in cl.get_platforms() for d in p.get_devices()
                   if d.type & cl.device_type.GPU and target in d.name.lower()]
        if not devices:raise RuntimeError('No OpenCL GPU')
        device = max(devices,key=lambda d:d.global_mem_size)
        self.name = 'OpenCL / '+device.name.strip()
        self.limit = min(192*MIB,device.global_mem_size//24)
        self.planes = planes
        self.cl = cl
        self.context = cl.Context([device])
        self.queue = cl.CommandQueue(self.context)
        pixel = 'float' if dtype==np.float32 else 'ushort'
        prefix = ('#pragma OPENCL FP_CONTRACT OFF\n#define PC_GLOBAL __global\n#define PC_FN inline\n'
                  f'#define PC_PLANES {planes}\ntypedef {pixel} pixel_t;\n')
        code = prefix+source+'\n'+(NATIVE/'effect.cl').read_text(encoding='utf8')
        self.program = cl.Program(self.context,code).build(options=['-cl-std=CL1.2'])
        self.pre = cl.Kernel(self.program,'prepare_tile')
        self.mix = cl.Kernel(self.program,'apply_tile')
        self.output = self.params = None

    def prepare(self, src, aux, geometry):
        cl = self.cl
        h,w = src.shape[:2]
        def upload(a):
            return cl.Buffer(self.context,cl.mem_flags.READ_ONLY|cl.mem_flags.COPY_HOST_PTR,hostbuf=a)
        data = cl.Buffer(self.context,cl.mem_flags.READ_WRITE,w*h*self.planes*4)
        self.pre(self.queue,(w,h),None,upload(src),upload(aux),data,
                 *map(np.int32,(*geometry,w,h,aux.shape[2])))
        return data

    def apply(self, data, values, result):
        cl = self.cl
        if self.output is None or self.output.size<result.nbytes:
            self.output = cl.Buffer(self.context,cl.mem_flags.WRITE_ONLY,result.nbytes)
        if self.params is None:
            self.params = cl.Buffer(self.context,cl.mem_flags.READ_ONLY,values.nbytes)
        upload = cl.enqueue_copy(self.queue,self.params,values,is_blocking=False)
        self.mix(self.queue,(result.size//3,),None,data,self.params,self.output)
        cl.enqueue_copy(self.queue,result,self.output,is_blocking=True)


class Effect:
    """Only parameter-independent features go in the bounded tile cache."""
    def __init__(self, spec, dtype):
        self.dtype = dtype
        self.planes = spec['features']
        self.names = tuple(spec['params'])
        self.aux = spec.get('prepare')
        self.source = spec['program']
        if not (type(self.planes) is int and 1<=self.planes<=64 and 1<=len(self.names)<=128):
            raise ValueError('Invalid native effect layout')
        self.cache = OrderedDict()
        self.total = self.prepared = self.hits = self.frames = self.processed = 0
        self.fallback = ''
        self.backend = None
        if os.getenv('PHOTOCORE_DEVICE','auto').lower()!='cpu':
            try:self.backend = OpenCL(self.source,self.planes,dtype)
            except Exception as exc:self.fallback = str(exc)[:240]
        if self.backend is None:self.backend = Cpp(self.source,self.planes,dtype)

    def run(self, image, thumb, params, job):
        if (image is not None and image.dtype!=self.dtype) or set(self.names)!=set(params):
            raise ValueError('Native effect parameter names or precision changed')
        values = np.asarray([params[n] for n in self.names],np.float32)
        if not np.isfinite(values).all():raise ValueError('Invalid control')
        start = perf_counter()
        try:out = self.tiles(image,thumb,values,job)
        except Exception as exc:
            if not isinstance(self.backend,OpenCL):raise
            self.fallback = str(exc)[:240]
            self.cache.clear()
            self.total = 0
            self.backend = Cpp(self.source,self.planes,self.dtype)
            out = self.tiles(image,thumb,values,job)
        self.frames += 1
        return out,dict(backend=self.backend.name,frames=self.frames,hits=self.hits,
            prepared=self.prepared,pixels=self.processed,cachedMiB=round(self.total/MIB,2),
            resident=self.resident,controlsOnly=job['reuse'],
            lastMs=round(1000*(perf_counter()-start),2),fallback=self.fallback)

    def tiles(self, image, thumb, values, job):
        w,h = job['size']
        x0,y0 = job['origin']
        left,top,width,height = job['rect']
        limit = self.backend.limit
        result = np.empty((height,width,3),self.dtype)
        footprint = 0
        step = job['step']
        pad = job['halo']
        for y in range(top//step*step,top+height,step):
            for x in range(left//step*step,left+width,step):
                tw,th = min(step,w-x),min(step,h-y)
                footprint += tw*th*self.planes*4
                key = (job['key'],w,h,x,y,tw,th)
                data = self.cache.get(key)
                if data is None:
                    if image is None:raise ValueError('Retained tile was evicted')
                    ox,oy = max(0,x-pad),max(0,y-pad)
                    block = image[oy-y0:y+th+pad-y0,ox-x0:x+tw+pad-x0]
                    roi = np.s_[y-oy:y-oy+th,x-ox:x-ox+tw]
                    src = np.ascontiguousarray(block[roi])
                    if src.shape!=(th,tw,3):raise ValueError('Missing input tile')
                    geom = (x,y,w,h)
                    if self.aux:
                        # A Python pre-pass may retain its arguments. Do not
                        # expose the worker's shared memory beyond this request.
                        aux = np.ascontiguousarray(self.aux(block.copy(),roi,geom,
                                                  None if thumb is None else thumb.copy()),np.float32)
                        if aux.ndim!=3 or aux.shape[:2]!=(th,tw) or not 1<=aux.shape[2]<=64:
                            raise ValueError('Incorrect auxiliary planes')
                    else:aux = np.zeros((th,tw,1),np.float32)
                    size = th*tw*self.planes*4
                    while self.cache and self.total+size>limit:
                        old,_ = self.cache.popitem(last=False)
                        self.total -= old[-1]*old[-2]*self.planes*4
                    data = self.backend.prepare(src,aux,geom)
                    if size<=limit:
                        self.cache[key] = data
                        self.total += size
                    self.prepared += 1
                else:
                    self.cache.move_to_end(key)
                    self.hits += 1
                tile = np.empty((th,tw,3),self.dtype)
                self.backend.apply(data,values,tile)
                self.processed += th*tw
                x1,y1 = max(left,x),max(top,y)
                x2,y2 = min(left+width,x+tw),min(top+height,y+th)
                result[y1-top:y2-top,x1-left:x2-left] = tile[y1-y:y2-y,x1-x:x2-x]
        self.resident = footprint<=limit
        return result
