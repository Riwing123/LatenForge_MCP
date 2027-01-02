"""PhotoCore local controls. Recipes compile to frozen, model-free primitives.

Face and pose indices are distinct namespaces. Shapes are fitted in a person's
frame, while skin/teeth/hair masks stay in undeformed source coordinates.
"""
from collections import defaultdict
import math

import cv2 as cv
import numpy as np

from .portrait import FEATURES
from .portrait_geometry import PATHS
from .portrait_fx import Matte


def length(x):
    return float(np.linalg.norm(x))


def unit(x):
    return x/max(length(x),1e-9)


def normal(u):
    return np.array([-u[1],u[0]])


def reference(uid):
    f=FEATURES[uid]
    return f['at100']*(.01 if f['unit']=='%' else 1.)


class Book:
    def __init__(self,scale,u,w,h,base=None):
        self.pitch=scale/440
        self.u,self.w,self.h=u,w,h
        self.rows=base or {}

    def add(self,uid,entry,side):
        sides=self.rows.setdefault(uid,{})
        sides.setdefault(side,[]).append(entry)

    def area(self,center,rx,ry,direction,core):
        x,y=center
        direction=self.u if direction is None else unit(direction)
        if (min(rx,ry)<1. or length(direction)<.99 or not 0<=x<self.w or
                not 0<=y<self.h or max(rx,ry)>self.pitch*700):
            return None
        return [float(x),float(y),float(rx),float(ry),*direction.tolist(),core]

    def move(self,uid,center,rx,ry,offset=(0,0),*,u=None,core=.24,zoom=(0,0),
             turn=0.,side='both'):
        area=self.area(center,rx,ry,u,core)
        if not area:return
        e=np.array(area[4:6])
        n=normal(e)
        a=rx*(zoom[0]*e+turn*n)
        b=ry*(zoom[1]*n-turn*e)
        motion=np.array([offset,a,b]).ravel()
        if np.max(np.abs(motion))<.015:return
        # Bound translation as the support approaches a canvas edge.
        lim=min(.24*min(rx,ry),.55*min(center[0],center[1],self.w-center[0],self.h-center[1]))
        if length(offset)>lim:motion[:2]*=lim/length(offset)
        if np.max(np.abs(motion))<.015:return
        self.add(uid,dict(kind='lens',area=area,motion=motion.tolist(),pitch=self.pitch,side=side),side)

    def light(self,uid,center,rx,ry,mask,op,a,b=0.,c=0.,*,u=None,core=.42,side='both'):
        area=self.area(center,rx,ry,u,core)
        if not area or mask is False:return
        if mask is not None and not mask.covers(area,self.w,self.h):return
        self.add(uid,dict(kind='paint',area=area,mask=mask,op=op,params=[float(a),float(b),float(c)],
                          pitch=self.pitch,side=side),side)

    def link(self):
        for uid,s in self.rows.items():
            if FEATURES[uid].get('paired') and 'left' in s and 'right' in s:
                s['both']=s['left']+s['right']

    def mix(self,uid,**components):
        # Resolve against the available components only. Missing sides are
        # never mirrored, hidden anatomy is never invented.
        for name,gain in components.items():
            key=name.replace('__','.')
            for part in self.rows.get(key,{}).get('both',()):
                p=dict(part)
                if 'motion' in p:
                    p['motion']=[gain*a for a in p['motion']]
                elif 'params' in p:
                    p['params']=[gain*a for a in p['params']]
                else:
                    p['delta']=[gain*a for a in p['delta']]
                self.add(uid,p,'both')


def _mattes(p,w,h,D,masks):
    """One aligned proxy per matte. Keep eyes, lips and brows out of skin edits."""
    if masks is None:return defaultdict(lambda:None)
    shape=masks['face'].shape
    scale=np.array(shape[::-1])/[w,h]
    size=D*min(scale)
    def polygon(loops):
        a=np.zeros(shape,'uint8')
        for ids in loops:cv.fillPoly(a,[np.rint(p[ids]*scale).astype('int32')],255)
        return a.astype('float32')/255.
    def feather(a,s=.006):
        alpha=cv.GaussianBlur(a,(0,0),max(.6,size*s))
        if np.count_nonzero(alpha>.24)<5:return False
        return Matte(np.rint(np.clip(alpha,0,1)*255))
    brows=[a+b[::-1] for a,b in zip(PATHS['brow'][::2],PATHS['brow'][1::2])]
    brow=polygon(brows)
    eye=polygon(PATHS['eye'])
    lips=polygon([PATHS['lip'][0]])
    inside=polygon([PATHS['lip'][1]])
    radius=max(1,round(.012*size))
    guard=cv.dilate(np.maximum.reduce([eye,lips,brow]),cv.getStructuringElement(
                       cv.MORPH_ELLIPSE,(radius*2+1,radius*2+1)))
    face=polygon(PATHS['oval'])
    clean=(1-masks['accessories'])*(1-masks['hair'])
    skin=clean*masks['face']*face*(1-guard)
    return dict(skin=feather(skin,.008),eye=feather(eye*clean,.003),
                lip=feather(np.maximum(lips-inside,0)*clean,.003),
                brow=feather(brow*clean,.004),body=feather(masks['body']*clean*(1-face),.011),
                teeth=feather(inside*clean,.002))


def _hair(p,D,V,w,h,masks):
    """Find real visible hair/skin and hair/background transitions above the brows."""
    if masks is None:return p[10],p[10]-.16*D*V
    alpha=masks['hair']
    scale=np.array(alpha.shape[::-1])/[w,h]
    t=np.linspace(.05,.86,144)
    xy=p[9]-t[:,None]*D*V
    pos=np.rint(xy*scale).astype(int)
    valid=((pos>=0)&(pos<alpha.shape[::-1])).all(1)
    hit=np.zeros(len(t),bool)
    hit[valid]=alpha[pos[valid,1],pos[valid,0]]>.48
    ids=np.flatnonzero(np.convolve(hit.astype(int),np.ones(5),mode='same')>=4)
    if len(ids)<6:return None,None
    line=xy[ids[0]] if .15<t[ids[0]]<.48 else None
    end=ids[-1]
    crown=xy[end] if end+4<len(t) and valid[end+4] and not hit[end+4] else None
    return line,crown


def _profile(p,w,h):
    # For profile photographs, only offer a local correction on the visible
    # projected nose/chin outline. No frontal controls on the hidden side.
    if p.shape!=(478,2) or not np.isfinite(p).all():return {}
    height=length(p[10]-p[152])
    if height<130 or p[[10,1,152]].min()<0 or (p[[10,1,152]]>=[w,h]).any():return {}
    v=unit(p[152]-p[10])
    u=-normal(v)
    protrusion=(p[1]-p[10])@u
    if v[1]<.74 or abs(protrusion)<.115*height:return {}
    out=u*np.sign(protrusion)
    book=Book(height*.78,u,w,h)
    n=unit(p[1]-p[168])
    residual=p[6]-p[168]-((p[6]-p[168])@n)*n
    if abs(residual@out)>.002*height:
        book.move('face.profile',p[6],.114*height,.135*height,
                  -out*np.clip(.42*(residual@out),-.012*height,.012*height))
    # A small projected retrusion can be balanced without translating the lips.
    lag=(p[14]-p[152])@out
    if .025*height<lag<.23*height:
        book.move('face.profile',p[152],.17*height,.121*height,out*min(.12*lag,.012*height))
    return book.rows


def face_recipes(base,p,w,h,masks=None,*,single=True):
    if not base:return _profile(p,w,h)
    U=unit(p[263]+p[362]-p[33]-p[133])
    if U[0]<0:U=-U
    V=normal(U)
    D=abs((p[454]-p[234])@U)
    top,bottom=p[10],p[152]
    C=(top+bottom)*.5
    F=(bottom-top)@V
    B=Book(D,U,w,h,base)
    move,light,mix=B.move,B.light,B.mix
    mask=_mattes(p,w,h,D,masks)
    skin=mask['skin']
    line,crown=_hair(p,D,V,w,h,masks)
    mid=(p[13]+p[14])*.5
    L=length(p[61]-p[291])
    N=length(p[98]-p[327])
    J=length(p[397]-p[172])
    lip=unit(p[291]-p[61])
    if lip@U<0:lip=-lip
    down=normal(lip)
    # Ratios use landmark intervals, not a fixed percentage of the image.
    if line is not None:
        upper=(p[9]-line)@V
        move('ratio.upper',line,.56*D,.31*D,-V*upper*reference('ratio.upper'),core=.46)
        move('face.hairline',line,.43*D,.23*D,-V*upper*reference('face.hairline'),core=.34)
    if crown is not None:
        height=((line if line is not None else top)-crown)@V
        if height>.035*D:
            move('ratio.crown',crown,.65*D,.38*D,-V*height*reference('ratio.crown'),core=.32)
    upper_mid=(p[2]-p[9])@V
    lower=(bottom-p[2])@V
    move('ratio.middle',p[2],.49*D,.72*upper_mid,upper_mid*reference('ratio.middle')*V,core=.28)
    move('ratio.lower',bottom,.56*D,.95*lower,lower*reference('ratio.lower')*V,core=.3)
    move('face.size',C,.74*D,.65*F,zoom=(-reference('face.size'),)*2,core=.64)
    move('face.head_size',C-.09*D*V,.91*D,.94*F,zoom=(-reference('face.head_size'),)*2,core=.72)
    for name,offset,angle in [('vertical',-V*.025*F,0),('horizontal',U*.025*D,0),
                              ('rotation',U*0,math.radians(reference('face.rotation')))]:
        move('face.'+name,C,.76*D,.76*F,offset,turn=angle,core=.73)
    center=(p[33]+p[133]+p[362]+p[263])*.25
    for k,(temple,cheek,jaw,flank,pre,outer,inner,iris,lid,lo,corner,nose) in enumerate((
        (127,234,172,150,58,33,133,468,159,145,61,98),
        (356,454,397,379,288,263,362,473,386,374,291,327))):
        sign=np.sign((p[outer]-p[inner])@U)
        side='left' if sign<0 else 'right'
        O=sign*U
        move('face.width',(p[cheek]+p[pre])*.5,.27*D,.59*D,-.035*D*O,core=.38,side=side)
        move('face.temples',p[temple],.145*D,.195*D,.022*D*O,side=side)
        move('face.chin_tip',p[flank],.166*J,.16*J,-.036*J*O,side=side)
        if crown is not None or line is not None:
            move('face.hair_frame',p[temple]+.085*D*O-.14*D*V,.18*D,.31*D,reference('face.hair_frame')*1.22*D*O)
        # Two different corrections: local curvature residual versus mirror
        # width residual measured around the subject's own projected centre.
        curve=p[PATHS['oval'][0][29:17:-1] if not k else PATHS['oval'][0][7:19]]
        for j in (2,4,6,8):
            n=unit(normal(curve[j+1]-curve[j-1]))
            residual=((curve[j-2]+curve[j+2])*.5-curve[j])@n
            move('face.smooth_curve',curve[j],.16*D,.18*D,n*np.clip(.34*residual,-.014*D,.014*D))
        for j,i in ((cheek,454 if not k else 234),(jaw,397 if not k else 172),(flank,379 if not k else 150)):
            other=p[i]-2*((p[i]-center)@U)*U
            d=(other-p[j])*.15
            move('face.symmetry',p[j],.18*D,.18*D,d*min(1.,.015*D/max(length(d),.01)))
        # Jaw definition is targeted modelling of existing light/dark planes.
        q=(p[jaw]+p[flank])*.5
        t=unit(p[flank]-p[jaw])
        light('face.jaw_edge',q-.035*D*V,.235*D,.068*D,skin,'sculpt',.12,u=t)
        light('face.jaw_edge',q+.025*D*V,.22*D,.069*D,mask['body'],'contour',-.16,u=t)
        # Paired organ controls follow local axes and preserve pupil position
        # unless scaling/moving the complete eye was explicitly selected.
        eye=(p[outer]+p[inner])*.5
        E=length(p[outer]-p[inner])
        H=length(p[lid]-p[lo])
        e=sign*unit(p[outer]-p[inner])
        n=normal(e)
        if H>.09*E and E>=14:
            move('eye.size',eye,.99*E,.59*E,u=e,zoom=(reference('eye.size'),)*2,core=.55,side=side)
            move('eye.height',eye,.69*E,.44*E,u=e,zoom=(0,reference('eye.height')),core=.43,side=side)
            move('eye.vertical',eye,.93*E,.50*E,-V*reference('eye.vertical')*E,u=e,core=.58,side=side)
            separation=abs((eye-center)@U)
            move('eye.spacing',eye,.86*E,.54*E,O*reference('eye.spacing')*separation,u=e,core=.56,side=side)
            move('eye.lower_lid',p[lo],.56*E,.249*E,n*reference('eye.lower_lid')*H,u=e,core=.21,side=side)
            R=np.median([length(p[i]-p[iris]) for i in range(iris+1,iris+5)])
            if .06*E<R<.37*E and H>R:
                move('eye.pupil',p[iris],R*.95,min(R*.95,H*.49),u=e,
                     zoom=(reference('eye.pupil'),)*2,core=.48,side=side)
            gap=length(p[133]-p[362])
            move('ratio.eye_gap',eye,.97*E,.68*E,O*.032*gap,u=e,core=.63)
            light('retouch.eyes',eye,.68*E,.37*E,mask['eye'],'eye',.33,u=e)
        up,low=PATHS['brow'][k*2:k*2+2]
        b=(p[up]+p[low])*.5
        B0=length(b[-1]-b[0])
        bt=unit(b[-1]-b[0])*sign
        if .12*D<B0<.51*D:
            move('brow.thickness',b[2],.82*B0,.23*B0,u=bt,zoom=(0,.205),core=.49,side=side)
            clearance=abs((b[2]-p[lid])@V)
            move('brow.vertical',b[2],.86*B0,.31*B0,-reference('brow.vertical')*clearance*V,u=bt,core=.57,side=side)
            move('brow.tilt',b[2],.91*B0,.31*B0,u=bt,turn=-sign*math.radians(reference('brow.tilt')),core=.57,side=side)
            for name,factors in [('arched',[0,.021,.064,.024,-.019]),
                                 ('willow',[0,.015,.032,.024,.009]),
                                 ('straight',[-.015,-.012,-.015,.025,.068])]:
                for a,f in zip(b,factors):
                    if f:move('brow.'+name,a,.28*B0,.24*B0,-V*B0*f,u=bt)
            for j in (1,2,3):
                at=(b[j]-b[0])@bt
                d=b[0]+at*bt-b[j]-.045*B0*V
                move('brow.balanced',b[j],.31*B0,.24*B0,.47*d,u=bt)
            # Soften the arch toward its chord. No sword-brow substitution.
            bend=b[0]+((b[2]-b[0])@bt)*bt-b[2]
            move('style.fresh',b[2],.43*B0,.2*B0,
                 unit(bend)*min(.45*length(bend),reference('style.fresh')*B0),u=bt)
            move('brow.willow',b[3],.43*B0,.20*B0,u=bt,zoom=(0,-.14))
            light('style.bold',b[2],.74*B0,.16*B0,mask['brow'],'brow',.145,u=bt)
        # Per-side skin regions use the eye, alar and lip widths.
        cheek_c=.45*eye+.55*(p[nose]+O*.105*D)
        fold=(p[nose]+p[corner])*.5+.026*D*O
        fold_t=unit(p[corner]-p[nose]+O*.046*D)
        light('finish.blush',cheek_c,.18*D,.117*D,skin,'tone',.7,4.7,.72,core=.06)
        light('finish.dewy',cheek_c,.14*D,.075*D,skin,'sculpt',.22,core=.08)
        light('retouch.fold_shadow',fold,.134*D,.060*D,skin,'shadow',.62,u=fold_t)
        under=eye+.238*E*n
        light('retouch.under_eye',under,.69*E,.26*E,skin,'shadow',.68,u=e)
        light('retouch.under_eye',under,.72*E,.29*E,skin,'tone',2.2,-.25,1.3,u=e)
        light('lines.nasolabial',fold,.146*D,.064*D,skin,'crease',.55,u=fold_t)
        light('lines.eye',under+.2*E*O,.86*E,.37*E,skin,'crease',.63,u=e)
        for name,pos,r1,r2,direction in [
            ('mid',cheek_c,.185,.15,U),('corners',p[corner]+.044*D*O,.086,.091,U),
            ('eye',under,.148,.068,e),('nasolabial',fold,.145,.071,fold_t),
            ('nose_side',p[nose]+.035*D*O,.067,.119,U)]:
            light('volume.'+name,pos,r1*D,r2*D,skin,'volume',.46,u=direction)
        move('lift.eye',p[outer],.095*D,.091*D,-V*.05*E)
        move('lift.mid',cheek_c,.204*D,.18*D,(-V+.32*O)*.037*upper_mid)
        move('lift.jaw',p[jaw],.2*D,.161*D,(-.86*V-.45*O)*.038*lower)
        move('lift.mouth',p[corner]+.04*D*O,.134*D,.114*D,-V*.042*L)
    B.link()

    # Nose and lip controls intentionally retain independent widths, heights
    # and local-contrast operations. A "3D" label describes a 2D approximation.
    tip=p[1]
    bridge=(p[6]+p[4])*.5
    move('nose.size',bridge,.8*N,1.02*N,zoom=(.08,.063),core=.58)
    move('nose.vertical',tip,.91*N,.92*N,-V*reference('nose.vertical')*length(p[168]-p[2]),core=.51)
    move('nose.tip',tip,.41*N,.405*N,zoom=(.112,.098),core=.41)
    move('nose.bridge',bridge,.46*N,.79*N,zoom=(.126,0),core=.42)
    for sign in (-1,1):
        light('nose.root',p[6]+sign*U*.19*N,.148*N,.59*N,skin,'contour',-.115)
        light('nose.natural',bridge+sign*U*.203*N,.165*N,.71*N,skin,'contour',-.10)
        light('nose.bridge',bridge+sign*U*.183*N,.13*N,.59*N,skin,'contour',-.052)
    light('nose.root',p[6],.148*N,.61*N,skin,'sculpt',.16)
    light('nose.natural',bridge,.139*N,.69*N,skin,'sculpt',.14)
    light('nose.natural',tip,.193*N,.14*N,skin,'sculpt',.116)
    light('nose.upturned',tip-.05*N*V,.20*N,.18*N,skin,'sculpt',.16)
    move('nose.upturned',tip,.52*N,.5*N,-.052*N*V)
    move('nose.aquiline',p[5],.37*N,.5*N,zoom=(.072,.035))
    light('nose.aquiline',p[5],.154*N,.255*N,skin,'sculpt',.127)
    # For the submental area preserve the lip, brighten any secondary fold
    # and lift only when the area below the chin actually lies in frame.
    sub=bottom+.065*D*V
    if mask['body'] is not False:
        light('face.under_chin',sub,.32*D,.135*D,mask['body'],'shadow',.52)
        move('face.under_chin',sub,.369*D,.149*D,-.017*D*V)
    move('mouth.size',mid,.827*L,.468*L,u=lip,zoom=(.077,.085),core=.63)
    move('mouth.vertical',mid,.825*L,.466*L,-reference('mouth.vertical')*lower*down,u=lip,core=.61)
    move('mouth.rotation',mid,.815*L,.449*L,u=lip,turn=math.radians(reference('mouth.rotation')),core=.63)
    for peak in (37,267):
        move('mouth.cupid',p[peak],.13*L,.107*L,-down*.018*L,u=lip)
    move('mouth.cupid',p[0],.094*L,.08*L,down*.009*L,u=lip)
    for corner in [61,291]:
        out=unit(p[corner]-mid)
        move('mouth.expression',p[corner],.42*L,.354*L,(-.062*down+.026*out)*L,u=lip)
    for pos,r,am in [(p[0],.364,-.087),((p[14]+p[17])*.5,.325,.19)]:
        light('mouth.dimension',pos,r*L,.123*L,mask['lip'],'sculpt',am,u=lip)
    light('lines.lip',mid,.67*L,.328*L,mask['lip'],'crease',.51,u=lip)
    if length(p[14]-p[13])>.025*L:
        light('retouch.teeth',mid,.576*L,.276*L,mask['teeth'],'teeth',.56,u=lip)
    mix('lip.petal',mouth__cupid=.76,mouth__upper=.6,mouth__lower=.46,mouth__width=-.22)
    mix('lip.pout',mouth__upper=.79,mouth__lower=.86,mouth__width=-.39,mouth__dimension=.69)
    mix('lip.full',mouth__upper=.87,mouth__lower=.94,mouth__width=.37,mouth__dimension=.49)
    mix('lip.corners',mouth__smile=.87)
    mix('lip.plump',mouth__upper=.72,mouth__lower=.74)
    mix('lip.narrow',mouth__width=-.73)

    forehead=.46*p[9]+.54*top
    light('lines.forehead',forehead,.393*D,.176*D,skin,'crease',.62)
    light('volume.forehead',forehead,.329*D,.181*D,skin,'volume',.39)
    light('volume.chin',p[200],.165*D,.116*D,skin,'volume',.45)
    move('lift.forehead',forehead,.405*D,.216*D,-.016*D*V)
    if single and mask['body'] is not False:
        light('finish.body',bottom+.45*D*V,1.48*D,1.03*D,mask['body'],'smooth',.44,core=.78)
        light('finish.body',bottom+.45*D*V,1.48*D,1.03*D,mask['body'],'tone',1.9,-.55,-.56,core=.78)
        light('lines.neck',bottom+.173*D*V,.412*D,.252*D,mask['body'],'crease',.53)
    # Perceptual lightness and opposing hue directions, in each face's
    # own protected skin mask. Parameters are absolute endpoints at 100.
    for uid,params in {
        'tone.rose':(3.2,2.47,-1.),'tone.cool':(3.8,-.5,-2.38),'tone.warm':(3.,.3,2.53),
        'tone.wheat':(-4.,.94,3.93),'tone.tan':(-8.,.84,2.55),
        'retouch.brighten':(6.,-.42,-.91),'finish.fresh':(3.,1.07,-.93),
        'finish.bronze':(-5.,1.24,3.1),'finish.bare':(.67,-.86,-.62),
        'finish.cream':(2.,.46,.88),'finish.soft':(2.3,.49,-.51)
    }.items():
        light(uid,C,.645*D,.657*F,skin,'tone',*params,core=.86)
    for uid,op,am in [
        ('skin.smooth','smooth',.57),('skin.texture','texture',.59),
        ('skin.glare','shine',.71),('tone.even','balance',.68),
        ('retouch.spots','spot',.9),('finish.original','balance',.216),
        ('finish.original','texture',.088),('finish.fresh','smooth',.26),
        ('finish.cream','smooth',.47),('finish.cream','balance',.32),
        ('finish.soft','smooth',.61),('finish.soft','shine',.27),
        ('finish.satin','shine',.49),('finish.satin','texture',.32),
        ('finish.bare','balance',.37),('finish.bare','smooth',.19),
        ('finish.matte','shine',.8),('finish.matte','balance',.31),
        ('finish.bronze','definition',.3),('finish.dewy','balance',.20),
        ('style.soft','balance',.23)]:
        light(uid,C,.645*D,.657*F,skin,op,am,core=.86)
    for family in ('volume','lines','lift'):
        mix(family+'.all',**{key.replace('.','__'):.76 for key in list(B.rows)
                            if key.startswith(family+'.')})
    mix('contour.taper_jaw',face__jaw_width=-.79,face__taper=.18)
    mix('contour.balance_chin',face__chin_length=(-.53 if lower>.46*D else .45),
        face__chin_tip=.29,face__smooth_curve=.22)
    mix('contour.cheeks',face__slim=.7,face__cheekbones=-.18)
    mix('contour.soften',face__smooth_curve=.94,face__jaw_width=-.22,face__temples=.13)
    mix('style.classic',face__slim=.41,eye__size=.46,face__smooth_curve=.33,mouth__smile=.16)
    # Each preset has a structural component and independent finishing cues.
    # Preserve recognizable differences, in particular between bold and fresh.
    mix('style.bold',face__slim=.42,lift__jaw=.37,face__jaw_edge=.56,brow__tilt=.54,
        brow__peak=.25,eye__tilt=.22,nose__root=.32)
    mix('style.fresh',face__smooth_curve=.39,face__slim=.19,
        eye__height=.21,retouch__under_eye=.27,finish__original=.34)
    mix('style.youthful',ratio__middle=-.36,face__chin_length=-.53 if lower>.37*D else -.18,
        face__chin_tip=-.27,eye__size=.48,volume__mid=.64,finish__blush=.25)
    mix('style.soft',brow__peak=-.24,nose__root=-.23,face__smooth_curve=.53,
        mouth__dimension=-.22,finish__bare=.28)
    return B.rows


def pose_recipes(p,w,h,masks=None,*,single=True):
    if p.shape==(33,3):
        # Face and pose tools have distinct subject numbering. The segmenter
        # alone cannot tell a visible limb from a guessed joint behind clothing.
        p=np.where(p[:,2:3]>=.50,p[:,:2],np.nan)
    if p.shape!=(33,2) or not single or not np.isfinite(p[[11,12,23,24]]).all():return {}
    body_mask=None if masks is None else 1-masks['background']
    def visible(point):
        x,y=point
        if not 1<=x<w-1 or not 1<=y<h-1:return False
        if body_mask is None:return True
        r,c=body_mask.shape
        return body_mask[int(y*r/h),int(x*c/w)]>.22
    if not all(visible(p[i]) for i in (11,12)):return {}
    neck=(p[11]+p[12])*.5
    hip=(p[23]+p[24])*.5
    W=length(p[12]-p[11])
    T=length(hip-neck)
    if W<40 or not .55*W<T<3.25*W:return {}
    V=unit(hip-neck)
    U=-normal(V)
    if V[1]<.55:return {}
    B=Book(max(W,1.84*T),U,w,h)
    move,mix=B.move,B.mix
    trunk=visible(hip) and all(visible(p[i]) for i in (23,24))
    S=length(p[24]-p[23])
    waist=neck+.67*T*V
    if visible(p[0]) and .2*W<length(neck-p[0])<1.6*W:
        move('body.neck',neck-.18*W*V,.345*W,.35*W,zoom=(-.079,.059))
        move('proportion.head_shoulders',p[0],.55*W,.59*W,zoom=(-.049,-.049),core=.59)
    for i in (11,12):
        shoulder=p[i]
        sign=1 if (shoulder-neck)@U>0 else -1
        out=sign*U
        move('body.shoulder_width',shoulder,.45*W,.37*W,.048*W*out)
        move('body.square',shoulder,.4*W,.37*W,-.064*W*V)
        move('body.relax_shoulders',shoulder,.49*W,.42*W,(.036*out+.033*V)*W)
        elbow,wrist=p[i+2],p[i+4]
        for a,b in ((shoulder,elbow),(elbow,wrist)):
            axis=b-a
            if not (visible(a) and visible(b) and .35*W<length(axis)<1.85*W):continue
            if abs(((a+b)*.5-neck)@U)<.3*W:continue
            move('body.arm',(a+b)*.5,.247*W,.72*length(axis),
                 u=-normal(unit(axis)),zoom=(-.123,0),core=.29)
    if trunk and .25*W<S<1.35*W:
        move('body.torso',(hip+neck)*.5,.878*W,.788*T,zoom=(-.08,0),core=.54)
        move('body.waist',waist,.74*W,.34*T,zoom=(-.109,0),core=.46)
        move('body.hips',hip,.827*W,.38*T,zoom=(.061,.025),core=.50)
        for sign in (-1,1):
            move('body.waist_curve',waist+.31*W*sign*U,.344*W,.315*T,-.043*W*sign*U)
            move('body.chest',neck+.29*T*V+.187*W*sign*U,.268*W,.25*T,
                 -.012*T*V,zoom=(.077,.058),core=.39)
        matte=None if masks is None else Matte(np.rint(255*body_mask))
        B.light('figure.definition',neck+.47*T*V,.675*W,.67*T,matte,'definition',.55,core=.62)
        feet=[]
        for i in (23,24):
            knee,ankle=p[i+2],p[i+4]
            for a,b in ((p[i],knee),(knee,ankle)):
                delta=b-a
                if not (visible(a) and visible(b) and .27*T<length(delta)<1.65*T):continue
                move('body.leg_width',(a+b)*.5,.269*W,.72*length(delta),
                     u=-normal(unit(delta)),zoom=(-.109,0),core=.39)
            if visible(knee) and visible(ankle) and (ankle-hip)@V>.95*T:feet.append(ankle)
        if len(feet)==2:
            foot=np.mean(feet,axis=0)
            L=(foot-hip)@V
            if L<3*T:
                # Raise the waist and knee progressively, anchor the floor.
                move('body.leg_length',hip,.927*W,.79*T,-V*.046*L,core=.29)
                move('body.leg_length',(hip+foot)*.5,.86*W,.445*L,-V*.024*L,core=.34)
                mix('proportion.legs',body__leg_length=.74)
                mix('proportion.balance',body__leg_length=.44,body__waist=.31,body__shoulder_width=.17)
        mix('proportion.waist_hip',body__waist=.72,body__hips=.66)
        mix('figure.hourglass',body__waist_curve=.61,body__hips=.79,body__torso=.21)
        mix('figure.lean',body__torso=.71,body__waist=.29,body__arm=.53,body__leg_width=.66)
    mix('figure.classic',body__torso=.35,body__shoulder_width=.18,body__waist=.28,
        body__leg_width=.35,body__leg_length=.46,body__arm=.26)
    mix('figure.natural',body__relax_shoulders=.29,body__waist_curve=.32,body__leg_width=.24)
    mix('figure.slender',body__torso=.55,body__leg_length=.68,body__leg_width=.65,body__arm=.47)
    mix('figure.posture',body__square=.63,body__neck=.6,body__shoulder_width=.21)
    return B.rows
