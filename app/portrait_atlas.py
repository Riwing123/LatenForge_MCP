"""Local fitted portrait geometry. The reference is a numerical study input,
not an application dependency. All units here are measured face widths.
"""
from functools import lru_cache
import math
from typing import Literal

import cv2 as cv
import numpy as np
from pydantic import Field

from .media import ROOT
from .portrait_assets import put,array
from .warp import Strict

BANK=ROOT/'.runtime'/'portrait-v4'/'atlas.npz'

# A leading minus switches the *choice of field*, never its vector sign.
# The visible PhotoCore axis labels determine positive. A few resource
# families don't have label evidence and are mapped by observed shape.
ROUTES={
    'style.classic':'original_face','style.youthful':'youtai_face',
    'style.fresh':'guxiang_man_face','style.bold':'guxiang_man_face','style.soft':'danyan_face',
    'face.slim':'fd_face_thin','face.width':'fd_face_width','face.temples':'fd_temple',
    'face.cheekbones':'-fd_cheekbone','face.jaw_width':'-fd_underjaw',
    'face.chin_length':'-fd_jaw','face.chin_tip':'fd_pointy_chin',
    'face.hairline':'-fd_forehead','face.size':'fd_small_face','face.taper':'fd_vface',
    'face.hair_frame':'smallface_v8_shape',
    'ratio.upper':'fd_proportion_upper_atrium','ratio.middle':'fd_proportion_mid_atrium',
    'ratio.lower':'fd_proportion_lower_atrium','ratio.eye_gap':'-fd_proportion_eye_wide',
    'eye.size':'fd_eye','eye.height':'fd_eye_height','eye.width':'fd_eye_width',
    'eye.vertical':'fd_eye_position','eye.spacing':'-fd_eye_distance',
    'eye.pupil':'fd_pupil','eye.lower_lid':'fd_lower_eyelid',
    'eye.inner':'fd_inner_corner','eye.outer':'fd_outer_corner_inout',
    'eye.tilt':'-wry_eye_all','lift.eye':'fd_outer_corner',
    'brow.thickness':'fd_brow_size','brow.peak':'fd_brow_ridge','brow.vertical':'fd_brow_position',
    'brow.spacing':'-fd_brow_distance','brow.length':'fd_brow_width','brow.tilt':'fd_brow_tilt',
    'brow.arched':'eyebrow_all_4','brow.willow':'eyebrow_all_1',
    'brow.balanced':'eyebrow_all_3','brow.straight':'eyebrow_all_2',
    'nose.size':'-fd_nose','nose.ala':'-fd_nose_wing','nose.bridge':'-fd_nose_bridge',
    'nose.tip':'-fd_nose_tip','nose.vertical':'fd_nose_position','nose.root':'fd_nose_root',
    'mouth.size':'-fd_mouse','mouth.vertical':'fd_mouse_position','mouth.width':'fd_mouse_width',
    'mouth.upper':'fd_upper_lip','mouth.lower':'fd_under_lip','mouth.smile':'fd_mouse_corner',
    'mouth.cupid':'fd_lip_line','mouth.expression':'wry_smile_all','mouth.rotation':'wry_mouth_all',
}

# Weights select independently measured positive and negative targets.
# No V-face widening field exists. Use the outward jaw and cheek families.
MIX={
    'contour.taper_jaw':{'face.jaw_width':-.78,'face.taper':.27},
    'contour.cheeks':{'face.slim':.68,'face.width':.32},
    'contour.soften':{'face.jaw_width':-.18,'face.temples':.17,'face.cheekbones':-.17},
    'lip.corners':{'mouth.smile':.91},
    'lip.narrow':{'mouth.width':-.82},
    'lip.plump':{'mouth.upper':.85,'mouth.lower':.88},
    'lip.petal':{'mouth.cupid':.75,'mouth.upper':.52,'mouth.lower':.44,'mouth.width':-.24},
    'lip.full':{'mouth.upper':.83,'mouth.lower':.92,'mouth.width':.33},
    'lip.pout':{'mouth.upper':.8,'mouth.lower':.92,'mouth.width':-.34},
    'nose.upturned':{'nose.vertical':.23,'nose.tip':-.16},
    'nose.natural':{'nose.root':.35,'nose.bridge':-.26},
    'nose.aquiline':{'nose.bridge':.24,'nose.tip':.11},
}
# Conservative, distinct secondaries. The two styles deliberately share
# the contour source. Neither is just a change to eyebrow brightness.
SECONDARY={
    'style.bold':{'brow.tilt':.26,'brow.peak':.14,'lift.eye':.4,'nose.root':.21},
    'style.fresh':{'eye.height':.19,'brow.peak':-.17},
    'style.youthful':{'eye.size':.19,'ratio.middle':-.14},
    'style.soft':{'brow.peak':-.11},
    'eye.tilt':{'lift.eye':.22},
}
def sources(uid,negative=False,lower=None):
    if uid=='face.taper' and negative:
        weights={'face.jaw_width':.82,'face.width':-.21,'face.chin_tip':-.3}
    elif uid=='contour.balance_chin':
        weights={'face.chin_length':-.53 if lower is None or lower>.46 else .45,'face.chin_tip':.34}
    elif uid in MIX:
        weights=MIX[uid]
    elif uid in ROUTES:
        weights={uid:1.,**SECONDARY.get(uid,{})}
    else:
        return []
    result=[]
    for tag,amount in weights.items():
        route=ROUTES[tag]
        neg=(amount<0) ^ route.startswith('-') ^ (negative and uid!='face.taper')
        result.append((route.lstrip('-')+('_neg' if neg else '_pos'),abs(amount)))
    return result


@lru_cache(1)
def bank():
    if not BANK.is_file():return None
    with np.load(BANK,allow_pickle=False) as archive:
        fields={k:archive[k].astype('float32') for k in archive.files}
    if (len(fields)!=100 or fields['anchors'].shape!=(111,2) or fields['colour'].shape!=(32,32,32,3)
        or any(not np.isfinite(a).all() or (k not in ('colour','anchors') and
               (a.shape!=(193,193,2) or np.max(abs(a))>.15)) for k,a in fields.items())):
        raise ValueError('人像参考数据不完整，请重新生成本地校准表')
    return fields


class Mesh(Strict):
    # Source coordinates, immutable reference-free forward displacements.
    side: Literal['left','right','both']
    asset: str=Field(pattern='^[0-9a-f]{64}$')
    origin: tuple[int,int]
    pitch: float=Field(gt=0)
    weight: float=Field(ge=0,le=4)


# Correspondences inferred from the statistical template, not an assertion
# about the original engine's internal landmark ordering.
POINTS={
 0:127,3:234,6:132,8:58,10:172,12:150,14:149,16:152,
 18:378,20:379,22:397,24:288,26:361,29:454,32:356,
 33:70,34:63,35:105,36:66,37:107,38:336,39:296,40:334,41:293,42:300,
 43:168,44:6,46:1,49:2,52:33,53:160,54:158,55:133,56:153,57:144,
 58:362,59:385,60:387,61:263,62:373,63:380,74:468,77:473,82:98,83:327,
 84:61,86:37,87:0,88:267,90:291,93:17,98:13,102:14,108:10
}
LIFT_AXES={'face.slim','face.width','face.taper','face.jaw_width','face.cheekbones',
           'contour.cheeks','contour.taper_jaw','face.size'}
DETAIL_AXES=set(SECONDARY)|{'nose.natural','nose.aquiline','nose.upturned',
                            'nose.root','nose.bridge','lip.full','lip.pout','style.soft'}
RES=176

# These profiles apply only to the two direct controls. A style or another
# preset may share their atlas keys without inheriting this extra travel.
# From the temple (F127/356) via F234/454, F93/323, F132/361, F58/288
# toward the chin. Narrowing and widening have different peaks and tails.
# Tuple: along-edge weights, anatomical travel, horizontal atlas mix, easing.
CONTOURS={
    ('face.slim',False):((.10,.44,.76,.95,1,.91,.73,.47,.24,.08,0),.96,.76,.35),
    ('face.slim',True): ((.08,.33,.66,.89,.98,1,.91,.68,.38,.13,0),.88,.78,.24),
    ('face.cheekbones',True): ((.48,.94,1,.65,.19,0),.81,.82,.32),
    ('face.cheekbones',False):((.51,.97,.90,.46,.10,0),.69,.78,.24),
}


def _rim_path(stroke,profile,D):
    # Preserve the local contrast refinement, the two feather widths and
    # organ clearances measured by face_axes. Give the upper edge a smooth
    # lead-in, so the temple does not end in an indentation at eye height.
    path=np.asarray(stroke['path'],dtype=float).copy()
    path[:,2]=profile
    top=path[0].copy()
    top[:2]-=.145*D*np.asarray(stroke['tangent'])
    top[2]=0
    return np.vstack([top,path])


def _rbf(points,centers):
    d=points[:,None]-centers[None,:]
    r=(d*d).sum(-1)
    return np.exp(-r/.045)+.45*np.exp(-r/.005)


class Frame:
    """Fit once per subject. Pull back positions, rotate vectors separately."""
    def __init__(self,p,w,h,atlas):
        u=(p[263]+p[362]-p[33]-p[133]).astype(float)
        if u[0]<0:u=-u
        u/=np.linalg.norm(u)
        self.axes=np.array([u,[-u[1],u[0]]])
        self.D=float(abs((p[454]-p[234])@u))
        self.pitch=self.D/RES
        self.center=p[[33,133,362,263]].mean(0)
        self.p=(p-self.center)@self.axes.T/self.D
        self.size=(w,h)
        self.lower=self.p[152,1]-self.p[2,1]
        self.atlas=atlas
        self._cache={}
        self._mapped=False

    def fit(self):
        # Fit a smooth inverse correspondence in the subject's own frame.
        # Outer samples converge to the similarity transform. A regularizer
        # avoids chasing closed lips, blink points and iris reflections.
        source=self.atlas['anchors'][list(POINTS)]
        target=self.p[list(POINTS.values())]
        error=source-target
        weights=np.minimum(1.,.14/np.maximum(.001,np.linalg.norm(error,axis=1)))
        coeff=np.linalg.solve(_rbf(target,target)+.088*np.eye(len(target)),error*weights[:,None])
        rad=1.54
        self.origin=np.floor(self.center/self.pitch-rad*RES).astype(int)
        size=2*int(np.ceil(rad*RES))+2
        coords=np.linspace(0,size-1,89)
        pts=np.stack(np.meshgrid(coords,coords),axis=-1)
        local=((pts+self.origin)-self.center/self.pitch)@self.axes.T/RES
        delta=_rbf(local.reshape(-1,2),target)@coeff
        delta=delta.reshape(89,89,2).astype('float32')
        frac=np.arange(size,dtype='float32')*(88/(size-1))
        xx,yy=np.meshgrid(frac,frac)
        delta=cv.remap(delta,xx,yy,cv.INTER_CUBIC,borderMode=cv.BORDER_REPLICATE)
        y,x=np.indices((size,size),dtype='float32')
        x+=self.origin[0]
        y+=self.origin[1]
        x*=self.pitch
        y*=self.pitch
        w,h=self.size
        margin=np.minimum.reduce([x,w-1-x,y,h-1-y])
        border=np.clip(margin/(.06*self.D),0,1)
        q=(np.stack((x,y),axis=2)-self.center.astype('float32'))@self.axes.T.astype('float32')/self.D
        self.local=q.astype('float32')
        # Fade at the image boundary and reduce travel on strongly foreshortened sides.
        wings=np.abs(self.p[[234,454],0]-self.p[1,0])
        self.safe=border*border*(3-2*border)
        self.safe*=np.where(q[:,:,0]<0, min(1.,wings[0]/.345),min(1.,wings[1]/.345))
        self.map=((q+delta)*72+88).astype('float32')
        self._mapped=True

    def field(self,key,side,rim=None):
        pair=key,side,rim is not None
        if pair in self._cache:return self._cache[pair]
        if not self._mapped:self.fit()
        raw=self.atlas[key]
        if key.startswith('fd_pupil_'):
            f=self._radial(raw)
        else:
            f=cv.remap(raw,self.map,None,cv.INTER_LINEAR,borderMode=cv.BORDER_CONSTANT)
        if rim is not None:
            self._contour(f,*rim)
        if side!='both':
            # Screen sides do not depend on model labels. Keep an untouched
            # half at zero even on the opposite side of a linked edit.
            u=self.local[:,:,0]*(1 if side=='right' else -1)
            k=np.clip(u/.043,0,1)
            f*=(k*k*(3-2*k))[:,:,None]
        f*=self.safe[:,:,None]
        if not key.startswith('fd_pupil_'):f=cv.GaussianBlur(f,(5,5),.64)
        x,y,w,h=cv.boundingRect((np.max(np.abs(f),axis=-1)>1e-6).astype('uint8'))
        if w*h==0:return None
        l,t=max(0,x-3),max(0,y-3)
        # Store in local facial axes. The optional vertical weight is applied
        # during composition, so changing taste never rewrites a source mesh.
        cut=f[t:y+h+3,l:x+w+3]
        result=(put(cut.astype('float16')),tuple((self.origin+[l,t]).tolist()))
        self._cache[pair]=result
        return result

    def _contour(self,f,stroke,uid,negative):
        """Combine forward motion in face space before the joint inverse."""
        from .portrait_flow import _raster
        profile,travel,mix,_=CONTOURS[uid,negative]
        path=_rim_path(stroke,profile,self.D)
        l,t,g=_raster(self.pitch,tuple(stroke['tangent']),tuple(map(tuple,path)),
                      tuple(map(tuple,stroke.get('locks',()))))
        l-=self.origin[0]
        t-=self.origin[1]
        x,y=max(0,l),max(0,t)
        r,b=min(f.shape[1],l+g.shape[1]),min(f.shape[0],t+g.shape[0])
        if r<=x or b<=y:
            f.fill(0)
            return
        # Only the selected cheek moves. The reference's original lift
        # survives inside the contour, without magnifying vertical motion.
        ribbon=g[y-t:b-t,x-l:r-l]
        gate=np.clip(ribbon/.54,0,1)
        area=f[y:b,x:r]
        f[:y]=0
        f[b:]=0
        f[y:b,:x]=0
        f[y:b,r:]=0
        area*=(gate*gate*(3-2*gate))[:,:,None]
        step=float(self.axes[0]@stroke['delta'])/self.D
        area[:,:,0]=area[:,:,0]*mix+ribbon*((-1 if negative else 1)*step*travel)

    def _radial(self,raw):
        # The reference has tangential drift and extends into the sclera.
        # Estimate independent radial strains on a ring, not the translation
        # at the eye centre. The iris landmarks are only an outer constraint.
        from .portrait_geometry import PATHS
        theta=np.arange(32)*np.pi/16
        unit=np.stack((np.cos(theta),np.sin(theta)),axis=1).astype('float32')
        f=np.zeros_like(self.local)
        for k,i in enumerate((468,473)):
            c=self.atlas['anchors'][74+3*k]
            pts=(c+.018*unit)*72+88
            vectors=cv.remap(raw,pts[:,None,:],None,cv.INTER_LINEAR)[:,0]
            strain=np.clip(np.median((vectors*unit).sum(axis=1))/.018,-.3,.3)
            r=np.median(np.linalg.norm(self.p[i+1:i+5]-self.p[i],axis=1))
            eye=self.p[PATHS['eye'][k]]
            center=self.p[i]
            if r<=0:continue
            delta=self.local-center.astype('float32')
            t=np.linalg.norm(delta,axis=2)/r
            # Leave a rim undisturbed. Smoothly taper near the eyelid polygon.
            lid=np.zeros(t.shape,'uint8')
            path=(eye@self.axes*RES+self.center/self.pitch-self.origin)
            cv.fillPoly(lid,[np.rint(path).astype('int32')],1)
            dist=cv.distanceTransform(lid,cv.DIST_L2,5)
            fade=np.clip(np.minimum((.93-t)/.51,(dist-1)/max(1,.28*r*RES)),0,1)
            f+=delta*(strain*fade*fade*(3-2*fade))[:,:,None]
        return f


@lru_cache(16)
def _forward(pitch,records):
    # Invert the joint forward map numerically. Summing independently inverted
    # flows would leave seams where the eye and a face style meet.
    from .portrait_flow import _bounds
    tiles=[]
    for asset,origin,angle,vertical,gain in records:
        v=array(asset)
        if (v.ndim!=3 or v.shape[-1]!=2 or v.dtype!=np.float16 or
                max(v.shape[:2])>600 or not np.isfinite(v).all()):
            raise ValueError('无效的人像校准网格')
        a,b=angle
        mat=np.array([[a,b],[-b*vertical,a*vertical]],'float32')
        tiles.append((*origin,v.astype('float32')@(mat*(gain*RES))))
    x,y,field=_bounds(tiles)
    for l,t,v in tiles:
        field[t-y:t-y+len(v),l-x:l-x+v.shape[1]]+=v
    # Bound the local Jacobian of the *combined* correction. Diffuse only
    # steep gradients first. A difficult eyelid must not shrink the whole face.
    for _ in range(5):
        dy,dx=np.gradient(field,axis=(0,1))
        grad=np.sqrt(np.sum(dx*dx+dy*dy,axis=2))
        if grad.max()<.78:break
        blend=cv.GaussianBlur(np.clip((grad-.51)*3.7,0,1),(7,7),1.2)
        field+=(cv.GaussianBlur(field,(9,9),1.85)-field)*blend[:,:,None]
    dy,dx=np.gradient(field,axis=(0,1))
    peak=np.max(np.sqrt(np.sum(dx*dx+dy*dy,axis=2)))
    if peak>.85:field*=.85/peak
    yy,xx=np.indices(field.shape[:2],dtype='float32')
    offset=field
    for _ in range(7):
        nxt=cv.remap(field,xx-offset[:,:,0],yy-offset[:,:,1],cv.INTER_LINEAR)
        if cv.norm(nxt,offset,cv.NORM_INF)<.004:
            offset=nxt
            break
        offset=nxt
    result=np.ascontiguousarray(offset*np.float32(pitch),dtype='float32')
    result.flags.writeable=False
    return x,y,result


def mesh_grids(axes):
    groups={}
    for a in axes:
        for m in a.get('meshes',()):
            records=groups.setdefault((a['person'],m['pitch']),[])
            records.append((m['asset'],tuple(m['origin']),tuple(a['basis']),a['vertical'],m['weight']*a['gain']))
    for (_,pitch),records in groups.items():
        yield pitch,*_forward(pitch,tuple(sorted(records)))


# The remaining two-way controls use specifically designed reverse gestures
# with their own pivot, support, travel and taper. Other axes use measured
# positive/negative fields above, including a separate widening recipe for V.
REVERSE={
    # offset of centre in local axes, radii, travel and full weight core
    'face.vertical':(0,.045,1.01,.91,.92,.68),
    'face.horizontal':(-.042,0,.98,1.04,.97,.69),
    'face.rotation':(-.012,-.051,1.04,.93,.97,.72),
    'ratio.crown':(0,.073,.93,.83,.74,.24)
}


def calibrated(rows,p,w,h,kind):
    """Preserve the per-person eligibility tests. Resolve directions lazily."""
    if not rows:return rows
    frame=None
    atlas=bank()
    if kind=='face' and ('face.slim' in rows or 'face.size' in rows) and atlas is not None:
        frame=Frame(p,w,h,atlas)
    result={}
    for uid,sides in rows.items():
        result[uid]={side:[dict(kind='fitted',parts=parts,frame=frame,model=kind)]
                     for side,parts in sides.items()}
    return result


def _branch(uid,raw,negative,detail,colour):
    k=raw.get('kind','stroke')
    part={name:v for name,v in raw.items() if name not in ('pitch','kind')}
    sign=-1 if negative else 1
    if k=='paint':
        if part.get('mask') is not None:part['mask']=part['mask'].freeze()
        if part['op']=='smooth':
            part['op']='surface'
            if uid=='skin.smooth':part['params']=[1,0,0]
        if uid=='retouch.brighten' and colour is not None:
            part.update(op='whiten',params=[1,0,0],colour=put(colour))
        q=sign*(detail if uid in DETAIL_AXES else 1)
        part['params']=[v*q for v in part['params']]
    elif k=='lens':
        motion=np.asarray(part['motion'],float)
        if negative and uid in REVERSE:
            a,b,sx,sy,amp,core=REVERSE[uid]
            x,y,rx,ry,c,s,_=part['area']
            part['area']=[x+a*rx*c-b*ry*s,y+a*rx*s+b*ry*c,rx*sx,ry*sy,c,s,core]
            motion*=amp
        part['motion']=(sign*motion).tolist()
    else:
        part['delta']=[sign*v for v in part['delta']]
    return ('lenses' if k=='lens' else k+'s'),part


def freeze_fitted(s,recipe,tuning):
    from .portrait import FEATURES
    uid,negative=s.id,s.value<0
    frame,parts=recipe['frame'],recipe['parts']
    strength,detail=tuning
    x=abs(s.value)/100.
    weights=sources(uid,negative,frame.lower) if frame is not None else []
    layer=dict(s.model_dump(),version=4,pitch=parts[0]['pitch'],model=recipe['model'],
               basis=frame.axes[0].tolist() if frame is not None else [1.,0.],
               gain=x*strength,vertical=detail if uid in LIFT_AXES else 1.,
               tuning=[strength,detail],meshes=[],strokes=[],lenses=[],paints=[])
    # Use the visible subject's two sides independently even in linked mode.
    sides=('left','right') if s.side=='both' and FEATURES[uid].get('paired') else (s.side,)
    contour=CONTOURS.get((uid,negative))
    edges={p['side']:p for p in parts if contour and 'path' in p}
    for i,(key,w) in enumerate(weights):
        for side in sides:
            rim=(edges[side],uid,negative) if side in edges else None
            tile=frame.field(key,side,rim)
            if tile is None:continue
            asset,origin=tile
            layer['meshes'].append(dict(asset=asset,origin=origin,side=side,pitch=frame.pitch,
                                        weight=w*(detail if i and uid in SECONDARY else 1)))
    colour=bank()['colour'] if uid=='retouch.brighten' and bank() is not None else None
    for part in parts:
        # Replace former geometry in full. Keep independent relighting and
        # skin work in source coordinates. Never apply the original twice.
        if layer['meshes'] and part.get('kind')!='paint':continue
        name,frozen=_branch(uid,part,negative,detail,colour)
        layer[name].append(frozen)
    if not layer['meshes']:
        # Non-grid categories have separate response curves, learned gains
        # are applied to the shape-preserving response, not to display values.
        category=FEATURES[uid]['category']
        bend={'face':.12,'mouth':.10,'skin':.18,'body':.24}[category]
        layer['gain']=strength*x*(1+bend*(1-x)*(.5 if negative else -1))
    if contour and edges:
        profile,travel,mix,ease=contour
        # A concave, strictly increasing response. The endpoint and the
        # user's saved multiplier are both preserved by this term.
        layer['gain']=strength*x*(1+ease*(1-x))
        for stroke in layer['strokes']:
            stroke['path']=_rim_path(stroke,profile,layer['pitch']*440).tolist()
            stroke['delta']=[v*(travel+.25*mix) for v in stroke['delta']]
    return layer
