"""Read an explicit list of fingerprinted local fixtures. Keep masters under data/."""
from app.media import *
items=json.loads((ROOT/'.runtime/initial.json').read_text())
for i in range(len(items)):
    p=Path(items[i]['Path'])
    dst=ROOT/f'.runtime/meta{i}.json'
    if dst.exists():continue
    try:
        d=import_master(p)
        assert d['hash']==items[i]['Hash'].lower()
        dst.write_text(json.dumps(d),encoding='utf8')
        (ROOT/f'.runtime/preview{i}.jpg').write_bytes(encode(proxy(d['master'],420)))
        print(d['name'],d['w'],d['h'],flush=True)
    except Exception as e:print(p.name,repr(e),flush=True)
