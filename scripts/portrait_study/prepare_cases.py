"""Prepare local, non-distributed research cases. Do not import into the user's library."""
import os
from pathlib import Path
import json
import tempfile

import cv2 as cv
import numpy as np

from .sources import samples, cache_file, decode, ROOT

STORE=ROOT/'.runtime'/'portrait-v4'/'cases'
MASKS=('background','hair','body','face','clothes','accessories')
PICKS={
    'neutral_front':['frl001','frl002','frl003','frl004','frl005','frl008','frl014','frl022'],
    'smiling_front':['frl002','frl004','frl006','frl008'],
    'neutral_left_3quarter':['frl001','frl004','frl008','frl014','frl009'],
    'neutral_right_3quarter':['frl003','frl005'],
    'neutral_left_profile':['frl006'],
    'neutral_right_profile':['frl002'],
    'diffuse':['imm03','imm07'],
    'spot':['imm03','imm07'],
    'turn_r':['imm03'],
    'outfit':['fp'+n for n in ('c87fb99e4cbb5a408e8fa1f4d86f9204','c4495c86c19fedfdf2fefb74d43fdd6d',
                                '0a45b6b033bf0077a15f484e98f3dbfe','a81789ee4548b9ea8aafde83cc5eaccc')]
}


def build():
    from app import vision
    from app.media import put
    from app.portrait_axes import face_axes
    from app.portrait_recipes import face_recipes,pose_recipes
    STORE.mkdir(parents=True,exist_ok=True)
    index=[]
    for g,v,z,path in samples():
        if g not in PICKS.get(v,[]):continue
        kind='pose' if v=='outfit' else 'face'
        with np.load(cache_file(g,v),allow_pickle=False) as data:
            if kind not in data:continue
            p=data[kind].astype(float)
            if kind=='face':p=p[:,:2]
        key=v+'-'+str(PICKS[v].index(g)+1)
        file=STORE/(key+'.npz')
        if not file.exists():
            rgb=cv.cvtColor(decode(z,path),cv.COLOR_BGR2RGB)
            m=vision.mp_data(put(rgb.astype('uint16')*257),'portrait_masks')
            # No auxiliary paths or pickled data are stored in a case.
            np.savez_compressed(file,rgb=rgb,p=p,**{k:np.rint(255*m[k]).astype('uint8') for k in MASKS})
        with np.load(file,allow_pickle=False) as data:
            rgb,p=data['rgb'],data['p']
            masks={k:data[k].astype('float32')/255 for k in MASKS}
        h,w=rgb.shape[:2]
        if kind=='face':
            geometry=face_axes(p,w,h,cv.cvtColor(rgb,cv.COLOR_RGB2GRAY))
            book=face_recipes(geometry,p,w,h,masks)
            mid=(p[10]+p[152])*.5
            extent=np.linalg.norm(p[10]-p[152])
            span=min(h,w,int(extent*1.57))
            crop=[int(np.clip(mid[0]-.5*span,0,w-span)),int(np.clip(mid[1]-.52*span,0,h-span)),span,span]
        else:
            book=pose_recipes(p,w,h,masks)
            crop=[0,0,w,h]
        ids=[k for k,r in book.items() if 'both' in r]
        if not ids:continue
        index.append(dict(key=key,subject=g if kind=='face' else key,kind=kind,view=v,ids=ids,crop=crop))
        print(key,len(ids),flush=True)
    (STORE/'index.json').write_text(json.dumps(index,ensure_ascii=False,indent=1),'utf8')
    print(len(index),'cases,',len(set.union(*(set(k['ids']) for k in index))),'controls')


if __name__=='__main__':
    with tempfile.TemporaryDirectory() as temp:
        os.environ['PHOTOCORE_PROJECT']=str(Path(temp)/'Cases.pcore')
        build()
