"""Start the default studio on demand. Imports stay silent for stdio MCP."""
import argparse,sys,os,subprocess,time,json,http.client
from pathlib import Path
from photocore import Studio
root=Path(__file__).resolve().parents[1]
runtime=root/'.runtime'
def ready():
    # Windows may take just over two seconds to report WSAECONNREFUSED.
    # Only an explicit refusal allows launching another server.
    c=http.client.HTTPConnection('127.0.0.1',7926,timeout=5)
    try:
        c.request('GET','/health')
        info=json.loads(c.getresponse().read())
        if info.get('service')!='PhotoCore':
            raise RuntimeError('Port 7926 is in use')
        if info.get('engine')!='RawTherapee':
            raise RuntimeError('Port 7926 is serving the previous studio. Finish active edits and exports before switching. See docs/rawtherapee.md.')
        return True
    except ConnectionRefusedError:return False
    finally:c.close()
def ensure_studio(*,from_client=False):
    runtime.mkdir(exist_ok=True)
    until=time.monotonic()+45
    # A process-scoped lock handles simultaneous CLI, MCP and desktop starts.
    with (runtime/'launch.lock').open('a+b') as lock:
        if os.name=='nt':
            import msvcrt
            lock.seek(0)
            while True:
                try:msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1);break
                except OSError:
                    if time.monotonic()>until:raise TimeoutError('Studio launch timed out')
                    time.sleep(.15)
        if not ready():
            env=dict(os.environ,PHOTOCORE_PORT='7926',PHOTOCORE_PROJECT=str(root/'data/Studio-RT.pcore'),
                     PYTHONUTF8='1',TEMP=str(runtime),TMP=str(runtime))
            # A quiet batch client only opts out for its own requests.
            if from_client:env.pop('PHOTOCORE_AUTO_UI',None)
            python=root/'.venv/Scripts/python.exe'
            with (runtime/'server.log').open('wb') as out,(runtime/'server.err').open('wb') as err:
                server=subprocess.Popen([str(python) if python.is_file() else sys.executable,'-m','app.server'],
                    cwd=root,env=env,stdout=out,stderr=err,stdin=subprocess.DEVNULL,
                    creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
            while not ready():
                if server.poll() is not None or time.monotonic()>until:
                    raise RuntimeError('Start failed, see .runtime/server.err')
                time.sleep(.25)
        if Path(Studio(7926).request('doctor')['project']).resolve()!=root/'data/Studio-RT.pcore':
            raise RuntimeError('A different studio is using port 7926.')

def main(argv=None):
    parser=argparse.ArgumentParser(description='Start the local studio without opening a browser.')
    mode=parser.add_mutually_exclusive_group()
    mode.add_argument('--browser',action='store_true',help='Open the system browser once on manual startup.')
    mode.add_argument('--no-browser',action='store_true',help='Start without opening a browser (default).')
    args=parser.parse_args(argv)
    ensure_studio()
    url='http://127.0.0.1:7926/'
    print(url)
    if args.browser:
        import webbrowser
        webbrowser.open(url)

if __name__=='__main__':main()
