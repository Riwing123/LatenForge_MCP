"""Start only the local studio. No browser or startup registration in --no-browser mode."""
import sys,os,subprocess,time,webbrowser,json,http.client
from pathlib import Path
from photocore import Studio
root=Path(__file__).resolve().parents[1]
runtime=root/'.runtime'
runtime.mkdir(exist_ok=True)
def ready():
    c=http.client.HTTPConnection('127.0.0.1',7926,timeout=2)
    try:
        c.request('GET','/health')
        if json.loads(c.getresponse().read())['service']!='PhotoCore':
            raise RuntimeError('Port 7926 is in use')
        return True
    except (ConnectionRefusedError,TimeoutError):return False
    finally:c.close()
if not ready():
    env=dict(os.environ,PHOTOCORE_PORT='7926',PHOTOCORE_PROJECT=str(root/'data/Studio.pcore'),
             PYTHONUTF8='1',TEMP=str(runtime),TMP=str(runtime))
    with (runtime/'server.log').open('wb') as out,(runtime/'server.err').open('wb') as err:
        server=subprocess.Popen([sys.executable,'-m','app.server'],cwd=root,env=env,stdout=out,stderr=err,
                                stdin=subprocess.DEVNULL,creationflags=subprocess.CREATE_NO_WINDOW)
    until=time.monotonic()+45
    while not ready():
        if server.poll() is not None or time.monotonic()>until:sys.exit('Start failed, see .runtime/server.err')
        time.sleep(.3)
if Path(Studio(7926).request('doctor')['project']).resolve()!=root/'data/Studio.pcore':
    sys.exit('A different studio is using port 7926.')
print('http://127.0.0.1:7926/')
if '--no-browser' not in sys.argv:webbrowser.open('http://127.0.0.1:7926/')
