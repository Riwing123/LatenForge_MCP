"""Agent-authored motion in full-resolution document pixels.

Each independent control can drive any number of oriented pulls and sampled
2-component displacement fields. No face model, landmark indices or templates
are required. Output coordinates always refer to the same undeformed master.
"""
import math
from typing import Literal
from pydantic import BaseModel,Field,ConfigDict
from .media import np,cv,array,safe_id,put

class Strict(BaseModel):
    model_config=ConfigDict(extra='forbid',allow_inf_nan=False)
class Area(Strict):
    x:float
    y:float
    r:float=Field(gt=0)
    ry:float|None=Field(default=None,gt=0)
    angle:float=Field(default=0,ge=-3600,le=3600)
    name:str=Field('',max_length=64)
class Pull(Area):
    dx:float=0
    dy:float=0
    power:int=Field(3,ge=1,le=8)
class Pin(Area):
    core:float=Field(.7,ge=0,le=1)
class Flow(Strict):
    asset:str
    rect:tuple[int,int,int,int]
class Channel(Strict):
    id:str=Field(pattern=r'^[A-Za-z][A-Za-z0-9_]{0,47}$')
    label:str=Field(min_length=1,max_length=60)
    note:str=Field('',max_length=400)
    value:float=0
    suggested:float=1
    min:float=-1
    max:float=1
    step:float=Field(.01,gt=0)
    unit:str=Field('',max_length=10)
    pulls:list[Pull]=Field(default_factory=list,max_length=512)
    fields:list[Flow]=Field(default_factory=list,max_length=16)
class Warp(Strict):
    title:str=Field(min_length=1,max_length=80)
    note:str=Field('',max_length=1200)
    enabled:bool=True
    controls:list[Channel]=Field(min_length=1,max_length=80)
    pins:list[Pin]=Field(default_factory=list,max_length=160)
    scope:str|None=None
    inverse:bool=False

def upload(field):
    if field.dtype!=np.float32 or field.ndim!=3 or field.shape[2]!=2 or min(field.shape[:2])<2 or field.nbytes>128*1024**2:
        raise ValueError('位移场须为 H×W×2 的 float32 网格，最大 128 MiB')
    if not np.isfinite(field).all() or float(np.max(np.abs(field)))>1e5:raise ValueError('位移场数值异常')
    return put(field)
def validate(plan,d):
    if plan is None:return
    w,h=d['w'],d['h']
    if plan.scope is not None:
        m=array(plan.scope)
        if m.shape!=(h,w) or m.dtype!=np.uint16:raise ValueError('作用域必须是同尺寸的 16 位蒙版')
    ids=set()
    areas=list(plan.pins)
    for c in plan.controls:
        if c.id in ids or c.id in {'constructor','prototype','toString'}:raise ValueError('无效或重复的控制项 ID')
        ids.add(c.id)
        if not (-1e4<=c.min<=0<=c.max<=1e4 and c.min<c.max and c.min<=c.value<=c.max and c.min<=c.suggested<=c.max and c.step<=c.max-c.min):
            raise ValueError('控制范围必须包含零、当前值与建议值 '+c.id)
        if not c.pulls and not c.fields:raise ValueError('控制项没有位移定义 '+c.id)
        areas.extend(c.pulls)
        if any(max(abs(t.dx),abs(t.dy))*max(-c.min,c.max)>4*max(w,h) for t in c.pulls):raise ValueError('位移数值异常')
        for f in c.fields:
            x,y,r,b=f.rect
            if min(x,y)<0 or min(r,b)<2 or x+r>w or y+b>h:raise ValueError('场区域超出画布')
            a=array(f.asset)
            if a.ndim!=3 or a.shape[2]!=2 or a.dtype!=np.float32 or min(a.shape[:2])<2:raise ValueError('位移场格式不正确')
    if len(areas)>1024:raise ValueError('控制点过多，请合并为稠密位移场')
    for a in areas:
        if not (0<=a.x<w and 0<=a.y<h and 1<=a.r<=4*max(w,h) and 1<=(a.ry or a.r)<=4*max(w,h)):
            raise ValueError('请检查锚点位置和半径 '+a.name)

def set_values(s,values):
    plan=s.get('warp')
    if not plan:raise ValueError('当前没有自主修形方案')
    table={c['id']:c for c in plan['controls']}
    if not isinstance(values,dict) or not set(values)<=set(table):raise ValueError('未知控制项')
    for k,v in values.items():table[k]['value']=v

def intersection(rect,sx,sy,roi):
    x,y,tw,th=roi
    fx,fy,fw,fh=rect
    l,r=max(x,math.ceil(fx*sx)),min(x+tw,math.ceil((fx+fw)*sx))
    t,b=max(y,math.ceil(fy*sy)),min(y+th,math.ceil((fy+fh)*sy))
    return (l,t,r,b) if l<r and t<b else None

def sample(f,v,sx,sy,bounds,origin,target):
    # Use global pixel centres, including on partial renders. Displacement units
    # follow the full-size image, independent of the density of the input grid.
    x,y=origin
    fx,fy,fw,fh=f['rect']
    l,t,r,b=bounds
    a=array(f['asset'])
    xs=(np.arange(l,r,dtype='float64')/sx-fx)*(a.shape[1]-1)/(fw-1)
    for start in range(t,b,384):
        end=min(start+384,b)
        ys=(np.arange(start,end,dtype='float64')/sy-fy)*(a.shape[0]-1)/(fh-1)
        gx,gy=np.meshgrid(xs.astype('float32'),ys.astype('float32'))
        block=cv.remap(a,gx,gy,cv.INTER_LINEAR,borderMode=cv.BORDER_REPLICATE)
        block*=np.array([v*sx,v*sy],'float32')
        target[start-y:end-y,l-x:r-x]+=block

def compile_motion(s,d,w,h,roi):
    sx,sy=w/d['w'],h/d['h']
    packed=[]
    def pack(p,value,pin=False):
        a=math.radians(p.get('angle',0))
        # All distances are measured along document axes before the rotation.
        packed.append([p['x']*sx,p['y']*sy,p.get('dx',0)*value*sx,p.get('dy',0)*value*sy,
                       1/(p['r']*sx),1/((p.get('ry') or p['r'])*sy),math.cos(a),math.sin(a),
                       p.get('power',3),p.get('core',0)**2 if pin else 0])
    for p in s['points']:
        if p['dx'] or p['dy']:pack(p,1)
    nbase=len(packed)
    plan=s.get('warp')
    gate=flow=None
    tiles=[]
    x,y,tw,th=roi
    if plan and plan['enabled']:
        for c in plan['controls']:
            v=c['value']
            if not v:continue
            for p in c['pulls']:
                if p['dx'] or p['dy']:pack(p,v)
            for f in c['fields']:
                bounds=intersection(f['rect'],sx,sy,roi)
                if bounds:tiles.append((f,v,bounds))
    if tiles:
        # Only materialize the union's bounding box, in output-pixel coordinates.
        ls,ts,rs,bs=zip(*(b for _,_,b in tiles))
        fx,fy=min(ls),min(ts)
        values=np.zeros((max(bs)-fy,max(rs)-fx,2),'float32')
        for f,v,bounds in tiles:sample(f,v,sx,sy,bounds,(fx,fy),values)
        flow=(fx,fy,values)
    moving=len(packed)
    if moving>nbase or flow is not None:
        for pin in plan['pins']:pack(pin,0,True)
        if plan['scope']:
            mask=array(plan['scope'])
            if mask.shape!=(h,w):mask=cv.resize(mask,(w,h),interpolation=cv.INTER_AREA)
            gate=np.ascontiguousarray(mask[y:y+th,x:x+tw])
            if plan['inverse']:gate=65535-gate
    return np.asarray(packed,'float32').reshape(-1,10),nbase,moving,gate,flow
