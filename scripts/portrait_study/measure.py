"""Read-only per-photo measurement. The public report contains aggregate results only."""
import json
from collections import Counter

import cv2 as cv
import numpy as np

from .appearance import face_appearance
from .body import body
from .geometry import face_geometry, length, profile
from .probes import NOMINAL, Trial
from .sources import DATA, cache_file, decode, samples, verify

OBS = DATA / 'observations.json'


def measure(group, view, z, path):
    t = Trial(group,view)
    with np.load(cache_file(group,view),allow_pickle=False) as arr:
        p,pose = arr.get('face'),arr.get('pose')
        if view.endswith('profile'):
            profile(decode(z,path),view,t)
            return t
        if 'mask' not in arr:
            return t
        image = decode(z,path)
        h,w = image.shape[:2]
        mask = cv.resize(arr['mask'].squeeze(),(w,h),interpolation=cv.INTER_NEAREST)
        lab = cv.cvtColor(image.astype(np.float32)/255,cv.COLOR_BGR2Lab)
        if view=='outfit':
            if pose is not None:
                body(t,pose,p,mask,lab)
            return t
        if p is None or not np.isfinite(p).all():
            return t
        d = lambda a,b: length(p[a]-p[b])
        D = d(234,454)
        if D<130 or min(p[:,0])<0 or max(p[:,0])>=w or min(p[:,1])<0 or max(p[:,1])>=h:
            return t
        frontal = '3quarter' not in view and not view.startswith('turn_')
        face_geometry(t,image,p,mask,frontal)
        if frontal:
            t.geometry.update(height=d(10,152)/D,jaw=d(172,397)/D,
                              eye=(d(33,133)+d(263,362))/(2*D),nose=d(98,327)/D,
                              mouth=d(61,291)/D)
            if view=='neutral_front':
                points = z.read(path[:-4]+'.tem').decode().splitlines()
                annotated = np.array([list(map(float,row.split())) for row in points[1:190]])
                # Independent template: outer/inner eye corners and mouth corners.
                for label,mesh,manual in [('eyeError',[33,133,362,263],[18,22,23,27]),
                                          ('lipError',[61,291],[87,93])]:
                    t.geometry[label] = float(np.linalg.norm(p[mesh]-annotated[manual],axis=1).mean()/D)
            colour = np.ptp(image[::8,::8],axis=2).mean() > 2
            face_appearance(t,lab,p,mask,colour)
    return t


def main():
    verify()
    cv.setNumThreads(1)
    observations = []
    for i,source in enumerate(samples()):
        t = measure(*source)
        observations.append(vars(t))
        if i%250==0:
            print(i,flush=True)
    counts = Counter(k for t in observations for k in t['features'])
    print('Missing',set(NOMINAL)-counts.keys(),'number of features',len(counts))
    print('Least sampled',counts.most_common()[-15:])
    OBS.write_text(json.dumps(observations,ensure_ascii=False,allow_nan=False),encoding='utf8')


if __name__=='__main__':
    main()
