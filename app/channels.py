"""Web UI → durable requests → Codex, with independent panel updates."""
import asyncio,os,logging,time
from fastapi import APIRouter,Request,HTTPException
from starlette.concurrency import run_in_threadpool as pool
from . import bridge,designer
from .state import get,Conflict

def routes(push):
    api=APIRouter(prefix='/api/bridge')
    log=logging.getLogger('uvicorn.error')
    jobs=set()
    thread=os.getenv('PHOTOCORE_CODEX_THREAD','')
    @api.post('/thread')
    def connect(body:dict,req:Request):
        import uuid
        nonlocal thread
        agent(req)
        thread=str(uuid.UUID(body['thread'])) if body.get('thread') else ''
        return {'connected':bool(thread)}
    @api.get('/connection')
    def connection():return {'threadBound':bool(thread),'panels':os.getenv('PHOTOCORE_PANEL_MODE','cli')}
    workers=asyncio.Semaphore(2)
    def spawn(coro):
        t=asyncio.create_task(coro)
        jobs.add(t)
        t.add_done_callback(jobs.discard)
    def agent(req):
        if req.state.actor!='agent':raise HTTPException(403)
    async def signal(item):
        await push(dict(event='inbox',doc=item['doc'],id=item['id'],status=item['status']))
        if item['kind']=='panel' and item['status']=='done':
            await push(dict(event='panel',doc=item['doc']))
    async def design(key):
        async with workers:
            job=await pool(bridge.claim,'panel',key)
            if not job:return
            await signal(job)
            try:
                d=await pool(get,job['doc'])
                draft=await pool(designer.generate,designer.describe(d,job))
                panel=designer.compile_panel(d,draft)
                result=await pool(bridge.finish,key,job['lease'],'done','',panel)
            except Conflict:return
            except Exception as exc:
                log.warning('Panel designer failed (%s)',type(exc).__name__)
                try:result=await pool(bridge.finish,key,job['lease'],'failed','designer_unavailable')
                except Conflict:return
            await signal(result)
    async def notify(key,thread):
        try:
            if not await pool(designer.notify_thread,key,thread):log.warning('Codex notification not delivered')
        except Exception:log.warning('Codex notification unavailable. Intent remains in the inbox.')
    @api.post('/context')
    def context(body:dict):return bridge.context(body)
    @api.get('/contexts')
    def contexts(req:Request):
        agent(req)
        return bridge.contexts()
    @api.get('/recent/{doc}')
    def recent(doc:str):return bridge.recent(doc)
    @api.post('/submit')
    async def submit(body:dict):
        item,created=await pool(bridge.enqueue,body)
        if created:
            await signal(item)
            if item['kind']=='panel':
                if os.getenv('PHOTOCORE_PANEL_MODE','cli')=='cli':spawn(design(item['id']))
            elif thread:
                spawn(notify(item['id'],thread))
        return item
    @api.post('/claim')
    async def claim(body:dict,req:Request):
        agent(req)
        deadline=time.monotonic()+max(0,min(float(body.get('wait',0)),25))
        while True:
            item=await pool(bridge.claim,body.get('kind','edit'),body.get('key',''),body.get('doc',''))
            if item:
                await signal(item)
                if item['kind']=='panel':
                    item['brief']=designer.describe(await pool(get,item['doc']),item)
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
    async def cancel(key:str):
        item=await pool(bridge.finish,key,status='cancelled')
        await signal(item)
        return item
    return api
