"""Load cached regression images without creating working documents."""
from functools import lru_cache
import json

import cv2 as cv
import numpy as np

from app import icc, warp
from app.portrait import FEATURES
from app.portrait_assets import transient
from app.portrait_atlas import BANK, calibrated
from app.portrait_axes import Setting, face_axes, freeze
from app.portrait_fx import paint
from app.portrait_recipes import pose_recipes, face_recipes

CASES=BANK.parent/'cases'


@lru_cache(1)
def cases():
    data=[]
    for name in ('index.json','editorial.json'):
        index=CASES/name
        if index.is_file():
            data.extend(json.loads(index.read_text('utf8')))
    return {r['key']:r for r in data if r['key'].replace('_','').replace('-','').isalnum()
            and (CASES/(r['key']+'.npz')).is_file()}


def validate(sample,uid,level):
    case=cases().get(sample)
    f=FEATURES.get(uid)
    if not case or not f or uid not in case['ids']:raise ValueError('这张样片不支持该项目')
    if level<0 and not f.get('ends'):raise ValueError('该项目没有反向')
    return case


@lru_cache(3)
def load_case(sample):
    case=cases()[sample]
    with np.load(CASES/(sample+'.npz'),allow_pickle=False) as data:
        rgb,p=data['rgb'],data['p']
        masks={k:data[k].astype('float32')/255 for k in data.files if k not in ('rgb','p')}
    h,w=rgb.shape[:2]
    if case['kind']=='face':
        base=face_axes(p,w,h,cv.cvtColor(rgb,cv.COLOR_RGB2GRAY))
        book=face_recipes(base,p,w,h,masks)
    else:book=pose_recipes(p,w,h,masks)
    a=calibrated(book,p,w,h,case['kind'])
    return a,icc.convert(rgb,'srgb','linear-rec2020',np.float32),{},p


def render_case(sample,uid,level,amount,detail):
    """Same frozen axes, pixel shaders and inverse resampler as production."""
    from app.pixels import _local
    case=validate(sample,uid,level)
    book,source,pool,_=load_case(sample)
    h,w=source.shape[:2]
    x,y,r,b=case['crop']
    if level==0:return source[y:y+b,x:x+r]
    meta=dict(w=w,h=h)
    with transient(pool):
        setting=Setting(id=uid,side='both',person=0,value=level)
        axis=freeze(setting,book[uid]['both'],(amount/100,detail/100))
        axes=[axis]
        state=dict(axes=axes,points=[],warp=None)
        packed,base,moving,gate,field=warp.compile_motion(state,meta,w,h,(x,y,r,b))
        img=paint(source,axes,w,h,meta)
        if field is None:return img[y:y+b,x:x+r]
        fx,fy,flow=field
        return _local(None,img,(x,y,r,b),0,0,packed,base,moving,gate,flow,
                      (fx,fy,flow.shape[1],flow.shape[0]),None)
