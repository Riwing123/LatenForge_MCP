"""Disposable authenticated studio on a random loopback port."""
import os
import socket
import subprocess
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path
from photocore import Studio, ROOT


@contextmanager
def temporary_studio():
    with tempfile.TemporaryDirectory(dir=ROOT/'.runtime') as folder:
        root=Path(folder)
        project=root/'Library.pcore'
        with socket.socket() as sock:
            sock.bind(('127.0.0.1',0))
            port=sock.getsockname()[1]
        assert port!=7926
        key=ROOT/'.runtime'/f'agent-{port}.key'
        assert not key.exists()
        env=dict(os.environ,PHOTOCORE_PROJECT=str(project),PHOTOCORE_PORT=str(port),PHOTOCORE_AUTO_UI='0')
        server=subprocess.Popen([ROOT/'.venv/Scripts/python.exe','-m','scripts.qa_studio'],cwd=ROOT,env=env,stdin=subprocess.PIPE,
            creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        try:
            client=Studio(port,thread='')
            for _ in range(100):
                if server.poll() is not None:raise RuntimeError('Test server exited')
                try:
                    status=client.request('doctor')
                except (FileNotFoundError,ConnectionRefusedError,TimeoutError):
                    time.sleep(.1)
                    continue
                assert Path(status['project'])==project
                break
            else:raise TimeoutError('Test server not ready')
            yield root,client
        finally:
            # Let FastAPI close its RT and custom workers before TemporaryDirectory
            # reclaims their mapped files and working directories on Windows.
            server.stdin.close()
            try:server.wait(timeout=20)
            except subprocess.TimeoutExpired:
                server.terminate()
                server.wait(timeout=10)
            key.unlink(missing_ok=True)


if __name__=='__main__':
    import sys,threading,uvicorn
    from app.server import app,PORT,APIKEY,keyfile
    assert PORT!=7926 and not keyfile.exists()
    keyfile.write_text(APIKEY)
    service=uvicorn.Server(uvicorn.Config(app,host='127.0.0.1',port=PORT,access_log=False,
                                        proxy_headers=False,timeout_graceful_shutdown=3))
    def shutdown_on_eof():
        sys.stdin.buffer.read()
        service.should_exit=True
    threading.Thread(target=shutdown_on_eof,daemon=True).start()
    service.run()
