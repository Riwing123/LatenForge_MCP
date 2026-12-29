"""Start an isolated, disposable two-photo studio. No writes to the demo project."""
import os,runpy,shutil
from pathlib import Path
from photocore import Studio
source=Studio()
base=Path(source.request('doctor')['project'])
rows=source.docs()
assert len(rows)>=2
qa=base.parents[1]/'.runtime/Qa.pcore'
assert qa!=base
os.environ.update(PHOTOCORE_PROJECT=str(qa),PHOTOCORE_PORT='7927')
from app.media import CACHE,blob
from app.state import add
for index in (1,0):
    d=source.get(rows[index]['id'])['meta']
    k=d['master']
    if not blob(k).exists():os.link(base/'objects'/blob(k).name,blob(k))
    for ext in ('hq1.npz','face.json'):
        p=base/'cache'/(k+'.'+ext)
        if p.is_file():shutil.copyfile(p,CACHE/p.name)
    add(d)
runpy.run_module('app.server',run_name='__main__')
