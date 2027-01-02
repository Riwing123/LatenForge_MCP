"""Web UI → durable requests → Codex, with independent panel updates."""
import asyncio,os,logging,time
from fastapi import APIRouter,Request,HTTPException
from starlette.concurrency import run_in_threadpool as pool
from . import bridge,designer,dispatch,panel_review
from .state import get,Conflict

def routes(push,live):
    api=APIRouter(prefix='/api/bridge')
    log=logging.getLogger('uvicorn.error')
    jobs=set()
    manual_thread=os.getenv('PHOTOCORE_CODEX_THREAD','')
    port=int(os.getenv('PHOTOCORE_PORT','7926'))
    def target(req,*,required=False):
        if req.state.actor=='agent':return req.state.thread or manual_thread
        # Never fall back to a global conversation for an expired panel.
        if 'x-pc-panel' in req.headers:
            thread=live.panel_thread(req.headers['x-pc-panel'])
            if not thread and required:raise Conflict('对话连接已失效，请在 Codex 中重新打开工作台')
            return thread or None
        return manual_thread
    @api.post('/thread')
    def connect(body:dict,req:Request):
        import uuid
        nonlocal manual_thread
        agent(req)
        manual_thread=str(uuid.UUID(body['thread'])) if body.get('thread') else ''
        return {'connected':bool(manual_thread)}
    @api.get('/connection')
    def connection(req:Request):
        bound=target(req)
        return {'threadBound':bool(bound),'panelBound':bool(bound and 'x-pc-panel' in req.headers),
                'panels':os.getenv('PHOTOCORE_PANEL_MODE','cli')}
    workers=asyncio.Semaphore(2)
    def spawn(coro):
        t=asyncio.create_task(coro)
        jobs.add(t)
        t.add_done_callback(jobs.discard)
    def agent(req):
        if req.state.actor!='agent':raise HTTPException(403)
    async def signal(item):
        # The socket is shared. Let each tab retrieve only its own requests.
        await push(dict(event='inbox',doc=item['doc']))
        if item['kind']=='panel' and item['status']=='done':
            await push(dict(event='panel',doc=item['doc']))
    async def design(key):
        job=await pool(bridge.claim,'panel',key)
        if not job:return
        await signal(job)
        try:
            d=await pool(get,job['doc'])
            desc=designer.describe(d,job)
            panel_review.start(d,push)
            draft=designer.quick_layout(desc)
            if draft is None:
                # Local layouts never queue behind model turns.
                async with workers:
                    if (await pool(bridge.dispatch_status,key))['status']!='running':return
                    draft=await pool(designer.generate,desc)
            panel=designer.compile_panel(d,draft)
            result=await pool(bridge.finish,key,job['lease'],'done','',panel)
        except Conflict:return
        except Exception as exc:
            log.warning('Panel designer failed (%s)',type(exc).__name__)
            try:result=await pool(bridge.finish,key,job['lease'],'failed','designer_unavailable')
            except Conflict:return
        await signal(result)
    def deliver(key,thread):
        if bridge.dispatch_status(key)['status']=='queued':
            return dispatch.deliver(key,thread,port)

    async def notify(key,thread):
        try:
            # Keep the request pool free for claims, rendering and submissions.
            result=await asyncio.to_thread(deliver,key,thread)
        except Exception as exc:
            log.warning('Codex dispatch failed (%s)',type(exc).__name__)
            result='failed'
        failure={'failed':'codex_queue_failed','finished':'codex_unclaimed'}.get(result,'')
        item=await pool(bridge.dispatch_status,key,failure)
        if item['status']!='queued':await signal(item)

    async def watch_edit(key):
        # WebSocket delivers normal state changes. Bound unanswered tickets
        # also need an explicit terminal state when a process exits or stalls.
        while True:
            await asyncio.sleep(10)
            item=await pool(bridge.dispatch_status,key)
            if item['status'] not in ('queued','running'):
                if item['status'] in ('failed','superseded'):await signal(item)
                return
    @api.post('/context')
    def context(body:dict,req:Request):
        thread=target(req)
        return bridge.context(body,thread) if thread is not None else {'ok':False}
    @api.get('/contexts')
    def contexts(req:Request):
        agent(req)
        return bridge.contexts(target(req))
    @api.get('/portrait-draft/{doc}')
    def portrait_draft(doc:str,rev:int,req:Request):
        # Only a newly opened, bound panel can offer an unsent selection.
        # Never return general agent contexts, private guides or other photos.
        thread=target(req)
        if not thread or 'x-pc-panel' not in req.headers:return None
        last=next((e for e in bridge.contexts(thread) if e['doc']==doc),None)
        if last and last['rev']==rev and last['tool']=='修形' and last.get('portrait'):
            return dict(person=last['person'],portrait=last['portrait'])
        return None
    @api.get('/overview')
    def overview(req:Request):
        thread=target(req)
        return bridge.overview(thread) if thread is not None else {'items':[]}
    @api.post('/seen/{key}')
    async def seen(key:str,req:Request):
        doc=await pool(bridge.seen,key,target(req,required=True))
        if doc:await push(dict(event='inbox',doc=doc))
        return {'ok':True}
    @api.get('/recent/{doc}')
    def recent(doc:str,req:Request):
        thread=target(req)
        return bridge.recent(doc,thread) if thread is not None else []
    @api.post('/submit')
    async def submit(body:dict,req:Request):
        thread=target(req,required=True) if body.get('kind')=='edit' else ''
        item,created=await pool(bridge.enqueue,body,thread)
        if created:
            await signal(item)
            if item['kind']=='panel':
                if os.getenv('PHOTOCORE_PANEL_MODE','cli')=='cli':spawn(design(item['id']))
            elif thread:
                spawn(notify(item['id'],thread))
                spawn(watch_edit(item['id']))
        return item
    @api.post('/claim')
    async def claim(body:dict,req:Request):
        agent(req)
        deadline=time.monotonic()+max(0,min(float(body.get('wait',0)),25))
        while True:
            item=await pool(bridge.claim,body.get('kind','edit'),body.get('key',''),body.get('doc',''),target(req))
            if item:
                await signal(item)
                if item['kind']=='panel':
                    d=await pool(get,item['doc'])
                    item['brief']=designer.describe(d,item)
                    panel_review.start(d,push)
                return item
            if time.monotonic()>=deadline:return None
            await asyncio.sleep(.35)
    @api.post('/finish')
    async def finish(body:dict,req:Request):
        agent(req)
        item=await pool(bridge.finish,body['id'],body['lease'],body.get('status','done'),body.get('receipt',''),body.get('panel'))
        await signal(item)
        return item
    @api.post('/cancel/{key}')
    async def cancel(key:str,req:Request):
        item=await pool(bridge.finish,key,status='cancelled',cancel_thread=target(req,required=True))
        await signal(item)
        return item
    return api
