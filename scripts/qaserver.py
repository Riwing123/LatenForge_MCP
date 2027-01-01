"""Start an isolated, disposable two-photo studio. No writes to the demo project."""
import os,runpy,shutil,time
from pathlib import Path
from photocore import Studio
source=Studio()
base=Path(source.request('doctor')['project'])
rows=source.docs()
assert len(rows)>=2
qa=base.parents[1]/'.runtime/Qa-RT.pcore'
assert qa!=base
os.environ.update(PHOTOCORE_PROJECT=str(qa),PHOTOCORE_PORT='7927')
from app.media import CACHE,blob
from app.state import add
from app import dispatch

# Never start a paid Codex turn from an automated edit test. This consumer
# talks to the QA server over exactly the same authenticated SDK as a real turn.
def qa_delivery(key,thread,port):
    if port!=7927:return 'failed'
    # The concurrent browser test holds each simulated conversation after
    # claim so it can inspect both running jobs and choose their finish order.
    hold=qa/f'hold-{thread}'
    if thread!='30c11a9f-c298-4504-a10d-e7063654b739' and not hold.is_file():return 'failed'
    client=Studio(port,thread=thread)
    if Path(client.request('doctor')['project']).resolve()!=qa:return 'failed'
    item=client.next_event(key=key)
    if not item:return 'finished'
    if item['preset']!='soft' or item['prompt']:
        client.finish(item,'Unexpected QA request','failed')
        return 'finished'
    if hold.is_file():
        until=time.monotonic()+60
        while hold.is_file():
            if time.monotonic()>=until:
                client.finish(item,'QA wait timed out','failed')
                return 'finished'
            time.sleep(.05)
    else:time.sleep(.35)
    client.apply_event(item,{'patch':{'develop':{'exposure':.12}}},f"QA · auto receipt V{item['rev']}")
    return 'finished'

dispatch.deliver=qa_delivery
os.environ.pop('PHOTOCORE_CODEX_THREAD',None)
for index in (1,0):
    d=source.get(rows[index]['id'])['meta']
    k=d['master']
    for key in filter(None,[k,(d.get('rt') or {}).get('wide'),d['info'].get('wide')]):
        if not blob(key).exists():os.link(base/'objects'/blob(key).name,blob(key))
    if d.get('rt'):
        recipe=d['rt']['recipe']+'.pp3'
        (qa/'develop').mkdir(exist_ok=True)
        shutil.copyfile(base/'develop'/recipe,qa/'develop'/recipe)
    for ext in ('hq1.npz','face.json'):
        p=base/'cache'/(k+'.'+ext)
        if p.is_file():shutil.copyfile(p,CACHE/p.name)
    add(d)
runpy.run_module('app.server',run_name='__main__')
