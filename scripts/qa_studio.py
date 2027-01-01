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
        server=subprocess.Popen([ROOT/'.venv/Scripts/python.exe','-m','app.server'],cwd=ROOT,env=env,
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
            server.terminate()
            server.wait(timeout=10)
            key.unlink(missing_ok=True)
