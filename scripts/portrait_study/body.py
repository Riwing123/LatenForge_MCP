"""Pose gives directions. Widths below are projected, clothed cross-sections only."""
import numpy as np

from .geometry import length, span, unit


def body(trial, a, p, mask, lab):
    h,w = mask.shape
    pose = a[:,:2]
    def ok(*ids):
        points = a[list(ids)]
        return bool(np.all((points[:,2] >= .65) & (points[:,0]>=1) & (points[:,0]<w-1)
                           & (points[:,1]>=1) & (points[:,1]<h-1)))
    if not ok(11,12,23,24):
        return
    shoulder = pose[11:13].mean(0)
    hip = pose[23:25].mean(0)
    S,T = length(pose[11]-pose[12]),length(hip-shoulder)
    if min(S,T) < 48 or not .36 < S/T < 1.5 or hip[1]-shoulder[1] < .7*T:
        return
    V = unit(hip-shoulder)
    U = np.array([V[1],-V[0]])
    side = ('S',S)
    axis = ('T',T)
    trial.tags.append('body_turn' if S/T<.58 else 'body_upright')
    warp = trial.warp
    def width(t):
        return span(mask, shoulder+t*(hip-shoulder), U, 1.15*S, [2,4])
    def width_set(fractions):
        return [v for t in fractions if .42*S < (v:=width(t)) < 1.55*S]
    waist = width_set([.45,.52,.60,.67,.72])
    hips = width_set([.86,.93,1.,1.08])
    chest = width_set([.18,.24,.30,.35])
    arms, legs, skin = [], [], []
    # Reject merged limbs, clothing that extends past a cross section, and occluded joints.
    for start, end, widths in [(11,13,arms),(12,14,arms),(23,25,legs),(24,26,legs),
                               (25,27,legs),(26,28,legs)]:
        if not ok(start,end):
            continue
        vector = pose[end]-pose[start]
        if length(vector)<.32*T:
            continue
        for t in (.35,.55,.7):
            center = pose[start]+t*vector
            cross = np.array([vector[1],-vector[0]])
            width_px = span(mask,center,cross,.65*S,[2,4])
            if not .07*S < width_px < (.38 if start<20 else .55)*S:
                continue
            widths.append(width_px)
            if mask[round(center[1]), round(center[0])] == 2:
                skin.append((width_px,center))
    if arms:
        A = np.median(arms)
        warp('body.arm',A/2,min(A/2,.12*T),side,'非粘连上臂截面半宽与可见肢段长度')
    if len(legs)>=2:
        K = np.median(legs)
        warp('body.leg_width',K/2,min(K/2,.16*T),side,'髋膝踝之间可分离的单腿截面')
    if skin:
        width_px,point = max(skin,key=lambda e:e[0])
        trial.skin_patch(lab,mask,point,width_px,side)
    if len(waist)>=3 and len(hips)>=2:
        W,K = min(waist),max(hips)
        if .5 < W/K < 1.22:
            gap = min(.25*T,W/2)
            warp('figure.classic',np.mean([W,K])/2,min(W/3,.32*T),axis,'腰胯过渡处至躯干中轴和上下界')
            warp('figure.natural',W,min(gap,K/4),axis,'腰侧局部外缘至邻近腰胯弧')
            warp('figure.hourglass',W/2,min(gap,.3*K),axis,'固定胯宽时，腰侧至腰胯过渡带')
            warp('figure.lean',max(K,W)/2,min(.24*T,.25*W),axis,'腰胯较宽截面到内侧固定区')
            warp('proportion.waist_hip',W/2,min(gap,W/3),axis,'最窄腰截面至胯上段，固定胯宽')
            warp('body.waist',W/2,gap,axis,'躯干中段最窄截面到侧缘和胯上界')
            warp('body.waist_curve',W,min(W/3,.2*T),axis,'最窄腰截面与上下曲线短段，按单侧')
            warp('body.hips',K,min(K/4,.21*T),axis,'髋高截面四分之一宽与腰胯过渡段')
            warp('body.torso',np.mean(waist+hips)/2,min(W/2,.35*T),axis,'腰胯多个实测横截面均宽和最窄截面')
            if arms and legs:
                warp('figure.slender',np.mean([np.median(arms),np.median(legs),W])/2,
                     min(np.median(arms),np.median(legs),W)/2,axis,'臂腿腰平均半宽和最窄肢段的半宽')
    if len(chest)>=3 and max(chest)/min(chest)<1.2:
        warp('body.chest',np.median(chest)/2,min(.14*T,min(chest)/4),axis,
             '上躯干衣料投影宽和领口腋下缓冲，不估计衣物下形状')
    if ok(13,14):
        shoulder_gap = min(length(pose[11]-pose[13]),length(pose[12]-pose[14]))
        border = min(pose[11,0],pose[12,0],w-pose[11,0],w-pose[12,0])
        warp('body.shoulder_width',S/2,min(.35*shoulder_gap,border),side,'上臂近端至肘部的过渡带与画边')
        warp('body.relax_shoulders',S,min(S*.21,shoulder_gap*.3),side,'肩端至颈根段与上臂近端')
        # Scan the actual neckline-to-shoulder slopes, not the line between skeletal shoulders.
        slopes = []
        for sign in (-1,1):
            tops = []
            for fraction in (.25,.49):
                pts = np.rint(shoulder+sign*fraction*S*U+
                              np.arange(-int(.24*T),int(.18*T))[:,None]*V).astype(int)
                x,y = pts.T
                if x.min()<0 or y.min()<0 or x.max()>=w or y.max()>=h:
                    continue
                idx = np.flatnonzero(np.isin(mask[y,x],[2,4]))
                if len(idx) and idx[0]>1:
                    tops.append(idx[0])
            if len(tops)==2 and 0<tops[1]-tops[0]<.18*S:
                slopes.append((tops[1]-tops[0])/(.24*S))
        if slopes:
            warp('body.square',.24*S*(1+np.median(slopes)**2),min(.18*S,.28*shoulder_gap),
                 side,'肩颈上缘斜率的角度导数，肩端和上臂渐隐')
    if p is not None and length(p[1]-pose[0]) < .28*S and p[152,1]<shoulder[1]:
        neck = length(shoulder-p[152])
        if .05*S<neck<.75*S:
            warp('body.neck',neck,min(neck,.22*T),side,'颏底到肩中点，受肩带过渡段约束')
        head = span(mask,p[168],U,S,[1,2,3,5])
        if .23*S < head < .96*S:
            warp('proportion.head_shoulders',head/2,min(neck,head*.4),side,
                 '含发耳头宽相对肩宽，固定肩宽时的颈部余量')
    if not ok(25,26,27,28):
        return
    ankle = pose[27:29].mean(0)
    lengths = [length(pose[i]-pose[i+2])+length(pose[i+2]-pose[i+4]) for i in [23,24]]
    if not (.9*T < ankle[1]-hip[1] < 3*T and max(lengths)/min(lengths)<1.35):
        return
    warp('figure.posture',T,min(S/2,.4*T),axis,'髋至肩中点转臂与腰髋衔接余量')
    warp('body.leg_length',max(lengths),min(.42*T,min(lengths)/4),axis,'髋膝踝分段总长，髋上和膝间可过渡段')
    ys = np.flatnonzero(np.isin(mask,[1,2,3,4]).sum(1)>.06*S)
    if len(ys) and 0<ys[0]<shoulder[1] and ankle[1]<ys[-1]<h-1:
        height = ys[-1]-ys[0]
        if 0.26< (ankle[1]-hip[1])/height < .65:
            warp('proportion.balance',max(T,np.mean(lengths)),min(.32*T,.24*S),axis,
                 '头脚齐全时的分段长及相邻躯干余量')
            warp('proportion.legs',ankle[1]-hip[1],min(.36*T,.3*S),axis,
                 '以头顶至足底总高固定，髋踝投影跨度与腰胯补偿区')
