"""Local Lab and frequency probes. No synthesis or global skin-colour reference."""
import cv2 as cv
import numpy as np

from app.portrait_geometry import PATHS
from .geometry import length
from .probes import component_width


def face_appearance(trial, lab, p, mask, colour):
    d = lambda a,b: length(p[a]-p[b])
    D,L,E = d(234,454), d(61,291), d(33,133)
    fw,lip,eye = ('D',D),('L',L),('E',E)
    photo = trial.photo
    h,w = mask.shape
    region = np.zeros_like(mask, np.uint8)
    for j,path in enumerate(PATHS['eye']+PATHS['lip'][:1]+[PATHS['brow'][i]+PATHS['brow'][i+1][::-1] for i in [0,2]]):
        cv.fillPoly(region,[p[path].round().astype(np.int32)],1)
    allowed = (mask==3)&(cv.dilate(region,np.ones((max(2,round(.016*D)),)*2,np.uint8))==0)
    def patch(center,r,area=allowed):
        x,y = np.rint(center).astype(int)
        r = max(2,int(r))
        if min(x,y,w-x,h-y)<r+1:
            return None
        box = np.s_[y-r:y+r+1,x-r:x+r+1]
        a = lab[box]
        sy,sx = np.ogrid[-r:r+1,-r:r+1]
        m = sx*sx+sy*sy<=r*r
        if area is not None:
            m &= area[box]
        if m.sum()<max(15,.38*np.pi*r*r):
            return None
        return a,m
    def sample(center,r,area=allowed):
        pair = patch(center,r,area)
        if pair is None:
            return None
        x,m = pair
        return np.median(x[m],axis=0)

    # Local samples on either side of the face, no pooling across people or lighting.
    cheeks = [patch(p[i],min(.115*D,.42*d(i,j))) for i,j in [(50,145),(280,374)]]
    if any(v is None for v in cheeks):
        return
    skin = [x[m] for x,m in cheeks]
    sides = np.array([np.median(y,axis=0) for y in skin])
    diff = abs(sides[0,0]-sides[1,0])
    trial.tags.append('uneven' if diff>=8 else 'even')
    trial.geometry['lightDelta'] = float(diff)
    reference = np.mean(sides,axis=0)
    noise = np.mean([np.std(y,axis=0) for y in skin],axis=0)
    low,high = np.mean([np.percentile(y,[10,90],axis=0) for y in skin],axis=0)
    spread = high-low
    R = min(np.sqrt(len(y)/np.pi) for y in skin)
    far = min(d(50,61),d(280,291))
    # Check original Lab headroom, and use local colour spread as a change budget.
    mid = reference[0]
    down = max(0,low[0]-2)
    up = max(0,98-high[0])
    for uid, sign, factor, r, note in [
        ('finish.fresh',1,.55,R,'受光颊面中调与高光余量'),
        ('finish.bronze',-1,.8,min(far*.55,R),'颊面中调与暗部余量，脸部代理'),
        ('tone.wheat',-1,.65,R,'颊区明度跨度，未推断衣服内肤色'),
        ('tone.tan',-1,1.,min(far*.62,R),'中调至暗部的余量，脸部代理'),
        ('retouch.brighten',1,.85,R,'颊区中调与未剪切高光的明度余量')]:
        if mid>10 and mid<95:
            photo(uid,r,fw,note,1,min(up if sign>0 else down,spread[0]*factor))
    if colour:
        for uid,channel,r,gain,note in [
            ('tone.rose',1,R,.70,'两颊局部红绿分位宽'),
            ('finish.blush',1,min(R,d(117,50)),.95,'颊峰红绿分位宽与可用颊面'),
            ('tone.cool',2,R,.8,'黄蓝分位宽及原有暖色余量'),
            ('tone.warm',2,R,.85,'两颊局部黄蓝分位宽')]:
            budget = spread[channel]*gain
            if uid=='tone.cool':
                budget = min(budget,max(0,reference[2]))
            photo(uid,r,fw,note,1,budget)
        colour_delta = length(sides[0,1:]-sides[1,1:])
        if diff<8 and colour_delta>.5:
            photo('tone.even',R,fw,'亮度相近两颊的色度差',colour_delta,length(spread[1:])*.32)
        for uid, channels, note in [('finish.original',slice(None),'颊内局部 Lab 残差'),
                                     ('finish.bare',slice(1,3),'颊内色度不均，未标注化妆')]:
            y = skin[0][:,channels]
            dist = np.linalg.norm(y-np.median(y,axis=0),axis=1)
            photo(uid,R,fw,note,np.percentile(dist,90),np.percentile(dist,60)*.55)

    # Signed residuals are measured at each observed scale, never in fixed display pixels.
    def layers(pair):
        img,m = pair
        a = img[:,:,0]
        fine = cv.GaussianBlur(a,(0,0),max(.65,.0025*D))
        base = cv.GaussianBlur(fine,(0,0),max(1.3,.012*D))
        return a,m,a-fine,fine-base,base
    skin_pair = max(cheeks,key=lambda pair:pair[1].sum())
    a,m,fine,band,base = layers(skin_pair)
    sigma = np.std(band[m])
    detail = np.std(fine[m])
    if sigma>.2:
        for uid,k,r,note in [
                ('finish.cream',.44,R,'颊面中频均方根和高频占比'),
                ('finish.soft',.50,min(R,d(50,205)),'无器官颊区中频能量及细节占比'),
                ('skin.smooth',.47,R,'同一颊区实测中频与高频细节比')]:
            photo(uid,r,fw,note,sigma,k*sigma/(1+detail/sigma))
    if detail>.12:
        photo('skin.texture',R,fw,'颊面高频起伏与中频能量',detail,.26*min(sigma,detail))
    dark = (band < -max(1.5,2*sigma)) & m
    if dark.sum()>=5:
        radius = component_width(dark)
        photo('retouch.spots',radius,fw,'孤立暗斑候选半宽与周边残差，未区分痣或痘',
              -np.mean(band[dark]),max(0,-np.mean(band[dark])-detail))
    forehead = patch(p[151],min(.10*D,d(151,9)*.75))
    if forehead:
        a0,m0,hi0,b0,l0 = layers(forehead)
        hot = (b0>max(1.5,1.8*np.std(b0[m0]))) & m0
        if hot.sum()>=4:
            photo('finish.satin',component_width(hot),fw,'额头细颗粒的亮残差与半宽',
                  np.mean(b0[hot]),np.std(b0[m0])*.75)
        if np.std(l0[m0])>.65:
            photo('volume.forehead',np.sqrt(m0.sum()/np.pi),fw,'额部宽暗带至同额面中位数',
                  np.median(l0[m0])-np.percentile(l0[m0],10),.4*np.std(l0[m0]))
    nose = patch(p[4],.055*D)
    if nose:
        na,nm,nf,nb,nl = layers(nose)
        hotspot = (nb>max(2,1.6*np.std(nb[nm]))) & nm & (na<99)
        if hotspot.sum()>4:
            photo('skin.glare',component_width(hotspot),fw,'鼻尖未剪切孤立反光连通域半宽',
                  np.mean(nb[hotspot]),np.std(nb[nm]))
        bright = (na>np.percentile(na[nm],80))&nm
        if bright.sum()>3 and np.mean(na[bright])-np.median(na[nm])>2:
            photo('finish.matte',component_width(bright),fw,'鼻面高亮连通域与同面中调差',
                  np.mean(na[bright])-np.median(na[nm]),.58*np.std(na[nm]))
    wide = (base>np.percentile(base[m],68))&m
    if wide.sum()>10:
        photo('finish.dewy',component_width(wide),fw,'颊面低频连续亮带与同侧中调的差值',
              np.mean(base[wide])-np.median(base[m]),min(up,.32*np.std(base[m])))

    # Adjacent structures are read on either side of the proposed change.
    def contrast(uid,a,b,r,scale,note,ratio=.32,area=None):
        x,y = sample(a,r,area),sample(b,r,area)
        if x is None or y is None or abs(x[0]-y[0])<1:
            return
        signal = abs(x[0]-y[0])
        photo(uid,min(r,length(a-b)/2),scale,note,signal,min(ratio*spread[0],100-max(x[0],y[0]),min(x[0],y[0])))
    brow = (p[105]+p[52])/2
    contrast('style.soft',brow,p[151],d(105,52)*.45,fw,'眉妆与额面亮度对比，眉部作主测区',.43)
    contrast('style.bold',brow,(p[151]+p[105])/2,d(105,52)*.4,fw,'眉峰与邻近眉骨亮度差',.5)
    contrast('nose.natural',p[5],p[48],d(98,327)*.15,fw,'鼻背亮带与同侧鼻壁差',.3,allowed)
    contrast('nose.root',p[6],p[193],d(133,362)*.11,fw,'鼻根中轴与内眦旁鼻壁差',.29,allowed)
    contrast('face.jaw_edge',p[199],p[152]+[0,.065*D],.037*D,fw,'颏面与颏下颈侧亮度差，避开背景',.46,
             np.isin(mask,[2,3]))
    if d(14,17)>5:
        contrast('mouth.dimension',(p[14]+p[17])/2,(p[84]+p[178])/2,d(14,17)*.26,lip,
                 '中央下唇与相邻唇红的亮度差',.25)
    # Use an actual narrow band or a wider low-frequency trough, never count one as the other.
    vertical = (p[152]-p[9])/d(152,9)
    under = p[145]+.31*E*vertical
    fold = (p[98]+p[61])/2
    neck = p[152]+.15*D*vertical
    outer = p[33]+.24*(p[33]-p[133])
    for uid,center,r,scale,note,area in [
        ('lines.all',p[151],.11*D,fw,'额区代表纹路的窄带残差',allowed),
        ('lines.forehead',p[151],.085*D,fw,'横向额纹暗线候选',allowed),
        ('lines.eye',outer,.28*E,eye,'外眼角短纹候选',allowed),
        ('lines.neck',neck,.095*D,fw,'颏下颈部暗纹候选',mask==2),
        ('lines.lip',(p[17]+p[14])/2,.46*d(14,17),lip,'下唇红内纵纹候选',None),
        ('lines.nasolabial',fold,.057*D,fw,'鼻唇沟窄线，与宽带分离',allowed),
        ('face.under_chin',p[152]+.093*D*vertical,.06*D,fw,'颏下次级暗带候选，排除主颌缘',mask==2)]:
        pair = patch(center,r,area)
        if not pair:
            continue
        x,valid,hf,b,lf = layers(pair)
        line = (b < -max(.8,np.std(b[valid])))&valid
        if line.sum()<5:
            continue
        half = component_width(line,3)
        q = -np.mean(b[line])
        photo(uid,half,scale,note,q,.55*max(0,q-np.std(hf[valid])))
    for uid,center,r,scale,note in [
        ('volume.all',under,.36*E,eye,'眶下凹面代表区'),
        ('volume.mid',(under+p[50])/2,.079*D,fw,'眶下至颊峰低频落差'),
        ('volume.eye',under,.29*E,eye,'眶下外沿低频落差'),
        ('volume.nasolabial',(fold+p[205])/2,.065*D,fw,'沟外颊面低频坡度代理'),
        ('volume.corners',p[61]+.12*(p[61]-p[291])+.08*L*vertical,.12*L,lip,'口角外下方凹面'),
        ('volume.chin',p[200],.063*D,fw,'颏垫两侧过渡带'),
        ('volume.nose_side',(p[98]*2+p[205])/3,.048*D,fw,'翼旁凹带和颊面延拓差'),
        ('retouch.fold_shadow',fold,.081*D,fw,'鼻唇沟宽暗带')]:
        pair = patch(center,r)
        if not pair:
            continue
        x,valid,hf,b,lf = layers(pair)
        valley = valid&(lf<np.percentile(lf[valid],35))
        if valley.sum()<8:
            continue
        sig = np.median(lf[valid])-np.mean(lf[valley])
        if sig>1:
            photo(uid,component_width(valley),scale,note,sig,min(.48*np.std(lf[valid]),.28*spread[0]))
    u = sample(under,.17*E)
    if u is not None and sides[0,0]>u[0]:
        photo('retouch.under_eye',min(d(145,50)*.28,E*.23),eye,'下睑至同侧颊面 Lab 差',
              np.linalg.norm(u-sides[0]),np.linalg.norm(noise)*.96)
    iris = d(469,471)/2
    if iris>=6:
        pair = patch(p[468],min(iris,d(145,159)*.45),None)
        if pair:
            x,valid,_,_,_ = layers(pair)
            dark,light = np.percentile(x[valid],[10,80])
            if light-dark>3:
                photo('retouch.eyes',np.sqrt(valid.sum()/np.pi),eye,'睑裂内虹膜亮暗分位差',
                      light-dark,min(.4*spread[0],95-light))
    if colour and d(13,14)>.055*L:
        mouth = np.zeros_like(region)
        cv.fillPoly(mouth,[p[PATHS['lip'][1]].round().astype(np.int32)],1)
        zone = (mouth==1)&(lab[:,:,0]>max(48,mid*.88))&(np.abs(lab[:,:,1])<12)&(np.abs(lab[:,:,2])<25)
        if zone.sum()>.013*L**2:
            yellow = lab[:,:,2][zone]
            if np.median(yellow)>1:
                photo('retouch.teeth',component_width(zone),lip,'口腔内亮低红度候选牙面，白点以中性零值代理',
                      np.median(yellow),np.percentile(yellow,70)-np.percentile(yellow,15))
