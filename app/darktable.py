"""One isolated scratch library per develop. Work on a private copy even if an
upstream build writes sidecars. Never share config or database with the desktop."""
import os, json, shutil, sys, subprocess, tempfile, threading
from pathlib import Path

BASE=Path(__file__).resolve().parents[1]
BIN=BASE/'.runtime/darktable/app/bin'
EXE=BIN/'darktable-mcp.exe'
DT=BASE/'.runtime/dtwork'
lock=threading.RLock()
diagnostic={'status':'idle'}
def develop(path:Path,target:Path,stack=None,xmp=None):
    import time
    with lock:
        gpu=os.environ.get('PHOTOCORE_DEVICE','auto').lower()!='cpu'
        start=time.monotonic()
        reason=''
        for use_cl in ([True,False] if gpu else [False]):
            try:
                result=_develop(path,target,stack,xmp,use_cl)
            except (ValueError,OSError) as error:
                if not use_cl:raise
                reason=str(error)[:220]
                (DT/'gpu-failure.log').write_bytes((DT/'worker.log').read_bytes())
                target.unlink(missing_ok=True)
                continue
            log=(DT/'worker.log').read_text(encoding='utf8',errors='ignore')
            used=use_cl and any(k in log.lower() for k in ('[opencl_profiling] spent','on gpu','processed on device','opencl device #0 used','on device 0','pixelpipe on gpu'))
            diagnostic.update(status='OpenCL' if used else ('CPU' if not use_cl else 'OpenCL requested'),
                              seconds=round(time.monotonic()-start,3),fallback=reason)
            return result
def _develop(path:Path,target:Path,stack,xmp,use_cl):
    with lock:
        DT.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=DT) as tmp:
            folder=Path(tmp)
            for d in ('config','cache','tmp'): (folder/d).mkdir()
            (folder/'config/darktablerc').write_text('plugins/imageio/format/tiff/bpp=16\nplugins/imageio/format/tiff/compress=0\nwrite_sidecar_files=on import\n')
            src=folder/('photo'+path.suffix.lower())
            shutil.copyfile(path,src)
            side=Path(str(src)+'.xmp')
            if xmp:shutil.copyfile(xmp,side)
            flags=['-d','opencl','-d','perf','--conf','opencl=true'] if use_cl else ['--disable-opencl']
            kernel_cache=DT/'kernel-cache'
            kernel_cache.mkdir(exist_ok=True)
            cmd=[str(EXE),'--core','--library',str(folder/'config/library.db'),'--configdir',str(folder/'config'),'--cachedir',str(kernel_cache),
             '--tmpdir',str(folder/'tmp'),*flags,'--conf','write_sidecar_files=on import',
             '--conf','plugins/imageio/format/tiff/bpp=16','--conf','plugins/imageio/format/tiff/compress=0']
            log=open(DT/'worker.log','wb')
            proc=subprocess.Popen(cmd,cwd=BIN,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=log,
                                  creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
            timer=threading.Timer(180,proc.kill)
            timer.start()
            def request(idx,method,params):
                msg=dict(jsonrpc="2.0",method=method,params=params)
                if idx is not None: msg['id']=idx
                proc.stdin.write(json.dumps(msg).encode()+b'\n')
                proc.stdin.flush()
                if idx is None: return
                while True:
                    line=proc.stdout.readline()
                    if not line: raise ValueError(f'darktable 接口退出 ({proc.poll()})，查看 .runtime/dtwork/worker.log')
                    if __name__=='__main__': print(repr(line[:200]),flush=True)
                    if line.lstrip().startswith(b'{'):
                        resp=json.loads(line)
                        if resp.get('id')==idx: break
                if 'error' in resp: raise ValueError(str(resp['error']))
                result=resp.get('result',{})
                if result.get('isError'): raise ValueError(str(result.get('content'))[:400])
                return result
            def tool(idx,name,**kwargs):
                r=request(idx,'tools/call',dict(name=name,arguments=kwargs))
                message=r['content'][0].get('text','{}')
                try: return json.loads(message)
                except ValueError:return message
            try:
                hello=request(1,'initialize',dict(protocolVersion='2025-06-18',capabilities={},clientInfo={'name':'PhotoCore','version':'0.1'}))
                request(None,'notifications/initialized',{})
                imported=tool(2,'import_images',paths=[str(src)])
                if __name__=='__main__': print(hello,imported,flush=True)
                inp={'imgid':imported['images'][0]['imgid']}
                if stack: tool(3,'render',input=inp,width=512,height=512,stack=stack)
                out=folder/'master.ppm'
                answer=tool(4,'export_images',input=inp,format='ppm',out_path=str(out))
                if __name__=='__main__': print(answer,flush=True)
                if not out.is_file(): raise ValueError('darktable 导出失败 '+str(answer)[:300])
                shutil.move(out,target)
            finally:
                proc.stdin.close()
                try: proc.wait(8)
                except subprocess.TimeoutExpired: proc.kill();proc.wait()
                timer.cancel()
                proc.stdout.close();log.close()
            if not side.is_file() or side.stat().st_size<100:
                raise ValueError('未找到 darktable 显影配方')
            return side.read_bytes()
if __name__=='__main__':
    develop(Path(sys.argv[1]),BASE/'.runtime/dt-test.ppm',[dict(operation='exposure',params=dict(exposure=0.2))])
