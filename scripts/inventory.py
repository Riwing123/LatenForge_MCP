"""Read image paths only. Local inventory, no media is opened."""
import os, collections, json, sys
from pathlib import Path
raw='arw cr2 cr3 nef nrw raf rw2 orf pef dng srw'.split()
exts=set(raw+'jpg jpeg tif tiff heic hif png webp psd'.split())
def scan(root,target):
    root=Path(root).resolve()
    count=collections.Counter()
    dirs=collections.defaultdict(collections.Counter)
    samples=collections.defaultdict(list)
    errors=[]
    for folder,children,files in os.walk(root,onerror=lambda e: errors.append(e.errno)):
        children[:]=[d for d in children if d.lower() not in {'$recycle.bin','system volume information','node_modules','.git','winsxs','photocore','.venv'} and not os.path.isjunction(os.path.join(folder,d)) and not os.path.islink(os.path.join(folder,d))]
        for f in files:
            e=f.rsplit('.',1)[-1].lower()
            if e in exts:
                count[e]+=1
                dirs[folder][e]+=1
                if e in raw and len(samples[e])<12: samples[e].append(os.path.join(folder,f))
    data=dict(count=count,errors=len(errors),samples=samples,dirs=dirs)
    Path(target).write_text(json.dumps(data,ensure_ascii=False),encoding='utf-8')
if __name__=='__main__':
    for d in sys.argv[1:]: scan(d,d[0]+'.inventory.json')
