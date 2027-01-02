"""Local-only transport. Never accept scripts, arbitrary disk reads or network URLs from the web client."""
from fastapi import FastAPI,Request,WebSocket,WebSocketDisconnect,UploadFile,HTTPException,Depends
from fastapi.responses import FileResponse,JSONResponse,Response
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.concurrency import run_in_threadpool
from pydantic import BaseModel,ConfigDict,Field,StringConstraints
from typing import Annotated,Literal
from xml.etree.ElementTree import ParseError
from contextlib import asynccontextmanager
import asyncio,os,secrets,logging,shutil,uuid,json
from .live import Live,Progress
from .media import ROOT,PROJECT,OBJECTS,CACHE,EXPORT,RAW,TYPES,Path,cv,np,encode,import_master,read_raw,proxy,put,decode,rawpy,size_fit
from .state import get,catalog,add,history,filmstrip,Conflict
from .pixels import render,big_lock,export
from .actions import apply,clean_preview
from .rt_jobs import DevelopQueue
from . import color,diagnostics,icc,quantize,vision,rawtherapee,rt_profile,library,compute,inference,warp,storage,custom,looks,panel_review,prompts,aesthetics

PORT=int(os.getenv('PHOTOCORE_PORT','7926'))
HOSTS=[f'127.0.0.1:{PORT}',f'localhost:{PORT}']
KEYDIR=ROOT/'.runtime'
KEYDIR.mkdir(exist_ok=True)
COOKIE=secrets.token_urlsafe(32)
APIKEY=secrets.token_urlsafe(36)
keyfile=KEYDIR/f'agent-{PORT}.key'
develop_queue=DevelopQueue()


@asynccontextmanager
async def lifespan(app):
    try:
        yield
    finally:
        await develop_queue.close()
        custom.pool.close()
        rawtherapee.staged.close()
        rawtherapee.quality.close()


app=FastAPI(docs_url=None,redoc_url=None,openapi_url=None,lifespan=lifespan)
app.add_middleware(TrustedHostMiddleware,allowed_hosts=['127.0.0.1','localhost'])
live=Live(PORT)
log=logging.getLogger('uvicorn.error')
DIST=ROOT/'web/dist-rt'
def same_origin(req):
    host=req.headers.get('host','')
    return host in HOSTS and req.headers.get('origin','http://'+host)=='http://'+host
@app.middleware('http')
async def guard(req:Request,call_next):
    agent=secrets.compare_digest(req.headers.get('x-agent',''),APIKEY)
    req.state.actor='agent' if agent else 'user'
    req.state.thread=''
    if agent and req.headers.get('x-pc-thread'):
        try:req.state.thread=str(uuid.UUID(req.headers['x-pc-thread']))
        except ValueError:return Response(status_code=400)
    req.state.live=agent and live.enabled and req.headers.get('x-pc-auto-ui')!='0'
    if not same_origin(req):return Response(status_code=403)
    if req.url.path.startswith('/api') and not agent:
        if req.cookies.get('pc'+str(PORT))!=COOKIE or (req.method!='GET' and req.headers.get('x-pc')!='1'):
            return JSONResponse({'error':'会话已失效，请刷新页面'},403)
    try:res=await call_next(req)
    except Exception as e:
        if not isinstance(e,(ValueError,ParseError,KeyError)):log.exception('operation failed')
        return JSONResponse({'error':str(e)[:450]},status_code=409 if isinstance(e,Conflict) else 400)
    res.headers['X-Content-Type-Options']='nosniff'
    res.headers['Content-Security-Policy']="default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' blob: data:; object-src 'none'; frame-ancestors 'none'; base-uri 'none'"
    if req.url.path.startswith('/api'):res.headers['Cache-Control']='no-store'
    return res
@app.get('/')
def index():
    r=FileResponse(DIST/'index.html',headers={'Cache-Control':'no-cache'})
    r.set_cookie('pc'+str(PORT),COOKIE,httponly=True,samesite='strict')
    return r
@app.get('/health')
def health():return {'service':'PhotoCore','version':'0.3','engine':'RawTherapee','rtVersion':rt_profile.VERSION}
@app.websocket('/events')
async def ws(w:WebSocket):
    if not same_origin(w) or w.cookies.get('pc'+str(PORT))!=COOKIE:return await w.close(code=1008)
    await w.accept()
    client=live.attach(w)
    async def transmit():
        try:
            while (event:=await client.queue.get()) is not None:
                await asyncio.wait_for(w.send_json(event),timeout=3)
        except Exception:pass
        try:await w.close(code=1013)
        except RuntimeError:pass
    writer=asyncio.create_task(transmit())
    try:
        while True:
            data=await w.receive_text()
            if len(data)>512:continue
            try:live.watch(client,json.loads(data))
            except ValueError:pass
    except WebSocketDisconnect:pass
    finally:
        live.detach(w)
        writer.cancel()
        await asyncio.gather(writer,return_exceptions=True)
async def push(event):
    for client in live.clients.values():client.send(event)

async def follow(request:Request):
    doc=request.path_params.get('doc','')
    with live.track(request,doc,request.url.path.split('/')[2] if doc else 'import'):
        yield

@app.get('/api/live/{doc}/{token}')
async def live_frame(doc:str,token:str):
    frame=live.frames.get(token)
    if not frame or frame[0]!=doc:raise HTTPException(404)
    return Response(frame[1],media_type=frame[2])

@app.post('/api/progress/{doc}')
async def progress(doc:str,body:Progress,request:Request):
    if request.state.actor!='agent':raise HTTPException(403)
    if request.state.live:
        await run_in_threadpool(get,doc)
        live.report(doc,body,request.state.thread)
    return dict(status=body.status)
from .channels import routes
app.include_router(routes(push,live))
@app.get('/api/docs')
def docs():return catalog()

@app.get('/api/prompts')
def read_prompts():
    return prompts.inspect_settings()

@app.get('/api/prompts/aesthetics')
def read_aesthetics():
    return aesthetics.read()

@app.post('/api/prompts/aesthetics')
async def save_aesthetics(body:aesthetics.Update):
    result=await run_in_threadpool(aesthetics.save,body)
    await push(dict(event='prompts',aestheticsRevision=result['revision']))
    return result

@app.post('/api/prompts')
async def save_prompts(body:prompts.Settings):
    result=await run_in_threadpool(prompts.save,body)
    await push(dict(event='prompts',revision=result['settings'].revision))
    return result

def opened(request,d):
    if request.state.actor=='agent':
        d=dict(d,photoGuidance=prompts.current())
    return live.with_panel(request,d)

class Selection(BaseModel):
    model_config=ConfigDict(extra='forbid',strict=True)
    ids:list[Annotated[str,StringConstraints(pattern=r'^[a-f0-9]{32}$')]]=Field(min_length=1)

class StripSelection(BaseModel):
    model_config=ConfigDict(extra='forbid',strict=True)
    ids:list[Annotated[str,StringConstraints(pattern=r'^[a-f0-9]{20}$')]]=Field(min_length=1)
    visible:bool

@app.post('/api/filmstrip')
async def update_filmstrip(body:StripSelection):
    changed=await run_in_threadpool(filmstrip,body.ids,body.visible)
    if changed:await push({'event':'library'})
    return dict(changed=changed)

@app.get('/api/storage')
def storage_usage():return storage.usage()

@app.post('/api/storage/clear-cache')
def cleanup(body:dict):
    if set(body)!={'confirm'} or body['confirm'] is not True:raise ValueError('请确认清理缓存')
    return storage.clear_cache()

@app.post('/api/catalog/remove')
async def remove_sources(body:Selection):
    changed=await run_in_threadpool(library.remove,body.ids)
    if changed:await push({'event':'catalog'})
    return dict(changed=changed)

@app.get('/api/catalog')
def sources(q:str='',folder:str='',offset:int=0,limit:int=48):return library.listing(q,folder,offset,limit)
@app.get('/api/catalog/thumb/{key}')
def preview_file(key:str):return Response(library.thumb(key),media_type='image/jpeg')
@app.post('/api/catalog/index')
async def scan(body:dict,request:Request):
    if request.state.actor!='agent':raise HTTPException(403)
    result=await run_in_threadpool(library.scan,body['folder'],body.get('recursive',False))
    await push({'event':'catalog'})
    return result
@app.post('/api/catalog/open/{key}',dependencies=[Depends(follow)])
async def select_source(key:str,request:Request):
    d=await run_in_threadpool(library.select,key)
    request.state.imported=d['meta']['id']
    await push({'event':'library'})
    return opened(request,d)
@app.get('/api/doctor')
def diag():
    try:
        cms={'version':icc.version(),'working':'linear-rec2020','engine':'RawTherapee','spaces':list(icc.SPACES)}
    except ValueError as e:
        cms={'error':str(e)}
    return dict(project=str(PROJECT),color=cms,compute=compute.status(),custom=custom.pool.status(),inference=inference.status(),develop=rawtherapee.status(),pid=os.getpid(),libraw=rawpy.libraw_version,
        models={p.name:p.stat().st_size for p in vision.MODELS.iterdir() if p.suffix in ['.task','.tflite','.onnx']})
@app.get('/api/doc/{doc}')
async def read(doc:str,request:Request,compact:bool=False):
    interactive=request.state.actor=='user' and not compact
    d=await run_in_threadpool(get,doc,resolve=not interactive)
    if interactive:develop_queue.track(d,push)
    if not compact:return opened(request,d)
    def summary(mask):
        return dict(label=mask['label'],asset=mask['asset'],invert=mask['invert'],
                    feather=mask['feather'],strokeCount=len(mask['strokes']))
    return opened(request,{**{key:d[key] for key in ('rev','head','paused','panelRev','panelReview','panelSuggestAfter') if key in d},
            **({'toneStage':d['state']['custom'].get('toneStage','before')} if d['state'].get('custom') else {}),
            'meta':{key:d['meta'][key] for key in ('id','name','w','h','raw')}, 'color':d['color'], 'develop':d['state']['develop'],
            'mask':summary(d['state']['mask']),
            'layers':[dict(name=layer['name'],mask=summary(layer['mask'])) for layer in d['state']['layers']]})
@app.post('/api/panel-review/{doc}')
def review_panel(doc:str,body:dict):
    d=get(doc)
    if d['rev']!=body.get('base'):raise Conflict('版本已更新，请重新观察')
    result=panel_review.review(d)
    if get(doc)['rev']!=d['rev']:raise Conflict('版本已更新，请重新观察')
    return result

@app.get('/api/history/{doc}')
def hist(doc:str):return history(doc)
@app.get('/api/thumb/{doc}')
def thumbnail(doc:str):
    return Response(encode(proxy(get(doc,resolve=False)['meta']['master'],200)),media_type='image/jpeg')

@app.post('/api/develop/{doc}/retry')
async def retry_develop(doc:str,body:dict,request:Request):
    if request.state.actor!='user':raise HTTPException(403)
    d=await run_in_threadpool(get,doc,resolve=False)
    if d['head']!=body.get('head'):raise Conflict('版本已更新')
    develop_queue.track(d,push,retry=True)
    return d

@app.post('/api/develop/{doc}/warm')
def warm_develop(doc:str,body:dict,request:Request):
    if request.state.actor!='user':raise HTTPException(403)
    d=get(doc,resolve=False)
    if d['head']==body.get('head') and rawtherapee.staged.available():
        edge=max(320,min(1280,int(body.get('edge',rawtherapee.DRAFT_EDGE))))
        rawtherapee.develop(d['meta'],d['state'],{},draft=edge)
        compute.try_preview()
    return rawtherapee.staged.status()
@app.get('/api/raw/{doc}',dependencies=[Depends(follow)])
def raw(doc:str,mode:str='inspect',x:int=0,y:int=0,w:int=1,h:int=1,query:str='',profile:str=''):
    meta=get(doc)['meta']
    p=Path(meta['path'])
    from .media import filehash
    if filehash(p)!=meta['hash']:raise ValueError('原片指纹已变化')
    if mode=='optics':
        s=get(doc)['state']
        return dict(camera=meta['info'].get('camera'),lens=meta['info'].get('lens'),
                    lensfun=rawtherapee.status()['lensfun'],
                    settings={k:s['develop'][k] for k in ('lensMode','distortion','vignetting','lensCA','rawCA')})
    if mode not in ['thumbnail','inspect','unpack','sample','histogram','clipping']:raise ValueError('未知 RAW 操作')
    r=read_raw(p,mode,(x,y,w,h))
    if mode=='thumbnail':return Response(r,media_type='image/jpeg')
    return r
@app.get('/api/develop/{doc}')
def develop_info(doc:str,full:bool=False):
    d=get(doc)
    s=d['state']
    raw=d['meta']['raw']
    def valid(k):return raw or k not in rt_profile.RAW_ONLY
    return dict(engine='RawTherapee',version=rt_profile.VERSION,head=d['head'],rev=d['rev'],
                settings=s['develop'],profile=s['rt']['profile'],profiles=list(rt_profile.PROFILES),
                numeric={k:dict(min=v[2],max=v[3],step=v[4],unit=v[8]) for k,v in rt_profile.NUMERIC.items()},
                flags=[k for k in rt_profile.FLAGS if valid(k)],curves=list(rt_profile.CURVES),
                choices={k:list(v[2])+(['off'] if k=='whiteBalance' else []) for k,v in rt_profile.CHOICES.items() if valid(k)},
                **({'pp3':rawtherapee.recipe(s['rt']['recipe']).decode('utf8')} if full else {}))

@app.get('/api/landmarks/{doc}',dependencies=[Depends(follow)])
def points(doc:str,kind:str='face'):
    if kind not in ['face','pose']:raise ValueError('需为 face 或 pose')
    return vision.landmarks(get(doc)['state']['master'],kind)

@app.get('/api/portrait-axes/{doc}')
def portrait_axes(doc:str,kind:Literal['face','pose']='face'):
    from .portrait_axes import available
    return available(get(doc),kind)

@app.get('/api/icc')
def profiles():
    return icc.catalog()

@app.post('/api/icc')
def add_profile(file:UploadFile):
    if Path(file.filename or '').suffix.lower() not in ('.icc','.icm'):
        raise ValueError('请选择 .icc 或 .icm 文件')
    return icc.register(file.file.read(icc.MAX_ICC+1))

class ColorRequest(BaseModel):
    dither:bool=False
    model_config=ConfigDict(extra='forbid',strict=True)
    head:int|None=Field(None,ge=1)
    full:bool=False
    patch:dict|None=None
    space:str=Field('srgb',max_length=68)
    intent:str='perceptual'
    bpc:bool=True

class SampleRequest(BaseModel):
    stage:Literal['display']='display'
    model_config=ConfigDict(extra='forbid',strict=True)
    x:int=Field(ge=0)
    y:int=Field(ge=0)
    radius:int=Field(2,ge=0,le=10)
    head:int|None=Field(None,ge=1)
    space:str=Field('srgb',max_length=68)
    intent:str='perceptual'
    bpc:bool=True
    paper:bool=False


@app.post('/api/color/{doc}/auto')
def color_auto(doc:str,body:ColorRequest):
    d=get(doc,body.head)
    with big_lock:
        return dict(develop={'autoExposure':True,'whiteBalance':'autitcgreen' if d['meta']['raw'] else 'autold'})


@app.post('/api/color/{doc}/sample')
def color_sample(doc:str,body:SampleRequest):
    d=get(doc,body.head)
    with big_lock:
        return color.sample(d,**body.model_dump(exclude={'head','stage'}))


@app.post('/api/color/{doc}')
def color_report(doc:str,body:ColorRequest):
    d=get(doc,body.head)
    if body.patch:d=clean_preview(d,body.patch)
    with big_lock:
        return color.analyze(d,body.space,body.full,body.intent,body.bpc,body.dither)

@app.post('/api/view/{doc}',dependencies=[Depends(follow)])
def view(doc:str,body:dict,request:Request):
    patch=body.get('patch')
    source=body.get('source','current')
    if source not in ('standard','neutral','unclipped','original','base','current','mask','diff','overlay','warp_diff','gamut','clipping','clipping8','proof'):raise ValueError('未知图像源')
    rect=body.get('rect')
    if rect:
        x,y,w,h=map(int,rect)
        if w*h>16000000:raise ValueError('裁片最多 1600 万像素，可改用全尺寸导出')
        rect=[x,y,w,h]
    edge=max(128,min(int(body.get('edge',1600)),3200))
    fmt=body.get('format','jpg')
    canvas=body.get('canvas','srgb')
    if canvas not in ('srgb','display-p3'):
        raise ValueError('画布支持 sRGB 或 Display P3')
    interactive=fmt=='rgba'
    direct=fmt=='rgb16'
    if direct and (request.state.actor!='user' or not rect or patch or source!='current'
                   or canvas!='srgb' or body.get('preview_edge') is not None or body.get('draft')):
        raise ValueError('RGB16 直传仅供工作台原尺寸 sRGB 裁片')
    crop_drag=bool(interactive and rect and source=='current' and rect[2]*rect[3]<=2400000
                   and isinstance(patch,dict) and set(patch)=={'params'} and body.get('preview_edge') is None)
    fast=(request.state.actor=='user' and (not rect or crop_drag) and canvas=='srgb' and body.get('draft') is True
          and (source=='current' and fmt in ('jpg','rgba') or source=='overlay' and interactive))
    if interactive and (not fast or edge>1280):
        raise ValueError('RGBA 仅供工作台当前画面的交互预览')
    d=get(doc,body.get('head'),resolve=not fast)
    if crop_drag:
        s=d['state']
        if (not d.get('nativePreview') or rawtherapee.pending(s) or
                s.get('warp') or s['points'] or s.get('axes') or s.get('look') or
                s['layers'] or s['tone']['localEV'] or s['tone']['localSat']):
            raise ValueError('RGBA 局部交互需要可分块的独立调色算法')
        d['_viewport']=True
    if fast and rawtherapee.pending(d['state']):
        patch={'develop':{},**(patch or {})}
    if source not in ('proof','current','original','standard','neutral','unclipped'):
        canvas='srgb'
    if source in ('standard','neutral','unclipped'):
        if patch:raise ValueError('参考视图不接受试调，请使用 current')
        from .state import State
        d={**d,'state':State(**rawtherapee.reference_state(d,source)).model_dump()}
        source='current'
    if patch:
        d=clean_preview(d,patch,draft=edge if fast else 0,moving=interactive and body.get('moving') is True)
    if interactive:
        d['_interactive']=True
        d['_refining']=body.get('moving') is False
    if request.state.actor=='user' and source=='current' and not rect and fmt=='jpg' and canvas=='srgb':
        d['_display']=True
    if request.state.actor=='user' and rect and not patch and source=='current' and fmt in ('png','rgb16'):
        d['_viewport']=True
    preview_edge=body.get('preview_edge')
    if preview_edge is not None and (not rect or type(preview_edge)!=int or not 64<=preview_edge<=3200 or fmt=='stats'):
        raise ValueError('局部预览需要 rect，最长边为 64 至 3200 像素')
    with big_lock if rect else __import__('contextlib').nullcontext():
        if source in ('proof','clipping','clipping8','gamut'):
            space=body.get('space','srgb')
            intent=body.get('intent','perceptual')
            if (not isinstance(space,str) or len(space)>68 or not isinstance(intent,str)
                    or intent not in icc.INTENTS or type(body.get('bpc',True)) is not bool
                    or type(body.get('dither',False)) is not bool):
                raise ValueError('校样参数无效')
            if source=='proof':
                paper=body.get('paper',False)
                if type(paper) is not bool:raise ValueError('纸白模拟参数无效')
                img=color.proof(d,edge,space,intent,body.get('bpc',True),rect,canvas=canvas,paper=paper)
            else:
                img=color.overlay(d,edge,source,space,rect,intent=intent,bpc=body.get('bpc',True),
                                  dither=body.get('dither',False))
        elif canvas!='srgb':
            img=color.canvas_view(d,edge,source,canvas,rect)
        else:img=render(d,edge,rect,source)
        if preview_edge is not None:
            if max(img.shape[:2])>preview_edge:
                img=cv.resize(img,size_fit(img.shape[1],img.shape[0],preview_edge),interpolation=cv.INTER_AREA)
            if source=='mask':
                img=cv.convertScaleAbs(img,alpha=1/257.)
                fmt='png'
        if fmt=='stats':
            return diagnostics.preview(img)
        if direct:
            if img.dtype!=np.uint16 or img.shape!=(rect[3],rect[2],3):
                raise ValueError('原尺寸裁片尺寸或精度错误')
            rgb=np.ascontiguousarray(img,dtype='<u2')
            return Response(memoryview(rgb).cast('B'),media_type='application/octet-stream',
                headers={'X-Render-Quality':'final','X-Head':str(d['head']),
                         'X-Pixel-Format':'rgb16le-srgb','X-Size':f'{img.shape[1]}x{img.shape[0]}'})
        if interactive:
            # Local transport only. ImageData expects straight RGBA8 in sRGB.
            rgba=cv.cvtColor(cv.convertScaleAbs(img,alpha=1/257.),cv.COLOR_RGB2RGBA)
            return Response(memoryview(rgba).cast('B'),media_type='application/octet-stream',
                headers={'X-Render-Quality':'draft','X-Head':str(d['head']),
                         'X-Size':f'{img.shape[1]}x{img.shape[0]}'})
        # A local viewport keeps the same RGB16 samples and ICC profile.
        # Deflating a noisy tile can cost more than reading it from cache.
        data=encode(img,fmt,space=canvas,quantization=quantize.mode(d),
                    png_compression=0 if d.get('_viewport') else 2)
        media='image/png' if fmt=='png' else 'image/jpeg'
        if request.state.live and not d['paused'] and patch and source=='current':
            request.state.frame=(data,media,d['head'],d['rev'],rect)
        return Response(data,media_type=media,
          headers={'X-Render-Quality':'draft' if '_draft' in d else 'final','X-Head':str(d['head']),'X-Size':f'{img.shape[1]}x{img.shape[0]}'})
@app.post('/api/change/{doc}')
async def change(doc:str,body:dict,request:Request):
    actor=request.state.actor
    if actor=='user' and body.get('op') in ('custom','ui'):raise ValueError('请通过本地 SDK 发布')
    if body.get('op')=='preset' and (actor=='user' or 'event' in body):
        raise ValueError('人像预设请发送给 Codex 设计')
    if 'event' in body and (actor!='agent' or body.get('op')=='ui'):raise HTTPException(403)
    # An edit requested from the filmstrip may finish while the user is
    # working on another photo. Refresh the result without taking their focus.
    with live.track(request,doc,body.get('op','edit'),body.get('title'),focus='event' not in body):
        d=await run_in_threadpool(apply,doc,body,actor)
        develop_queue.track(d,push)
        if body.get('op')=='custom' and (d['state'].get('custom') or {}).get('panelHints'):
            panel_review.start(d,push)
        if body.get('op')=='ui':
            await push(dict(event='panel',doc=doc,panelRev=d['panelRev']))
            return d
        if body.get('event'):await push(dict(event='inbox',doc=doc))
        await push(dict(event='doc',doc=doc,rev=d['rev'],actor=actor,op=body.get('op','edit')))
        return d
@app.post('/api/link',dependencies=[Depends(follow)])
async def link(body:dict,request:Request):
    if request.state.actor!='agent':raise HTTPException(403)
    meta=await run_in_threadpool(import_master,body['path'])
    new=add(meta)
    request.state.imported=new
    await push({'event':'library'})
    return opened(request,get(new))
@app.post('/api/field')
def field(request:Request,file:UploadFile,width:int,height:int):
    if request.state.actor!='agent':raise HTTPException(403)
    n=width*height*8
    if min(width,height)<2 or max(width,height)>32000 or n>128*1024**2:raise ValueError('位移场尺寸无效')
    data=file.file.read(n+1)
    if len(data)!=n:raise ValueError('位移场字节数不符')
    asset=warp.upload(np.frombuffer(data,dtype='<f4').reshape(height,width,2))
    return {'asset':asset,'width':width,'height':height}
@app.post('/api/cube')
def cube(file:UploadFile):
    return looks.import_cube(file.filename or '',file.file.read(20*1024*1024+1))

@app.get('/api/luts')
def luts():return looks.lut_catalog()

@app.post('/api/luts/open-folder')
def open_lut_folder():return looks.open_lut_directory()

class LutName(BaseModel):
    name:str=Field(min_length=1,max_length=96)

@app.post('/api/luts/{asset}/rename')
def rename_lut(asset:str,body:LutName):return looks.manage_lut(asset,body.name)

@app.post('/api/luts/{asset}/remove')
def remove_lut(asset:str):return looks.manage_lut(asset,None)

@app.post('/api/upload')
async def upload(file:UploadFile,patch:bool=False):
    name=Path(file.filename).name;ext=Path(name).suffix.lower()
    if ext not in TYPES or (patch and ext in RAW):raise ValueError('无法读取这种格式')
    if file.size and file.size>512*1024**2:raise ValueError('单张不能超过 512 MB')
    folder=PROJECT/'originals'/uuid.uuid4().hex
    folder.mkdir(parents=True)
    p=folder/('upload'+ext)
    def work():
        with p.open('xb') as f:shutil.copyfileobj(file.file,f)
        if patch:
            asset=put(decode(p,allow_alpha=True));p.unlink();folder.rmdir();return {'asset':asset}
        meta=import_master(p)
        meta['name']=name;new=add(meta)
        if get(new)['meta']['path']!=str(p):p.unlink();folder.rmdir()
        return get(new)
    try:r=await run_in_threadpool(work)
    except Exception:
        p.unlink(missing_ok=True)
        raise
    if not patch:await push({'event':'library'})
    return r
@app.post('/api/prepare/{doc}',dependencies=[Depends(follow)])
def prepare(doc:str,body:dict,request:Request):
    if request.state.actor!='agent':raise HTTPException(403)
    from .bundle import prepare as make_bundle
    return make_bundle(get(doc),body['base'],body.get('rect'),int(body.get('padding',128)))
class ExportRequest(BaseModel):
    model_config=ConfigDict(extra='forbid',strict=True)
    format:str
    head:int|None=Field(None,ge=1)
    options:dict|None=None

@app.post('/api/export-preview/{doc}')
def export_preview(doc:str,body:ExportRequest):
    from .exporting import proof
    data,mime,size=proof(get(doc,body.head),body.format,body.options)
    return Response(data,media_type=mime,headers={'X-Estimated-Bytes':str(size)})

@app.post('/api/export/{doc}',dependencies=[Depends(follow)])
def output(doc:str,body:ExportRequest):return export(get(doc,body.head),body.format,body.options)
@app.get('/api/files/{name}')
def download(name:str):
    if not name or Path(name).name!=name or ':' in name or not (EXPORT/name).is_file():raise HTTPException(404)
    return FileResponse(EXPORT/name,filename=name)
if (DIST/'assets').is_dir():app.mount('/assets',StaticFiles(directory=DIST/'assets'))
if __name__=='__main__':
    import uvicorn,socket
    with socket.socket() as guard_socket:
        guard_socket.bind(('127.0.0.1',PORT))
    keyfile.write_text(APIKEY)
    uvicorn.run(app,host='127.0.0.1',port=PORT,access_log=False,proxy_headers=False)
