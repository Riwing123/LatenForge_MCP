"""Scalar measurements for an offline constrained sweep, no image output."""
import json
import math

import cv2 as cv
import numpy as np

from .sources import ROOT, holdout

NOMINAL = json.loads((ROOT / 'app/portrait_features.json').read_text('utf8'))['features']


def component_width(mask, min_area=4):
    n, _, stats, _ = cv.connectedComponentsWithStats(mask.astype(np.uint8))
    if n <= 1:
        return 0
    sizes = stats[1:]
    good = sizes[sizes[:,4] >= min_area]
    if not len(good):
        return 0
    # Minor half width, area weighted to avoid counting isolated noise peaks.
    return float(np.average(np.min(good[:,2:4],axis=1)/2,weights=good[:,4]))


class Trial:
    def __init__(self, group, view):
        self.group = group
        self.test = holdout(group)
        self.view = view
        self.tags = [view]
        self.features = {}
        self.geometry = {}

    def record(self, uid, gap, scale, note, response, budget):
        key, base = scale
        if min(gap,base) < 1 or response <= 0 or budget <= 0:
            return
        if not all(math.isfinite(v) for v in [gap,base,response,budget]):
            raise ValueError(uid)
        assert uid not in self.features
        self.features[uid] = (key,note,float(gap/base),float(response),float(budget))

    def warp(self, uid, arm, gap, scale, note):
        # Unit response in pixels, expressed as a fraction of the scale.
        # For rotations the arc length is an upper bound on tip displacement.
        factor = math.pi/180 if NOMINAL[uid]['unit']=='°' else .01
        self.record(uid,gap,scale,note,arm*factor/scale[1],1.)

    def photo(self, uid, radius, scale, note, signal, limit):
        factor = .01 if NOMINAL[uid]['unit']=='%' else 1.
        self.record(uid,radius,scale,note,signal*factor,limit)

    def skin_patch(self, lab, mask, point, width, scale):
        # Use a single visible arm or leg section; remove clothing and background.
        x,y = np.rint(point).astype(int)
        r = int(.4*width)
        if r<6 or min(x,y)<r:
            return
        m = mask[y-r:y+r,x-r:x+r] == 2
        if m.mean()<.68:
            return
        light = lab[y-r:y+r,x-r:x+r,0]
        a = cv.GaussianBlur(light,(0,0),.75)
        b = cv.GaussianBlur(light,(0,0),max(1.5,.12*r))
        band = np.std((a-b)[m])
        noise = np.std((light-a)[m])
        lo,hi = np.percentile(b[m],[15,85])
        if band>.2:
            self.photo('finish.body',r,scale,'可见肢段肤区中频相对细节底噪',band,
                       band*.42/(1+noise/band))
        if hi-lo>2:
            self.photo('figure.definition',r,scale,'裸露肢段受光与暗部的分位反差，非肌肉标注',
                       (hi-lo)/2,min(100-hi,lo,(hi-lo)*.12))
