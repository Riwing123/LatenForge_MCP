"""16-bit tile render, editable paths, constrained layers and checkpointed protection."""
import ctypes as ct,math,re,tempfile,subprocess,sys,hashlib,json,threading
from pathlib import Path
from PIL import Image
import aggdraw
from . import warp,compute
from .media import (np,cv,ROOT,PROJECT,CACHE,EXPORT,SRGB,array,put,proxy,encode,uuid,tifffile,os,filehash,sidecar,dark_master)
native=ct.CDLL(str(ROOT/'build/photocore_v3.dll'))
P=ct.c_void_p;I=ct.c_int
native.render16.argtypes=[P]+[I]*6+[P,P,I,I,I,P,P,I,I,I,I,P,P]
native.render16.restype=None
native.blend16.argtypes=[P,P,P,I,ct.c_float,I]
native.blend16.restype=None
native.cube16.argtypes=[P,I,P,I,ct.c_float]
native.cube16.restype=None
keys='ev contrast highlights shadows sat temp tint fade vignette localEV localSat'.split()
big_lock=threading.RLock()
def vector(path,sx,sy):
    parts=re.findall(r'[MLCZ]|[-+]?(?:\d*\.?\d+)(?:[eE][-+]?\d+)?|[^\s,]',path)
    if not parts or parts[0]!='M' or parts[-1]!='Z':raise ValueError('请提供闭合的绝对 SVG 路径 M L C Z')
    shape=aggdraw.Path()
    ix=0
    while ix<len(parts):
        kind=parts[ix];ix+=1
        if kind=='Z':shape.close();continue
        n={'M':2,'L':2,'C':6}.get(kind)
        if not n or ix+n>len(parts):raise ValueError('暂只支持绝对命令 M L C Z')
        vals=[float(x)*(sx if i%2==0 else sy) for i,x in enumerate(parts[ix:ix+n])]
        if not all(abs(v)<=1e6 for v in vals):raise ValueError('SVG 坐标过大')
        {'M':shape.moveto,'L':shape.lineto,'C':shape.curveto}[kind](*vals)
        ix+=n
    return shape
def resized(key,w,h):
    a=array(key)
    if a.ndim==3 and a.shape[2]==1:a=a[:,:,0]
    if a.shape[:2]==(h,w):return a
    return cv.resize(a,(w,h),interpolation=cv.INTER_AREA if a.shape[1]>w else cv.INTER_LINEAR)
def alpha(m,d,w,h):
    if not m['asset'] and not m['strokes'] and not m['invert']:return None
    sx=w/d['w'];sy=h/d['h']
    out=resized(m['asset'],w,h).copy() if m['asset'] else np.zeros((h,w),'uint16')
    if out.ndim!=2 or out.dtype!=np.uint16:raise ValueError('蒙版格式不正确')
    for stroke in m['strokes']:
        if stroke['kind']=='path':
            img=Image.new('L',(w,h))
            pen=aggdraw.Draw(img);pen.path(vector(stroke['path'],sx,sy),aggdraw.Brush('white'));pen.flush()
            mat=np.array(img)
        else:
            mat=np.zeros((h,w),'uint8')
            pts=np.rint(np.asarray(stroke['points'])*[sx,sy]).astype('int32')
            if stroke['kind']=='polygon':cv.fillPoly(mat,[pts],255,lineType=cv.LINE_AA)
            else:
                r=max(1,round(stroke['radius']*sx))
                cv.polylines(mat,[pts],False,255,r*2,lineType=cv.LINE_AA)
                for pt in (pts[0],pts[-1]):cv.circle(mat,tuple(pt),r,255,-1,lineType=cv.LINE_AA)
        a=cv.convertScaleAbs(mat,alpha=stroke['opacity']).astype('uint16')*257
        if stroke['mode']=='subtract':out=cv.multiply(out,65535-a,scale=1/65535.)
        else:out=cv.add(a,cv.multiply(out,65535-a,scale=1/65535.))
    if m['invert']:out=65535-out
    sigma=m['feather']*sx
    if sigma>.2:
        # Three box filters approximate a Gaussian with cost independent of radius.
        n=2*round(sigma)+1
        for _ in range(3):out=cv.blur(out,(n,n))
    return out
def blend(dst,src,m,opacity=1,mode='normal'):
    if src.shape!=dst.shape or m.shape!=dst.shape[:2] or m.dtype!=np.uint16 or src.dtype!=np.uint16:
        raise ValueError('图层或 Alpha 与画布不匹配')
    src=np.ascontiguousarray(src);m=np.ascontiguousarray(m)
    native.blend16(dst.ctypes.data,src.ctypes.data,m.ctypes.data,m.size,opacity,['normal','screen','multiply'].index(mode))
def execute_custom(img,op):
    script=PROJECT/'operations'/(op['hash']+'.py')
    if not script.is_file() or filehash(script)!=op['hash']:raise ValueError('算法版本缺失或有变化')
    trusted=ROOT/'.runtime/trusted'/op['hash']
    if not trusted.is_file():raise ValueError('需由本机 CLI 显式信任此算法')
    with tempfile.TemporaryDirectory(dir=CACHE) as folder:
        folder=Path(folder)
        np.save(folder/'input.npy',img)
        (folder/'params.json').write_text(json.dumps(op['params']))
        proc=subprocess.run([sys.executable,'-I',str(ROOT/'scripts/worker.py'),str(script)],cwd=folder,
           timeout=75,capture_output=True,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        if proc.returncode:raise ValueError('扩展运行失败 '+proc.stderr.decode(errors='replace')[-300:])
        out=np.load(folder/'output.npy',allow_pickle=False)
        if out.dtype!=np.uint16 or out.shape!=img.shape:raise ValueError('扩展必须返回等尺寸 RGB16')
        return np.ascontiguousarray(out)
def render(doc,edge=1600,rect=None,source='current'):
    s,d=doc['state'],doc['meta']
    if source=='warp_diff':
        baseline={**doc,'state':{**s,'warp':None}}
        delta=cv.absdiff(render(doc,edge,rect),render(baseline,edge,rect))
        return cv.convertScaleAbs(delta,alpha=6/257.).astype('uint16')*257
    if rect:edge=0
    src=proxy(d['master'] if source=='original' else s['master'],edge)
    h,w=src.shape[:2];sx=w/d['w'];sy=h/d['h']
    if rect:
        x,y,tw,th=rect
        if min(x,y)<0 or min(tw,th)<1 or x+tw>w or y+th>h:raise ValueError('裁片超出原尺寸画布')
        if s['custom'] and source not in ('original','mask','base'):
            with big_lock:return render(doc,0,source=source)[y:y+th,x:x+tw].copy()
    else:x,y,tw,th=0,0,w,h
    roi=np.s_[y:y+th,x:x+tw]
    if source in ('original','base'):return np.ascontiguousarray(src[roi])
    usemask=source in ('overlay','mask') or s['tone']['localEV'] or s['tone']['localSat']
    m=alpha(s['mask'],d,w,h) if usemask else None
    if m is not None:m=np.ascontiguousarray(m[roi])
    if source=='mask':return m if m is not None else np.zeros((th,tw),'uint16')
    args=np.array([s['tone'][k] for k in keys],'float32')
    bounds=(x,y,tw,th)
    packed,base,moving,gate,field=warp.compile_motion(s,d,w,h,bounds)
    if field is not None:
        fx,fy,field=field
        extent=(fx,fy,field.shape[1],field.shape[0])
    else:extent=(0,0,0,0)
    img=np.empty((th,tw,3),'uint16')
    lut=None
    amount=0.
    if s.get('look') and s['look']['strength']:
        lut=array(s['look']['asset'])
        if lut.ndim!=4 or lut.shape!=(lut.shape[0],)*3+(3,) or lut.dtype!=np.float32 or not lut.flags.c_contiguous or not 2<=lut.shape[0]<=65:raise ValueError('无效 LUT 格式')
        amount=s['look']['strength']
    def layers():
        for layer in s['layers']:
            if not layer['enabled'] or layer['opacity']==0:continue
            a=alpha(layer['mask'],d,w,h)
            if a is None:continue
            if layer['rgb']:over=resized(layer['rgb'],w,h)[roi]
            else:
                over=np.empty_like(img)
                over[:]=[int(layer['color'][i:i+2],16)*257 for i in (1,3,5)]
            if over.shape!=img.shape or over.dtype!=np.uint16:raise ValueError('图层格式不正确')
            yield over,a[roi],layer['opacity'],['normal','screen','multiply'].index(layer['mode'])
    has_layers=bool(s['layers']) and not s['custom']
    active=args.any() or moving or field is not None
    on_gpu=False
    if (active or lut is not None or has_layers) and (w*h>=100000 or compute.mode()=='gpu'):
        on_gpu=compute.try_render(s['master'],src,bounds,args,packed,base,moving,gate,field,extent,m,lut,amount,img,layers if has_layers else None)
    if not on_gpu:
        def ptr(a):return None if a is None else a.ctypes.data
        if not active:img[:]=src[roi]
        else:native.render16(ptr(src),w,h,x,y,tw,th,ptr(args),ptr(packed),base,moving,len(packed),ptr(gate),ptr(field),*extent,ptr(m),ptr(img))
        if lut is not None:native.cube16(ptr(img),th*tw,ptr(lut),len(lut),amount)
    if s['custom']:img=execute_custom(img,s['custom'])
    if not on_gpu or not has_layers:
        for over,a,opacity,mode in layers():blend(img,over,a,opacity,['normal','screen','multiply'][mode])
    if s['protection']:
        lock=s['protection']
        preserved=resized(lock['rgb'],w,h)[roi]
        locked=resized(lock['mask'],w,h)[roi]
        cv.copyTo(preserved,(locked>0).astype('uint8'),img)
    if source=='overlay' and m is not None:
        tint=np.empty_like(img);tint[:]=[59750,12079,21845];blend(img,tint,m,.52)
    if source=='diff':img=cv.convertScaleAbs(cv.absdiff(img,src[roi]),alpha=4/257.).astype('uint16')*257
    return img
def export(doc,fmt):
    if fmt=='xmp':
        d=doc['meta'];s=doc['state']
        with big_lock:
            key=s.get('xmp')
            if not key:
                if not d['raw'] and not s['dt']:raise ValueError('此照片还没有 darktable 配方')
                src=Path(d['path'])
                if filehash(src)!=d['hash']:raise ValueError('原片发生变化')
                pixels,key=dark_master(src,s['dt'])
                if not np.array_equal(pixels,array(s['master'])):raise ValueError('配方无法复现，请先重新显影')
            data=sidecar(key).read_bytes()
            if hashlib.sha256(data).hexdigest()!=key:raise ValueError('显影记录校验失败')
            dst=EXPORT/(Path(d['name']).name+'-v'+str(doc['head'])+'-'+uuid.uuid4().hex[:8]+'.xmp')
            with dst.open('xb') as f:f.write(data)
            return {'name':dst.name,'bytes':len(data),'path':str(dst),'recipe':key,'head':doc['head']}
    if fmt not in ('jpg','png','tif','alpha','cutout'):raise ValueError('不支持的导出格式')
    d=doc['meta']
    with big_lock:
        img=render(doc,0,source='mask' if fmt=='alpha' else 'current')
        ext='png' if fmt in ('alpha','cutout') else fmt
        dst=EXPORT/(Path(d['name']).stem+'-'+fmt+'-v'+str(doc['head'])+'-'+uuid.uuid4().hex[:8]+'.'+ext)
        tmp=dst.with_suffix('.tmp')
        if fmt=='tif':tifffile.imwrite(tmp,img,photometric='rgb',iccprofile=SRGB,metadata=None)
        elif fmt=='cutout':
            m=render(doc,0,source='mask')
            if not np.any(m):raise ValueError('请先建立选区')
            result=cv.cvtColor(img,cv.COLOR_RGB2BGRA);result[:,:,3]=m
            tmp.write_bytes(cv.imencode('.png',result)[1].tobytes())
        else:tmp.write_bytes(encode(img,ext))
        if fmt=='tif':
            with tifffile.TiffFile(tmp) as t:
                if t.pages[0].dtype!=np.uint16 or t.pages[0].shape!=img.shape or 34675 not in t.pages[0].tags:raise ValueError('TIFF 回读失败')
        else:
            with Image.open(tmp) as im:
                if im.size!=(d['w'],d['h']):raise ValueError('尺寸回读失败')
                im.verify()
        os.replace(tmp,dst)
        return {'name':dst.name,'bytes':dst.stat().st_size,'path':str(dst),'head':doc['head']}
