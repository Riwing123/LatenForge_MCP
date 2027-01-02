"""Conservative radial reach vs. independent FRL points, no edited image required."""
from collections import defaultdict
import numpy as np

from .sources import cache_file, holdout, samples


def audit(model):
    # F indices are moving seeds, template points are possible protected neighbours.
    # These records never enter the fit. Use the default (unconditioned) radius.
    records = defaultdict(list)
    for group,view,z,path in samples():
        if view!='neutral_front' or not holdout(group):
            continue
        with np.load(cache_file(group,view)) as data:
            if 'face' not in data:
                continue
            p = data['face']
        lines = z.read(path[:-4]+'.tem').decode().splitlines()[1:190]
        marked = np.array([list(map(float,line.split())) for line in lines])
        d = lambda i,j: float(np.linalg.norm(p[i]-p[j]))
        def check(uid, ids, pins, basis, arm, degrees=False):
            cfg = model['features'][uid]
            gap = float(np.linalg.norm(p[list(ids),None,:]-marked[list(pins)],axis=-1).min())
            amount = cfg['at100']
            travel = arm*(np.deg2rad(amount) if degrees else amount*.01)
            radius = cfg['radius']*basis
            records[uid].append((gap,radius,travel))

        for o,i,tail,peak,head,iris,upper in [(33,133,70,105,107,2,18),(263,362,300,334,336,10,23)]:
            E,B = d(o,i),d(tail,head)
            check('eye.tilt',[o],range(iris,iris+8),E,E,True)
            check('eye.outer',[o],range(iris,iris+8),E,E)
            check('eye.inner',[i],range(iris,iris+8),E,E)
            check('brow.tilt',[tail],range(upper,upper+5),B,B,True)
            check('brow.peak',[peak],range(upper,upper+5),B,B)
        D,L,J = d(234,454),d(61,291),d(172,397)
        check('face.jaw_width',[172,397],[87,93],J,J)
        check('nose.ala',[98,327],range(87,94),D,d(98,327))
        check('mouth.cupid',[0,37,267],range(94,99),L,d(0,13)*.5)
        check('mouth.upper',[0],range(94,99),L,d(0,13))
        check('mouth.lower',[17],range(99,104),L,d(14,17))
    out = ['## 邻近五官的独立标注核验','',
           '仅用伦敦留出组中性正面照，按人工虹膜环、上睑、口角、唇峰或唇缝点测到相邻动点的距离。'
           '双眼和双眉分侧计。按各方向最坏情况，若满档行程加参考过渡宽度达到最近保护点距离则记为一次可能触及。'
           '最后一列在已知该距离时把过渡宽度限到距离的 80%，并按梯度余量同步收敛。'
           '这是离散点上的几何检查，不能推断保护区内所有像素都不受影响。','',
           '| 项目 | 点组数 | 到保护点的中位距离 px | 直接套用可能触及 | 按局部余量限制后可能触及 |',
           '| --- | ---: | ---: | ---: | ---: |']
    for uid,rows in records.items():
        gap,radius,travel = np.array(rows).T
        near = np.minimum(.8*gap,radius)
        hits = np.count_nonzero(radius+travel>=gap)
        guarded = np.count_nonzero(near+np.minimum(travel,.35*near/1.5)>=gap)
        out.append(f'| {uid} | {len(rows)} | {np.median(gap):.2f} | {hits} | {guarded} |')
    return out+['']
