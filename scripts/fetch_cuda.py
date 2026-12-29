"""Download the pinned Windows wheels with independent HTTPS retries. No system changes."""
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import sys,subprocess,json,hashlib
root=Path(__file__).resolve().parents[1]
manifest=json.loads((root/'scripts/cuda-windows.json').read_bytes())
cache=root/'.runtime/cuda-wheels'
cache.mkdir(exist_ok=True,parents=True)
def get(url,dest):
    if not url.startswith(('https://files.pythonhosted.org/','https://pypi.org/')):raise ValueError('Not a PyPI host')
    subprocess.run(['curl.exe','-fLsS','--connect-timeout','15','--max-time','480','--retry','6','--retry-delay','1','--retry-all-errors',url,'-o',str(dest)],check=True)
def fetch(requirement):
    name=requirement.split('==')[0]
    wheel=manifest[requirement.strip()]
    dst=cache/Path(wheel['filename']).name
    def valid():
        if not dst.exists() or dst.stat().st_size!=wheel['size']:return False
        with dst.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()==wheel['sha256']
    print(name,wheel['size'],flush=True)
    if not valid():
        if '--check-only' in sys.argv:raise ValueError('Missing or corrupt wheel: '+name)
        get(wheel['url'],dst)
    if not valid():raise ValueError('Failed verification '+name)
    print('verified',name,flush=True)
    return str(dst)
if __name__=='__main__':
    with ThreadPoolExecutor(3) as pool:files=list(pool.map(fetch,(root/'requirements.cuda.txt').read_text().splitlines()))
    if '--check-only' in sys.argv:sys.exit(0)
    subprocess.run([sys.executable,'-m','pip','install','--no-deps','--no-index','--target',str(root/'.runtime/cuda'),*files],check=True)
