"""Model-based direct controls. Fit once on the immutable developed master.

Only the chosen controls' resolved curves are committed. Replay never needs a
model, a catalog or the original detection. Legacy native pulls stay unchanged.
"""
from functools import lru_cache
import math
import threading
from typing import Literal

import cv2 as cv
import numpy as np
from pydantic import Field

from . import vision
from .portrait import FEATURES, guidance
from .portrait_calibration import suggest
from .portrait_flow import Stroke
from .portrait_fx import Lens, Paint
from .portrait_atlas import Mesh, calibrated, freeze_fitted
from .portrait_geometry import PATHS
from .warp import Pull, Strict


class Setting(Strict):
    id: str = Field(max_length=48)
    person: int = Field(ge=0, le=5, strict=True)
    side: Literal['both','left','right']
    value: int = Field(ge=-100, le=100, strict=True)


class Change(Strict):
    master: str
    values: list[Setting] = Field(max_length=384)
    refit: int | None = Field(default=None,ge=0,le=5,strict=True)
    refitModel: Literal['face','pose']='face'


class LegacyAxis(Setting):
    pulls: list[Pull] = Field(min_length=1, max_length=4)


class CurveAxis(Setting):
    version: Literal[2]
    pitch: float = Field(gt=0)
    gain: float = Field(ge=-1,le=1)
    strokes: list[Stroke] = Field(min_length=1,max_length=4)


class LocalAxis(Setting):
    version: Literal[3]
    model: Literal['face','pose']
    pitch: float = Field(gt=0)
    gain: float = Field(ge=-1,le=1)
    strokes: list[Stroke] = Field(max_length=48)
    lenses: list[Lens] = Field(max_length=48)
    paints: list[Paint] = Field(max_length=48)


class FittedAxis(LocalAxis):
    version: Literal[4]
    gain: float = Field(ge=0,le=2)
    meshes: list[Mesh] = Field(max_length=24)
    basis: tuple[float,float]
    vertical: float = Field(ge=0,le=2)
    tuning: tuple[float,float]


Axis = LegacyAxis | CurveAxis | LocalAxis | FittedAxis


def length(v):
    return float(np.hypot(*v))


def unit(v):
    return v / max(length(v), 1e-8)


def normal(u):
    return np.array([-u[1],u[0]])


@lru_cache(None)
def reference(uid):
    f = FEATURES[uid]
    return guidance([dict(group=f['group'], label=f['label'], value=100)])


def _outline(points, gray, size, D, O):
    """Refine only near a sustained local contrast edge. Never chase a distant edge."""
    if gray is None:
        return points
    scale = np.array(gray.shape[::-1])/size
    if D*min(scale)<150:
        return points
    along = np.gradient(points,axis=0)
    n = np.column_stack((along[:,1],-along[:,0]))
    n /= np.maximum(1.,np.linalg.norm(n,axis=1,keepdims=True))
    n *= 1 if n[0]@O>0 else -1
    offsets = np.linspace(-.036,.036,31)
    coords = ((points[:,None]+n[:,None]*D*offsets[None,:,None])*scale).astype('float32')
    line = cv.remap(gray,coords,None,cv.INTER_LINEAR,borderMode=cv.BORDER_REPLICATE).astype(float)
    contrast = np.abs(line[:,4:]-line[:,:-4])
    dist = offsets[2:-2]
    score = np.maximum(contrast-8,0)*np.exp(-.5*(dist/.016)**2)
    # Suppress isolated hair strands and taper the correction into fixed ends.
    weight = np.minimum(1,score.max(1)/20)
    shift = (score@dist)/np.maximum(score.sum(1),1.) * weight
    shift = np.convolve(shift,[.2,.6,.2],'same')
    shift[[0,-1]] = 0
    return points + n*(D*shift[:,None])


# Native point budgets were based on the shortest radius of one ellipse.
# A curve can move more coherently. The multiplier maps the calibrated
# per-photo reference to a strong endpoint, with a separate anatomical cap.
# Keys are kept explicit so adding a new agent feature cannot enable direct mode.
TRAVEL = {
    'face.slim':2.05, 'face.cheekbones':1.28, 'face.jaw_width':1.65,
    'face.taper':1.32, 'face.chin_length':2.30,
    'eye.width':2.05, 'eye.inner':1.65, 'eye.outer':2.1, 'eye.tilt':2.55,
    'brow.peak':1.30, 'brow.spacing':1.40, 'brow.length':1.35,
    'nose.ala':1.85, 'mouth.width':1.45, 'mouth.smile':1.85,
    'mouth.upper':2.35, 'mouth.lower':2.25,
}


def response(value):
    """Odd, monotone. Fine around zero, more travel in the middle, soft ends."""
    x = value/100
    return x*(.85+abs(x)*(.8-.65*abs(x)))


def face_axes(p, w, h, gray=None):
    """Fit the positive endpoint on rotated anatomical frames in master pixels."""
    if p.shape != (478,2) or not np.isfinite(p).all():
        return {}
    U = unit((p[263]+p[362])-(p[33]+p[133]))
    if U[0] < 0:
        U = -U
    V = normal(U)
    def span(a,b):
        return abs(float((p[b]-p[a]) @ U))
    def dist(a,b):
        return length(p[a]-p[b])
    D, J, H, L = span(234,454), span(172,397), float((p[152]-p[2])@V), dist(61,291)
    eyes = dist(33,133),dist(263,362)
    if (U[0]<.62 or D<96 or not .45*D<J<1.15*D or not .24*D<H<.92*D
            or not .14*D<L<.75*D or min(eyes)<max(14,.61*max(eyes))
            or abs((p[1]-(p[234]+p[454])*.5)@U)>.19*D):
        return {}
    if np.any(p[[33,263,61,291,1,152]]<0) or np.any(p[[33,263,61,291,1,152]]>=[w,h]):
        return {}
    ratios = dict(height=dist(10,152)/D,jaw=J/D,eye=sum(eyes)*.5/D,
                  nose=dist(98,327)/D,mouth=L/D)
    smiling = ((p[13]+p[14]-p[61]-p[291])@V > .18*L)
    axes = {}

    def amount(uid,scale,cap):
        guide = reference(uid)
        selection = guide['selections'][0]
        # Use measured ratio/expression limits once. The ribbon has its own
        # clearance and gradient check, so omit the single-pull erosion.
        hint = suggest(guide,selection,scale_px=D,free_px=D,peak_px=0.,
                       ratios=ratios,conditions=['smiling'] if smiling else ())
        return min(cap,hint['q']*scale*TRAVEL[uid])

    def add(uid,side,tangent,points,profile,width,delta,locks=()):
        centers = np.array(points)
        t = unit(tangent)
        radii = np.broadcast_to(width,(len(profile),2))
        k = np.column_stack((centers,profile,radii))
        if (length(delta)<.16 or not np.isfinite(k).all() or min(radii.flat)<.5 or
                np.min(np.diff(centers@t))<.0005*D):
            return
        active = centers[np.abs(profile)>.3]
        if (active<0).any() or (active>=[w,h]).any():
            return
        # Check that either slider end stays on canvas for all active samples.
        reach = np.abs(np.array(profile)[:,None]*delta)
        if ((active-reach[np.abs(profile)>.3]<0).any() or
                (active+reach[np.abs(profile)>.3]>=[w,h]).any()):
            return
        item = dict(pitch=D/440,side=side,tangent=t.tolist(),delta=delta.tolist(),path=k.tolist(),
                    locks=[[*p[i].tolist(),float(core),float(fade)] for i,core,fade in locks])
        axes.setdefault(uid,{}).setdefault(side,[]).append(item)

    lip = unit(p[291]-p[61])
    if lip@U<0:
        lip = -lip
    down = normal(lip)
    arcs = []
    oval = PATHS['oval'][0]
    for k,(outer,inner,upper,lower,iris,corner,ala,wing,base,root,low,tail) in enumerate((
            (33,133,159,145,468,61,98,48,64,107,52,70),
            (263,362,386,374,473,291,327,278,294,336,282,300))):
        sign = 1 if (p[outer]-p[inner])@U>0 else -1
        side = 'right' if sign>0 else 'left'
        O = sign*U
        # temple, zygoma, upper cheek, cheek, buccal, jaw, lower jaw,
        # chin flank, chin shoulder, chin pad, chin centre
        ids = oval[29:17:-1] if k==0 else oval[7:19]
        arc = _outline(p[ids],gray,(w,h),D,O)
        arcs.append(arc)
        # With a broad smile a commissure can almost reach the far cheek.
        # Shrink the whole side's travel first, then size its corner cuff
        # from the measured clearance. A fixed cuff carves a notch in the arc.
        room = np.linalg.norm(arc[2:8]-p[corner],axis=1).min()
        cuff = min(.184*D,.88*room)
        locks = [(outer,.06*D,.07*D),(iris,.092*D,.07*D),
                 (corner,.51*cuff,.49*cuff),(13,.12*D,.07*D),(14,.12*D,.07*D),
                 ((40,270)[k],.047*D,.05*D),((91,321)[k],.047*D,.05*D),
                 (ala,.065*D,.085*D),(1,.09*D,.09*D),
                 (tail,.025*D,.045*D),(152,.035*D,.07*D)]
        def edge(uid,start,profile,slope,inside,outside,travel):
            t = unit(V-slope*O)
            width = (inside*D,outside*D) if normal(t)@O>0 else (outside*D,inside*D)
            travel = np.clip(travel,-.185*room,.185*room)
            if cuff>.025*D:
                add('face.'+uid,side,t,arc[start:start+len(profile)],profile,width,travel*O,locks)

        edge('slim',0,[0,.34,.65,.89,1,.94,.79,.57,.31,.10,0],.46,.225,.14,
             -amount('face.slim',D,.044*D))
        edge('cheekbones',0,[0,1,.94,.60,.18,0],.10,.184,.126,
             amount('face.cheekbones',D,.034*D))
        edge('jaw_width',2,[0,.16,.64,1,.91,.56,.20,0],.60,.20,.134,
             amount('face.jaw_width',J,.039*J))
        edge('taper',1,[0,.08,.22,.42,.67,.91,1,.79,.36,0],.78,.205,.14,
             -amount('face.taper',J,.050*J))

        # Each corner carries a graded length of both lids. The globe stays
        # fixed. A tilt rotates opposite ends around the eye, unlike opening.
        E = dist(outer,inner)
        t = unit(p[outer]-p[inner])
        radius = np.median([dist(iris,i) for i in range(iris+1,iris+5)])
        eye_y = ((p[upper]+p[lower])*.5-p[inner])@normal(t)
        center = (p[iris]-p[inner])@t
        if (.06*E<radius<.36*E and dist(upper,lower)>.12*E
                and min(center,E-center)>radius+.095*E):
            rim = max(dist(iris,j) for j in range(iris+1,iris+5))
            fixed = [(iris,rim+.017*E,.14*E),(168,.06*E,.20*E),
                     (tail,.09*E,.17*E),(low,.11*E,.14*E)]
            lift = sign*normal(t)
            angle = math.radians(amount('eye.tilt',1,5.5))
            width = amount('eye.width',.5*E,.066*E)
            for i,(uid,point,sense) in enumerate((('eye.inner',inner,-1),('eye.outer',outer,1))):
                along = sense*t
                anchor = p[point]
                a = anchor+np.outer([-.48,-.34,-.17,0,.12,.34],along)*E
                a[:3] += np.outer([1.,.79,.4],eye_y*normal(t))
                # Independent canthus edits taper faster than width.
                add(uid,side,along,a,[0,.05,.55,1,.69,0],.315*E,
                    amount(uid,E,.078*E)*along,fixed)
                add('eye.width',side,along,a,[0,.28,.75,1,.79,0],.355*E,
                    width*along,fixed)
                add('eye.tilt',side,along,a,[0,.27,.70,1,.77,0],.375*E,
                    -sense*(.38 if i==0 else .62)*E*angle*lift,fixed)

        # Average the upper and lower hair boundaries. The complete brow
        # thickness travels with the centreline, tapering out before the lid.
        top,bottom = PATHS['brow'][2*k:2*k+2]
        b = (p[top]+p[bottom])*.5
        B = length(b[-1]-b[0])
        brow = unit(b[-1]-b[0])
        if .12*D<B<.51*D and dist(low,upper)>.04*D:
            fixed = [(upper,.092*B,.13*B),(outer,.075*B,.13*B),
                     (inner,.083*B,.13*B),(9,.028*B,.095*B)]
            fixed.extend((j,.045*B,.12*B) for j in PATHS['eye'][k][9:16:2])
            gap = min(span(root,9),length(b[0]-p[9]))
            add('brow.peak',side,brow,b,[0,.54,1,.52,0],.285*B,
                -sign*normal(brow)*amount('brow.peak',B,.29*dist(low,upper)),fixed)
            add('brow.spacing',side,brow,[b[0]-.28*B*brow,*b[:3]],[0,1,.45,0],.255*B,
                O*amount('brow.spacing',gap,.085*B),fixed)
            add('brow.length',side,brow,[b[1],b[2],b[3],b[4],b[4]+.36*B*brow],
                [0,.15,.63,1,0],.26*B,unit(b[4]-b[2])*amount('brow.length',B,.112*B),fixed)

        # Follow the wing through the nostril rim, not the bridge or the tip.
        N = span(98,327)
        if .11*D<N<.42*D:
            fixed = [(1,.14*N,.15*N),(2,.105*N,.16*N),(0,.08*N,.18*N)]
            wing_points = [p[wing]-.29*N*V,p[wing]-.11*N*V,p[wing],p[base],p[ala],p[ala]+.20*N*V]
            add('nose.ala',side,V,wing_points,[0,.61,.95,1,.91,0],.34*N,
                O*amount('nose.ala',N,.082*N),fixed)

    chin = np.vstack((arcs[0][7:],arcs[1][10:6:-1]))
    depth = (p[152]-p[18])@V
    if depth>.06*D:
        add('face.chin_length','both',U,chin,[0,.27,.60,.92,1,.92,.60,.27,0],
            (.95*depth,.15*D),V*amount('face.chin_length',depth,.247*depth),
            [(18,.02*D,.06*D),(17,.05*D,.055*D)])

    # The dental opening and the outer lip arcs are distinct. Width stretches
    # the commissures with a gradual ramp. A smile bends each side up from the
    # original seam, preserving lip volume and the original centre of the mouth.
    outer_loop,inner_loop = PATHS['lip']
    seam = (p[inner_loop[:11]]+p[inner_loop[10:][::-1]])*.5
    middle = (p[13]+p[14])*.5
    fixed = [(2,.08*L,.13*L),(1,.08*L,.10*L),(18,.04*L,.10*L),
             (98,.079*L,.12*L),(327,.079*L,.12*L),(13,.052*L,.10*L),(14,.052*L,.10*L)]
    for k,corner in enumerate((61,291)):
        t = unit(p[corner]-middle)
        half = seam[5::-1] if k==0 else seam[5:]
        path = [middle,half[2],half[3],half[4],p[corner],p[corner]+t*.12*L,p[corner]+t*.36*L]
        space = min(dist(corner,98 if k==0 else 327),dist(corner,17))
        add('mouth.width','both',t,path,[0,.39,.58,.82,1,.81,0],.335*L,
            (-1 if k==0 else 1)*lip*amount('mouth.width',.5*L,.074*L),fixed)
        lifted = float((middle-p[corner])@down)/L
        room = min(.20*space,L*max(.018,.115-max(0.,lifted)*.55))
        add('mouth.smile','both',t,path,[0,.16,.39,.73,1,.82,0],.32*L,
            (-down+.13*t)*amount('mouth.smile',L,room),fixed)

    for name,sense in [('upper',-1),('lower',1)]:
        def arc_points(loop):
            return p[loop[:11]] if sense<0 else p[loop[10:][::-1]]
        rim,seam = arc_points(outer_loop),arc_points(inner_loop)
        # Measure the seam at the SAME lip-axis coordinate, not by index.
        # This matters near the mouth corners and on an asymmetric smile.
        if np.min(np.diff(seam@lip))<=0:
            continue
        thick = sense*(rim@down-np.interp(rim@lip,seam@lip,seam@down))
        T = float(np.median(thick[3:8]))
        if T<max(1.5,.033*L) or T>.32*L:
            continue
        fraction = np.clip(thick/T,0,1.18)*np.array([0,.14,.56,.84,.98,1,.98,.84,.56,.14,0])
        inner = np.maximum(.83*thick,.021*L)
        limit = 2 if sense<0 else 18
        outer = np.full_like(inner,min(.245*L,.87*dist(0 if sense<0 else 17,limit)))
        widths = np.column_stack((outer,inner) if sense<0 else (inner,outer))
        uid = 'mouth.'+name
        # A short gap between the lower lip and the labiomental fold must
        # not consume the top third of the slider in the gradient limiter.
        budget = min(.25*T,.29*outer[0])
        add(uid,'both',lip,rim,fraction/max(1.,max(fraction)),widths,
            sense*down*amount(uid,T,budget),[(limit,.04*L,.095*L),
                                         (61,.035*L,.07*L),(291,.035*L,.07*L)])

    result = {}
    for uid,sides in axes.items():
        expected = 2 if uid in ('eye.width','eye.tilt','mouth.width','mouth.smile') else 1
        sides = {k:v for k,v in sides.items() if len(v)==expected}
        if FEATURES[uid].get('paired') and 'left' in sides and 'right' in sides:
            sides['both'] = sides['left']+sides['right']
        if sides:
            result[uid] = sides
    return result


# Coalesce parallel warm-ups and preview requests, without retaining source images.
_prepare_lock = threading.Lock()


@lru_cache(2)
def _masks(master):
    return vision.mp_data(master,'portrait_masks')


@lru_cache(4)
def _templates(master, w, h, kind):
    from .portrait_recipes import face_recipes, pose_recipes
    rows = vision.landmarks(master, 'pose_fit' if kind=='pose' else kind)
    if not rows:return []
    try:
        masks = _masks(master)
    except (OSError,RuntimeError,ValueError,cv.error):
        # Keep contour editing if the optional segmenter isn't installed.
        # Never turn a missing skin or clothing mask into a full-frame edit.
        masks = None
    if kind=='pose':
        if masks is None:return [{} for _ in rows]
        return [calibrated(pose_recipes(np.asarray(row)*[w,h,1],w,h,masks,single=len(rows)==1),
                           None,w,h,kind) for row in rows]
    faces = [np.array(row,dtype=float)*[w,h] for row in rows]
    gray = cv.cvtColor(vision.rgb8(master),cv.COLOR_RGB2GRAY) if faces else None
    result = []
    for i, p in enumerate(faces):
        axes = face_axes(p,w,h,gray)
        if masks is not None:
            axes = face_recipes(axes,p,w,h,masks,single=len(rows)==1)
        # An overlapping second face can be foreground. Don't alter either.
        if axes and any(j!=i and len(other)>454 and
                        length(other[1]-p[1])<.59*(length(other[234]-other[454])+length(p[234]-p[454]))
                        for j,other in enumerate(faces)):
            axes = {}
        result.append(calibrated(axes,p,w,h,kind))
    return result


def prepare(master, meta, kind='face'):
    if kind not in ('face','pose') or not master:
        raise ValueError('等待显影完成后再定位人物')
    with _prepare_lock:
        return _templates(master,meta['w'],meta['h'],kind)


def available(doc, kind):
    master = doc['state']['master']
    people = prepare(master,doc['meta'],kind)
    # Only UI metadata. Keep calibrations, formulas and regions on the backend.
    return dict(master=master,kind=kind,people=[{uid:list(sides) for uid,sides in a.items()} for a in people])


def freeze(s, paths, tuning=(1.,1.)):
    """Store signed response and curve geometry. Never mutate cached templates."""
    if paths[0].get('kind')=='fitted':
        return freeze_fitted(s,paths[0],tuning)
    if s.id not in TRAVEL and 'pitch' in paths[0]:
        model = 'pose' if FEATURES[s.id]['category']=='body' else 'face'
        result = dict(s.model_dump(),version=3,pitch=paths[0]['pitch'],model=model,
                      gain=response(s.value),strokes=[],lenses=[],paints=[])
        for raw in paths:
            entry = {k:v for k,v in raw.items() if k not in ('pitch','kind')}
            kind = raw.get('kind')
            if kind=='paint':
                if entry.get('mask') is not None:
                    entry['mask'] = entry['mask'].freeze()
                result['paints'].append(entry)
            elif kind=='lens':
                result['lenses'].append(entry)
            else:
                result['strokes'].append(entry)
        return result
    if 'pitch' in paths[0]:
        strokes = [{k:v for k,v in p.items() if k!='pitch'} for p in paths]
        return dict(s.model_dump(),version=2,pitch=paths[0]['pitch'],
                    gain=response(s.value),strokes=strokes)
    pulls = [dict(p,dx=p['dx']*s.value/100,dy=p['dy']*s.value/100) for p in paths]
    return dict(s.model_dump(),pulls=pulls)


def _split(saved, side):
    """Keep the opposite half byte-for-byte when breaking a bilateral link."""
    if saved.get('version')==4:
        return dict(saved,side=side,**{k:[p for p in saved[k] if p['side']==side]
                                       for k in ('meshes','strokes','lenses','paints')})
    if saved.get('version')==3:
        return dict(saved,side=side,**{k:[p for p in saved[k] if p['side']==side]
                                       for k in ('strokes','lenses','paints')})
    if saved.get('version')==2:
        return dict(saved,side=side,strokes=[s for s in saved['strokes'] if s['side']==side])
    # V1 stored a contiguous group for each side (two pulls for eye width).
    half = len(saved['pulls'])//2
    return dict(saved,side=side,pulls=saved['pulls'][:half] if side=='left' else saved['pulls'][half:])


def resolve(doc, patch):
    """Replace the direct-control layer. Never accept client-calculated geometry."""
    change = Change.model_validate(patch)
    if not change.master or change.master != doc['state']['master']:
        raise ValueError('底图已更新，请重新定位人物')
    saved = {(a['person'],a['id'],a['side']):a for a in doc['state'].get('axes', [])}
    active, singles, result = set(), set(), []
    personal = None
    for s in change.values:
        key = (s.person,s.id,s.side)
        feature = FEATURES.get(s.id)
        if feature is None or (s.value<0 and not feature.get('ends')):
            raise ValueError('无效的人像调整或方向')
        if feature['mode']=='single':
            slot = (s.person,feature['group'])
            if slot in singles:raise ValueError('同一预设组只能选一项')
            singles.add(slot)
        slots = {(s.person,s.id,k) for k in (('left','right') if s.side=='both' else (s.side,))}
        if not s.value or active & slots:
            raise ValueError('直调数轴重复或为零')
        active.update(slots)
        unchanged = key in saved and saved[key]['value']==s.value
        refit = (unchanged and s.person==change.refit and saved[key].get('version',1)<4
                 and saved[key].get('model','face')==change.refitModel)
        if unchanged and not refit:
            result.append(saved[key])
            continue
        both = saved.get((s.person,s.id,'both'))
        if (s.side!='both' and both and both['value']==s.value and
                FEATURES.get(s.id,{}).get('paired')):
            result.append(_split(both,s.side))
            continue
        kind = 'pose' if feature['category']=='body' else 'face'
        people = prepare(change.master,doc['meta'],kind)
        choices = people[s.person].get(s.id,{}) if s.person<len(people) else {}
        if refit and s.side not in choices:
            # An obscured side keeps its original, replayable V1 geometry.
            result.append(saved[key])
            continue
        if s.side not in choices:
            raise ValueError('此人物或方向没有可靠的直调范围，请交给 Codex 按图处理')
        if personal is None:
            from .portrait_preferences import gains
            personal=gains()
        result.append(freeze(s,choices[s.side],personal.get((s.id,s.value<0),(1.,1.))))
    return result
