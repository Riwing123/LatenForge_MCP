"""Opt-in execution regression on the local research photos, no saved edits.

Use cached landmarks from the study, real segmentation and source pixels.
An adjustment passes if a suitable view produces a finite nonzero response.
This is neither an aesthetic rating nor cross-application equivalence.
"""
from collections import Counter
import os
from pathlib import Path
from tempfile import TemporaryDirectory

import cv2 as cv
import numpy as np
from pydantic import TypeAdapter

from .sources import cache_file, decode, samples


def check():
    from app import icc, vision
    from app.media import put
    from app.portrait import FEATURES
    from app.portrait_axes import Axis, Setting, face_axes, freeze
    from app.portrait_flow import grids
    from app.portrait_fx import paint
    from app.portrait_recipes import face_recipes, pose_recipes
    from app.portrait_atlas import calibrated
    schema = TypeAdapter(Axis)
    seen = set()
    part = Counter()
    examples = Counter()
    for group,view,z,path in samples():
        key = 'pose' if view=='outfit' else 'face'
        if examples[view]>=12 or not cache_file(group,view).exists():continue
        with np.load(cache_file(group,view),allow_pickle=False) as data:
            if key not in data:continue
            p = (data[key] if key=='pose' else data[key][:,:2]).astype(float)
        remaining = {uid for uid in set(FEATURES)-seen
                     if (FEATURES[uid]['category']=='body')==(key=='pose')}
        if not remaining:continue
        if remaining=={'face.profile'} and 'front' in view:continue
        bgr = decode(z,path)
        h,w = bgr.shape[:2]
        # Scan cheaply before running segmentation on a candidate view.
        def recipes(masks):
            if key=='pose':return pose_recipes(p,w,h,masks)
            return face_recipes(face_axes(p,w,h),p,w,h,masks)
        if not remaining.intersection(recipes(None)):continue
        examples[view]+=1
        k = min(1,1200/max(w,h))
        rgb = cv.resize(bgr,(round(w*k),round(h*k)),interpolation=cv.INTER_AREA)[:,:,::-1].astype('uint16')*257
        masks = vision.mp_data(put(rgb),'portrait_masks')
        lin = icc.convert(rgb,'srgb','linear-rec2020',np.float32)
        book = calibrated(recipes(masks),p,w,h,key)
        new = 0
        for uid in sorted(remaining.intersection(book)):
            sides=book[uid]
            side='both' if 'both' in sides else next(iter(sides))
            controls=[]
            for level in (35,90):
                r=freeze(Setting(id=uid,person=0,value=level,side=side),sides[side])
                a=schema.validate_python(r).model_dump(mode='json')
                total=0.
                for _,_,_,flow in grids([a]):
                    assert np.isfinite(flow).all(),uid
                    total+=float(np.abs(flow).sum())
                if a.get('paints'):
                    frame=paint(lin,[a],lin.shape[1],lin.shape[0],dict(w=w,h=h))
                    assert np.isfinite(frame).all(),uid
                    total+=float(np.abs(frame-lin).sum())
                controls.append(total)
            if controls[0]>0 and controls[1]>controls[0]:
                seen.add(uid)
                new+=1
                part[FEATURES[uid]['category']]+=1
        if new:print(view,'new',new,'total',len(seen),flush=True)
        if seen==FEATURES.keys():break
    print(dict(examples),dict(part))
    assert seen==FEATURES.keys(),sorted(set(FEATURES)-seen)
    print('PASS',len(seen),'controls at two strengths')


if __name__=='__main__':
    with TemporaryDirectory() as temp:
        os.environ['PHOTOCORE_PROJECT']=str(Path(temp)/'Check.pcore')
        check()
