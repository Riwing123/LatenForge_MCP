from app.state import add, get
from app.media import ROOT,proxy,encode,json
for i in range(len(json.loads((ROOT/".runtime/initial.json").read_text()))):
    doc=add(json.loads((ROOT/f'.runtime/meta{i}.json').read_text(encoding='utf8')))
    m=get(doc)['meta']
    print(m['name'],doc,proxy(m['master'],1600).shape,flush=True)
    proxy(m['master'],200)
