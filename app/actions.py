"""One edit API shared by browser, SDK and agents."""
from . import state as store, vision
from .state import get,commit,dump,validate,Conflict,Mask,Tone,DEFAULT_PANEL
from .media import *
from .pixels import render,alpha,export,big_lock
import re
from copy import deepcopy
from . import custom, rawtherapee

def clean_preview(d,patch,*,draft=0,defer=False,moving=False):
    s=deepcopy(d['state'])
    if not patch: return d
    if not isinstance(patch,dict) or set(patch)-{'tone','develop','points','mask','layers','heal','panel','params','look','warp','values','warpEnabled','toneStage','axes'}:
        raise ValueError('需使用专用命令处理此属性')
    fast=None
    if 'develop' in patch:
        result=(rawtherapee.defer(d['meta'],s,patch['develop']) if defer else
                rawtherapee.develop(d['meta'],s,patch['develop'],draft=draft,moving=moving))
        fast=result.pop('_draft',None)
        s.update(result)
    if 'toneStage' in patch:
        if not s['custom']:raise ValueError('当前照片没有自定义算法')
        s['custom']['toneStage']=patch['toneStage']
    if 'tone' in patch:
        if not isinstance(patch['tone'],dict) or set(patch['tone'])-{'localEV','localSat'}:
            raise ValueError('全局调色请使用 patch.develop，例如 exposure、contrast、temperature')
        s['tone'].update(patch['tone'])
    if 'mask' in patch:s['mask'].update(patch['mask'])
    if 'params' in patch:
        if not s['custom'] or not set(patch['params'])<=set(s['custom']['params']):raise ValueError('未知扩展参数')
        s['custom']['params'].update({k:float(v) for k,v in patch['params'].items()})
    for key in ('points','layers','panel','look'):
        if key in patch:s[key]=patch[key]
    if 'heal' in patch:
        s['layers']=[*s['layers'],store.Heal.model_validate(patch['heal']).layer()]
    if 'warp' in patch:s['warp']=patch['warp']
    if 'axes' in patch:
        from .portrait_axes import resolve
        s['axes']=resolve(d,patch['axes'])
    if 'values' in patch:store.motion.set_values(s,patch['values'])
    if 'warpEnabled' in patch:
        if not s.get('warp'):raise ValueError('未加载自主修形方案')
        s['warp']['enabled']=patch['warpEnabled']
    return {**d,'state':validate(s,d['meta']),**({'_draft':fast} if fast is not None else {})}
def freeze_mask(d,rect=None):
    meta=d['meta'];a=alpha(d['state']['mask'],meta,meta['w'],meta['h'],rect)
    if a is None or not a.any():raise ValueError('请先选取需要处理的区域')
    return a
def make_preset(meta,master,kind,person):
    from .vision import landmarks
    is_pose=kind in ('shoulders','waist')
    rows=landmarks(master,'pose' if is_pose else 'face')
    if not (0<=person<len(rows)):raise ValueError('没有识别到对应人物，请在画布手动放置控制点')
    xy=np.array(rows[person])*[meta['w'],meta['h']]
    li,ri=(11,12) if is_pose else (234,454)
    width=np.linalg.norm(xy[li]-xy[ri])
    if width<12:raise ValueError('人物太小，请改用手动控制点')
    horizontal=(xy[ri]-xy[li])/width
    if horizontal[0]<0:horizontal=-horizontal
    vertical=np.array([-horizontal[1],horizontal[0]])
    center=(xy[ri]+xy[li])*.5
    if kind=='waist':
        xy[[23,24]]=xy[[11,12]]*.34+xy[[23,24]]*.66
    defs={'cheeks':[(234,.020,0,.32,'面颊 A'),(454,.020,0,.32,'面颊 B')],
          'soft':[(172,-.020,0,.3,'下颌 A'),(397,-.020,0,.3,'下颌 B'),(152,0,-.015,.20,'下巴')],
          'lips':[(0,0,-.010,.10,'上唇'),(17,0,.010,.09,'下唇')],
          'mouth':[(61,.014,0,.13,'唇角 A'),(291,.014,0,.13,'唇角 B')],
          'jaw':[(172,.028,0,.30,'下颌 A'),(397,.028,0,.30,'下颌 B')],
          'chin':[(152,0,.028,.28,'下巴')],
          'smile':[(61,0,-.014,.12,'嘴角 A'),(291,0,-.014,.12,'嘴角 B')],
          'shoulders':[(11,-.028,0,.38,'肩线 A'),(12,-.028,0,.38,'肩线 B')],
          'waist':[(23,.027,0,.4,'腰侧 A'),(24,.027,0,.4,'腰侧 B')]}
    if kind not in defs:raise ValueError('未知预设')
    result=[]
    for n,squeeze,dy,radius,label in defs[kind]:
        delta=width*(horizontal*squeeze*np.sign((center-xy[n])@horizontal)+vertical*dy)
        result.append(dict(name=label,x=xy[n,0],y=xy[n,1],dx=delta[0],dy=delta[1],r=max(5,radius*width)))
    return result

def apply(doc,body,actor):
    op=body.get('op','edit');base=body['base']
    # Only explicitly opted-in browser gestures may commit parameters first.
    # Imported profiles and agent operations keep their synchronous validation.
    patch=body.get('patch') or {}
    develop=patch.get('develop',{}) if isinstance(patch,dict) else {}
    deferred=(actor=='user' and body.get('background') is True and
              (op in ('undo','redo','goto','pause','reset') or
               (op=='edit' and isinstance(develop,dict) and not {'pp3','profile'}.intersection(develop))))
    d=get(doc,resolve=False);s=d['state'];m=d['meta']
    rid=body.get('request','')
    fingerprint=hashlib.sha256(dump(body).encode()).hexdigest()
    if rid:
        with store.db() as c:
            r=c.execute('select fingerprint from requests where doc=? and request=?',(doc,rid)).fetchone()
        if r:
            if r[0]!=fingerprint:raise Conflict('重复请求 ID 内容不同')
            return d if deferred or not rawtherapee.pending(s) else get(doc)
    if d['rev']!=base:raise Conflict('版本已更新，请重新观察')
    if actor!='user' and (d['paused'] or op in ('pause','unlock')):raise Conflict('用户已接管或锁定')
    if actor!='user' and s['protection'] and op in ('undo','redo','goto'):raise Conflict('带保护区的版本切换需用户操作')
    if not deferred and rawtherapee.pending(s):
        # Reject stale and paused agent requests before waiting for pixels.
        d=get(doc,d['head'])
        if d['rev']!=base:raise Conflict('版本已更新，请重新观察')
        s=d['state']
    label=body.get('title',op)
    if op=='edit':s=clean_preview(d,body.get('patch'),defer=deferred)['state']
    elif op=='design':
        plan=deepcopy(body['plan'])
        scope=body.get('scope','free')
        if scope not in ('free','inside','outside'):raise ValueError('作用域无效')
        if plan and scope!='free':
            with big_lock:
                plan['scope']=put(freeze_mask(d))
                plan['inverse']=scope=='outside'
        s['warp']=plan
        if 'panel' in body:s['panel']=body['panel']
        elif not plan:s['panel']=DEFAULT_PANEL
        elif '<WarpEditor' not in s['panel']:s['panel']='<WarpEditor />\n'+s['panel']
    elif op=='reset':
        s=store.initial_state(m,s['protection'])
    elif op=='ui':
        from .bridge import publish_text
        publish_text(d,body,fingerprint)
        return get(doc)
    elif op=='stroke':
        strokes=s['mask']['strokes']
        if 'index' in body:
            i=body['index']
            if type(i)!=int or not 0<=i<len(strokes) or not isinstance(body['stroke'],dict):
                raise ValueError('笔触序号或参数无效')
            strokes[i]={**strokes[i],**body['stroke']}
        else:strokes.append(body['stroke'])
    elif op=='strokes':
        batch=body.get('strokes')
        if not isinstance(batch,list) or not batch or len(batch)+len(s['mask']['strokes'])>500:
            raise ValueError('请提供非空笔触列表，蒙版最多 500 笔')
        s['mask']['strokes'].extend(batch)
    elif op in ('segment','refine','matte'):
        key=put(render(d,2048)) if s.get('warp') or s.get('axes') or s['points'] or s['layers'] or s['custom'] else s['master']
        kind=body.get('kind','person')
        if op in ('refine','matte'):
            with big_lock:
                a=freeze_mask(d)
                asset=(vision.matte if op=='matte' else vision.refine)(key,a)
                s['mask']=Mask(asset=asset,label='ViTMatte' if op=='matte' else '导向滤波').model_dump()
        elif kind=='hq':
            points=body.get('points',[])
            if len(points)>64 or any(not(0<=x<=1 and 0<=y<=1 and z in [0,1]) for x,y,z in points):raise ValueError('提示点需为 0 到 1 的归一坐标')
            box=body.get('box')
            if box and not (len(box)==4 and 0<=box[0]<box[2]<=1 and 0<=box[1]<box[3]<=1):raise ValueError('选框需为归一化的左上和右下坐标')
            asset=vision.sam(key,points,box)
        else:asset=vision.mp_data(key,'region',kind)
        if op=='segment':
            if not body.get('keep',True):s['mask']=Mask().model_dump()
            s['mask'].update(asset=asset,label=label)
    elif op=='clear_mask':
        s['mask']=Mask().model_dump()
        s['tone'].update(localEV=0,localSat=0)
    elif op=='film':
        from .looks import film
        kind=body.get('kind')
        s['look']=dict(asset=film(kind),name={'negative':'暖调负片','chrome':'冷调反转','silver':'黑白银盐'}[kind],strength=body.get('strength',1)) if kind else None
    elif op=='preset':
        s['points']+=make_preset(m,s['master'],body['kind'],int(body.get('person',0)))
    elif op=='fill':
        if not (s['mask']['strokes'] or s['mask']['asset'] or s['mask']['invert']):raise ValueError('请先建立选区')
        s['layers'].append(dict(name=label,color=body['color'],mask=deepcopy(s['mask']),opacity=body.get('opacity',1)))
    elif op=='patch':
        # A generated patch is accepted only inside the specified mask in document space.
        x,y,w,h=map(int,body['rect'])
        if x<0 or y<0 or w<=0 or h<=0 or x+w>m['w'] or y+h>m['h']:raise ValueError('补丁超出文档范围')
        with big_lock:
            a=freeze_mask(d,(x,y,w,h))
            patch=array(body['asset'])
            if body.get('resize') and patch.ndim==3 and patch.shape[2] in (3,4) and patch.shape[:2]!=(h,w):
                if abs(patch.shape[1]*h/(patch.shape[0]*w)-1)>.005:raise ValueError('补丁宽高比偏差大于 0.5%，请先对齐')
                patch=cv.resize(patch,(w,h),interpolation=cv.INTER_AREA if patch.shape[1]>w else cv.INTER_CUBIC)
            if patch.shape not in ((h,w,3),(h,w,4)) or patch.dtype!=np.uint16:raise ValueError('候选图与授权区域的分辨率不同')
            if patch.shape[2]==4:
                a=cv.multiply(a,patch[:,:,3],scale=1/65535.)
                patch=patch[:,:,:3]
            if not a.any():raise ValueError('补丁和当前蒙版没有交集')
            if actor!='user' and (w,h)==(m['w'],m['h']) and a.min()==65535:
                raise ValueError('候选图仅限局部合成，请用蒙版限定修改范围，不能整幅替换')
            z=np.zeros((m['h'],m['w'],3),'uint16');z[y:y+h,x:x+w]=patch
            mat=np.zeros((m['h'],m['w']),'uint16');mat[y:y+h,x:x+w]=a
            s['layers'].append(dict(name=label,rgb=put(z),mask=Mask(asset=put(mat),label='限定选区').model_dump()))
    elif op=='protect':
        if s['protection']:raise Conflict('请先解除当前保护区')
        with big_lock:
            a=freeze_mask(d)
            lock=dict(mask=put(a),rgb=put(render(d,0)))
            # Frozen display pixels always remain available. For deterministic
            # RT stacks, keep the immutable source revision for other profiles.
            # Never re-run a user algorithm to recover a protected region.
            if not s['custom']:
                lock['colorHead']=d['head']
            s['protection']=lock
    elif op=='unlock':s['protection']=None
    elif op=='assign_profile':
        if m.get('raw') or (s.get('rt') or {}).get('wide'):
            raise ValueError('指定输入配置仅适用于未在暗房显影的 RGB 文件')
        space=body.get('space')
        if not isinstance(space,str) or not space or len(space)>68:
            raise ValueError('未知的输入配置')
        if space=='original':
            s.update(master=m['master'],inputICC=None)
        else:
            src=Path(m['path'])
            with big_lock:
                if filehash(src)!=m['hash']:raise ValueError('原片已变化，无法指定输入配置')
                info={'space':space}
                pixels=decode(src,capture=info,assign=space)
                if pixels.shape!=(m['h'],m['w'],3) or filehash(src)!=m['hash']:
                    raise ValueError('照片或画布尺寸发生变化，原版本保持不变')
                info['master']=put(pixels)
                s.update(master=info['master'],inputICC=info)
    elif op=='develop':
        if 'settings' not in body:raise ValueError('请提供 RawTherapee settings')
        s=clean_preview(d,{'develop':body['settings']})['state']
    elif op=='custom':
        meta=body['operation']
        if meta is not None:
            k=safe_id(meta['hash'])
            if not (custom.TRUSTED/k).is_file():raise ValueError('算法未经本机确认')
            meta={'hash':k,'params':{k:float(v) for k,v in meta['params'].items()},
                  **{key:meta[key] for key in ('toneStage','panelHints','colorSpace','nativePreview') if key in meta}}
            if 'nativePreview' in meta:custom.preview_layout(meta['nativePreview'])
        s.update(custom=meta,panel=body.get('panel',DEFAULT_PANEL))
        test=clean_preview(d,{'panel':s['panel']})
        render(test,400)
    elif op not in ('undo','redo','goto','pause'):raise ValueError('未知操作')
    if op in ('design','reset','custom') or 'panel' in (body.get('patch') or {}):
        s['panelKey']=__import__('uuid').uuid4().hex
    commit(doc,base,actor,label,s,op,body.get('target'),rid,fingerprint,body.get("event"))
    return get(doc,resolve=not deferred)
