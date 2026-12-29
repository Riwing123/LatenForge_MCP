from app.vision import *
from time import perf_counter
from app.media import array,encode
for i in [2,0,1]:
    f=ROOT/f'.runtime/meta{i}.json'
    if not f.exists():continue
    d=json.loads(f.read_text());key=d['master']
    for kind in ('face','pose','person','sam'):
        t=perf_counter()
        try:
            if kind in ('face','pose'):
                a=landmarks(key,kind)
                print(i,kind,len(a),a[0][1] if a else '',round(perf_counter()-t,2),flush=True)
            else:
                asset=sam(key,[[.47,.55,1]]) if kind=='sam' else mp_data(key,'region','person')
                m=array(asset)
                (ROOT/f'.runtime/{i}-{kind}.png').write_bytes(encode(m,'png'))
                print(i,kind,asset,m.shape,m.mean(),round(perf_counter()-t,2),flush=True)
        except Exception as e: print(type(e),repr(e),flush=True)
