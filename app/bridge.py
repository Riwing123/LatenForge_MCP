"""Data-only UI and intent transport. UI publication never calls the pixel engine."""
import hashlib,json,secrets,time,uuid
from typing import Literal
from pydantic import ConfigDict,Field
from .state import Base,Conflict,db,dump,get,parse_panel,slider_axes
from . import portrait, prompts

class Label(Base):
    zh:str=Field(min_length=1,max_length=48)
    en:str=Field(min_length=1,max_length=64)

class Node(Base):
    x:float
    y:float
    bx:str|None=None
    by:str|None=None
    sx:float=1
    sy:float=1
    minX:float|None=None
    maxX:float|None=None
    minY:float|None=None
    maxY:float|None=None
    stepX:float|None=None
    stepY:float|None=None
    label:Label|None=None

class Shape(Base):
    kind:Literal['line','polyline','bezier','path','arrow','grid','ellipse','rect','polygon']
    points:list[int]=Field(min_length=2,max_length=512)
    divisions:int=Field(6,ge=1,le=40)
    muted:bool=False
    dashed:bool=False

class Scene(Base):
    id:str=Field(pattern=r'^[A-Za-z][A-Za-z0-9_-]{0,47}$')
    label:Label
    overlay:bool=False
    viewBox:tuple[float,float,float,float]|None=None
    nodes:list[Node]=Field(min_length=1,max_length=256)
    shapes:list[Shape]=Field(max_length=256)

def axes(d):
    """Only numeric bindings actually supported by the current photograph."""
    s=d['state']
    w,h=d['meta']['w'],d['meta']['h']
    a=slider_axes(s.get('custom'),s.get('warp'))
    for i,_ in enumerate(s['layers']):a[f'layers.{i}.opacity']=[0,1,.01]
    def location(prefix,p,limit):
        a[prefix+'.x']=[0,w-1,.25]
        a[prefix+'.y']=[0,h-1,.25]
        for k in ('dx','dy'):a[prefix+'.'+k]=[-limit,limit,.25]
    for i,p in enumerate(s['points']):
        location(f'points.{i}',p,p['r'])
        a[f'points.{i}.r']=[max(1,abs(p['dx']),abs(p['dy'])),2*max(w,h),1]
    for control in (s.get('warp') or {}).get('controls',[]):
        name='warp.'+control['id']
        for i,p in enumerate(control['pulls']):location(f'{name}.pulls.{i}',p,4*max(w,h)/max(-control['min'],control['max']))
    return a

def validate_scenes(d,scenes):
    if not isinstance(scenes,list) or len(scenes)>8 or len(dump(scenes))>100000:raise ValueError('Canvas limit exceeded')
    fields=axes(d)
    ids=set()
    out=[]
    for item in scenes:
        scene=Scene.model_validate(item)
        if scene.id in ids:raise ValueError('Duplicate canvas ID')
        ids.add(scene.id)
        if not scene.overlay and not scene.viewBox:raise ValueError('Missing viewBox')
        if scene.viewBox and (min(scene.viewBox[2:])<1 or max(map(abs,scene.viewBox))>1e6):raise ValueError('Invalid viewBox')
        for shape in scene.shapes:
            n=len(shape.points)
            if min(shape.points)<0 or max(shape.points)>=len(scene.nodes):raise ValueError('Invalid shape indices')
            if (shape.kind in ('bezier','path') and (n-1)%3) or (shape.kind=='polygon' and n<3):raise ValueError('Invalid path')
        for node in scene.nodes:
            if node.bx and node.bx==node.by:raise ValueError('Duplicate node axis')
            if max(abs(node.x),abs(node.y))>1e6:raise ValueError('Invalid coordinates')
            for axis in 'xy':
                key=getattr(node,'b'+axis)
                if key is None:continue
                if key not in fields or not 1e-8<=abs(getattr(node,'s'+axis))<=1e6:raise ValueError('Invalid axis binding')
                lo,hi,step=fields[key]
                for name,v in zip(('min','max','step'),(lo,hi,step)):
                    attr=name+axis.upper()
                    if getattr(node,attr) is None:setattr(node,attr,v)
                if not (lo<=getattr(node,'min'+axis.upper())<getattr(node,'max'+axis.upper())<=hi and getattr(node,'step'+axis.upper())>0):
                    raise ValueError('Axis outside control range')
        out.append(scene.model_dump(mode='json',exclude_none=True))
    return out

def signature(s):
    parts=[s.get('panelKey',''),s['panel'],[p['name'] for p in s['points']],
           [(l['name'],l['rgb'],l['color'],l['mask']['asset']) for l in s['layers']],
           [(c['id'],c['min'],c['max'],len(c['pulls'])) for c in (s.get('warp') or {}).get('controls',[])],
           (s.get('custom') or {}).get('hash')]
    return hashlib.sha256(dump(parts).encode()).hexdigest()[:24]

def attach(c,d):
    s=d['state']
    row=c.execute('SELECT * FROM panels WHERE doc=?',(d['meta']['id'],)).fetchone()
    schema=signature(s)
    content=json.loads(row['content']) if row and row['scope']==s.get('panelKey','') else {}
    text=content.get('text',s['panel'])
    scenes=content.get('scenes',[]) if content.get('schema')==schema else []
    d.update(schema=schema,panelRev=row['seq'] if row else 0,panelText=text,scenes=scenes)
    if s.get('custom'):
        from .panel_review import cached
        d['panelReview']=cached(d)
        d['controlLabels']={b['bind']:{k:b[k] for k in ('label','unit') if b.get(k)}
                            for b in d['ui'] if b.get('bind','').startswith('custom.')}
        d['panelSuggestAfter']=bool(content.get('schema')==schema and content.get('suggestAfter')
                                    and s['custom'].get('toneStage','before')=='before')
    if text!=s['panel']:d['ui']=parse_panel(text,s.get('custom'),s.get('warp'))
    return d

def save(c,d,text,scenes,seq,suggest_after=False):
    if len(text)>24000:raise ValueError('Panel too large')
    parse_panel(text,d['state'].get('custom'),d['state'].get('warp'))
    content=dump(dict(text=text,scenes=validate_scenes(d,scenes),schema=d['schema'],suggestAfter=suggest_after))
    doc=d['meta']['id']
    row=c.execute('SELECT seq FROM panels WHERE doc=?',(doc,)).fetchone()
    if (row[0] if row else 0)!=seq:raise Conflict('Panel was updated')
    if d['paused']:raise Conflict('用户已接管或锁定')
    c.execute('INSERT OR REPLACE INTO panels VALUES(?,?,?,?)',(doc,d['state'].get('panelKey',''),seq+1,content))

def publish_text(d,body,fingerprint):
    doc=d['meta']['id']
    with db(True) as c:
        current=get(doc,resolve=False)
        if current['rev']!=d['rev']:raise Conflict('版本已更新，请重新观察')
        mode=body.get('mode','replace')
        text=body.get('text','')
        if mode=='append':text=d['panelText']+'\n'+text
        elif mode=='patch':
            if not body.get('old') or body['old'] not in d['panelText']:raise Conflict('组件已变化')
            text=d['panelText'].replace(body['old'],text,1)
        elif mode!='replace':raise ValueError('未知面板操作')
        save(c,current,text,body.get('scenes',[] if mode=='replace' else d['scenes']),body.get('panelRev',d['panelRev']))
        if body.get('request'):c.execute('INSERT INTO requests VALUES(?,?,?)',(doc,body['request'],fingerprint))

class PortraitAdjustment(Base):
    model_config=ConfigDict(strict=True,str_strip_whitespace=True)
    group:str=Field(min_length=1,max_length=48)
    label:str=Field(min_length=1,max_length=32)
    value:int=Field(ge=-100,le=100)
    side:Literal['both','left','right']='both'
    direction:str=Field('增强',min_length=1,max_length=32)

class Context(Base):
    client:str=Field(pattern='^[a-zA-Z0-9-]{1,64}$')
    doc:str=Field(max_length=64)
    rev:int
    tool:str=Field(max_length=32)
    lang:Literal['en','zh']='zh'
    person:int=Field(0,ge=0,le=100)
    preset:str=Field('',max_length=48)
    portrait:list[PortraitAdjustment]=Field(default_factory=list,max_length=256)
    point:int|None=Field(None,ge=0,le=127)
    region:tuple[float,float,float,float]|None=None

class Intent(Context):
    id:str=Field(pattern='^[a-zA-Z0-9-]{8,64}$')
    kind:Literal['edit','panel']
    prompt:str=Field('',max_length=1200)
    portraitModel:Literal['face','pose']|None=None

def context(data,thread=''):
    ctx=Context.model_validate(data)
    with db(True) as c:
        now=time.time()
        c.execute('DELETE FROM contexts WHERE at<?',(now-120,))
        stored=dict(ctx.model_dump(),_channel=channel(thread))
        c.execute('INSERT OR REPLACE INTO contexts VALUES(?,?,?)',(ctx.client,now,dump(stored)))
    return {'ok':True}

def contexts(thread=''):
    with db() as c:
        rows=c.execute("""SELECT json_remove(data,'$._channel') AS data,at FROM contexts
            WHERE at>? AND coalesce(json_extract(data,'$._channel'),'')=?
            ORDER BY at DESC LIMIT 16""",(time.time()-90,channel(thread)))
        return [dict(json.loads(r['data']),at=r['at']) for r in rows]

def public(r):
    data=json.loads(r['data'])
    data.pop('_channel',None)
    data.pop('_photoGuidance',None)
    data.pop('_layout',None)
    data.setdefault('portrait',[])  # Tickets stored before structured portrait controls.
    return dict(data,status=r['status'],at=r['at'],updated=r['updated'],receipt=r['receipt'])

def channel(thread):
    return hashlib.sha256(thread.encode()).hexdigest() if thread else ''

CLAIM_TIMEOUT=300

def overview(thread=''):
    """Compact per-chat activity for the whole filmstrip, independent of the open photo."""
    now=time.time()
    scope=channel(thread)
    with db() as c:
        # Use the pending index and unread table, never scan historical receipts.
        rows=c.execute("""SELECT i.id,i.doc,i.status,i.updated,json_extract(i.data,'$.rev') AS rev
            FROM inbox i JOIN docs d ON d.id=i.doc
            WHERE i.kind='edit' AND i.status IN ('queued','running')
              AND coalesce(json_extract(i.data,'$._channel'),'')=?
              AND d.paused=0 AND d.rev=json_extract(i.data,'$.rev')
              AND (?='' OR (CASE i.status WHEN 'queued' THEN i.at+? ELSE i.expires END)>=?)
            UNION ALL
            SELECT i.id,i.doc,i.status,i.updated,json_extract(i.data,'$.rev') AS rev
            FROM edit_unread u JOIN inbox i ON i.id=u.ticket
            WHERE u.channel=? AND i.status='done'
            ORDER BY updated DESC""",(scope,scope,CLAIM_TIMEOUT,now,scope))
        items={}
        for r in rows:
            items.setdefault(r['doc'],dict(r,unread=r['status']=='done'))
        return {'items':list(items.values())}

def seen(key,thread=''):
    """A late acknowledgement from another tab must never hide a newer result."""
    scope=channel(thread)
    with db(True) as c:
        item=c.execute("""SELECT doc FROM inbox WHERE id=? AND kind='edit' AND status='done'
            AND coalesce(json_extract(data,'$._channel'),'')=?""",(key,scope)).fetchone()
        if not item:raise Conflict('No completed edit in this conversation')
        changed=c.execute('DELETE FROM edit_unread WHERE channel=? AND doc=? AND ticket=?',
                          (scope,item['doc'],key))
        if changed.rowcount:return item['doc']

def recent(doc,thread=''):
    now=time.time()
    with db() as c:
        rows=c.execute("""SELECT i.*,d.rev AS current_rev,d.paused AS paused FROM inbox i JOIN docs d ON d.id=i.doc
            WHERE i.doc=? AND (i.kind='panel' OR coalesce(json_extract(i.data,'$._channel'),'')=?)
            ORDER BY i.at DESC LIMIT 24""",(doc,channel(thread)))
        items=[]
        for r in rows:
            item=public(r)
            if item['kind']=='edit' and item['status'] in ('queued','running'):
                if item['rev']!=r['current_rev'] or r['paused']:
                    item.update(status='superseded',receipt='photo_changed')
                elif thread and (r['at']+CLAIM_TIMEOUT if r['status']=='queued' else r['expires'])<now:
                    item.update(status='failed',receipt='codex_timeout')
            items.append(item)
        return items

def enqueue(data,thread=''):
    event=Intent.model_validate(data)
    if event.kind=='edit' and not (event.prompt.strip() or event.preset or event.portrait):raise ValueError('Empty request')
    if event.kind=='panel' and event.portrait:
        # Panel design tickets are visible to all chats on this document.
        event.preset=''
        event.portrait=[]
    payload=event.model_dump(mode='json')
    if event.portraitModel is None or event.kind=='panel':payload.pop('portraitModel',None)
    now=time.time()
    with db(True) as c:
        old=c.execute('SELECT * FROM inbox WHERE id=?',(event.id,)).fetchone()
        if old:
            previous=public(old)
            if json.loads(old['data']).get('_channel','')!=channel(thread) or any(previous.get(k)!=v for k,v in payload.items()):raise Conflict('Duplicate request ID')
            return previous,False
        d=get(event.doc,resolve=False)
        if event.rev!=d['rev'] or d['paused']:raise Conflict('版本已更新或已接管')
        if event.kind=='panel':
            c.execute("UPDATE inbox SET status='superseded',updated=? WHERE doc=? AND kind='panel' AND status IN ('queued','running')",(now,event.doc))
        elif thread:
            # Two tabs can press Send with different IDs before either sees
            # the other's receipt. Serialize this check with the insert.
            expire_edits(c,now)
            if c.execute("""SELECT 1 FROM inbox WHERE kind='edit' AND doc=? AND status IN ('queued','running')
                AND json_extract(data,'$._channel')=? LIMIT 1""",(event.doc,channel(thread))).fetchone():
                raise Conflict('这张照片已有修图请求，请等待完成或先取消')
        item=dict(payload,head=d['head'],schema=d['schema'],panelRev=d['panelRev'])
        if event.kind=='panel':
            item['toneStage']=(d['state'].get('custom') or {}).get('toneStage','before')
        if event.kind=='edit':
            c.execute('DELETE FROM edit_unread WHERE channel=? AND doc=?',(channel(thread),event.doc))
        # Freeze the workflow and available tools in the same transaction as the ticket.
        stored=dict(item,_channel=channel(thread)) if thread else dict(item)
        if event.kind=='edit':
            stored['_photoGuidance']=prompts.snapshot(c)
            guide=portrait.guidance(payload['portrait'],event.preset)
            if guide:
                stored['_photoGuidance']['portraitGuide']=guide
            context=portrait.request_context(d['state'].get('axes',[]),payload['portrait'],guide,
                                             event.person,event.prompt,event.tool,event.portraitModel)
            if context:
                from .portrait_preferences import guide as taste_guide
                preference=taste_guide(c)
                if preference:context['taste']=preference
                stored['_photoGuidance']['portraitContext']=context
        elif not event.prompt.strip():
            from .designer import layout_preferences
            layout=layout_preferences(d,event.tool,prompts.load(c).instructions)
            if layout:stored['_layout']=layout
        c.execute("INSERT INTO inbox VALUES (?,?,?,?,?,'queued',?,'','',0)",(event.id,event.doc,event.kind,now,now,dump(stored)))
        return dict(item,status='queued',at=now,updated=now,receipt=''),True

def expire_edits(c,now):
    # Do not execute an old request after undo, a manual edit, or a lost worker.
    c.execute("""UPDATE inbox SET status='superseded',receipt='photo_changed',updated=?,lease='',expires=0
        WHERE kind='edit' AND status IN ('queued','running') AND EXISTS
        (SELECT 1 FROM docs d WHERE d.id=inbox.doc AND (d.paused OR d.rev!=json_extract(inbox.data,'$.rev')))""",(now,))
    c.execute("""UPDATE inbox SET status='failed',receipt='codex_timeout',updated=?,lease='',expires=0
        WHERE kind='edit' AND json_extract(data,'$._channel') IS NOT NULL AND
        ((status='queued' AND at<?) OR (status='running' AND expires<?))""",(now,now-CLAIM_TIMEOUT,now))

def dispatch_status(key,failure=''):
    """Only delivery of this exact request can fail here. A late callback cannot undo a claim."""
    with db(True) as c:
        expire_edits(c,time.time())
        if failure:
            c.execute("""UPDATE inbox SET status='failed',receipt=?,updated=?
                WHERE id=? AND status='queued' AND kind='edit'""",(failure,time.time(),key))
        return public(c.execute('SELECT * FROM inbox WHERE id=?',(key,)).fetchone())

def claim(kind='edit',key='',doc='',thread=''):
    if kind not in ('edit','panel'):raise ValueError('Invalid request kind')
    now=time.time()
    with db(True) as c:
        if kind=='edit':expire_edits(c,now)
        r=c.execute("""SELECT * FROM inbox WHERE kind=? AND (?='' OR id=?) AND (?='' OR doc=?)
          AND (json_extract(data,'$._channel') IS NULL OR (?!='' AND json_extract(data,'$._channel')=?))
          AND (status='queued' OR (status='running' AND expires<?)) ORDER BY at LIMIT 1""",
          (kind,key,key,doc,doc,key,channel(thread),now)).fetchone()
        if not r:return None
        token=secrets.token_urlsafe(24)
        c.execute("UPDATE inbox SET status='running',lease=?,expires=?,updated=? WHERE id=?",(token,now+600,now,r['id']))
        item=dict(public(r),lease=token,status='running',updated=now)
        stored=json.loads(r['data'])
        if kind=='edit':
            # Never attach a later private edit to a ticket without a snapshot.
            snapshot=stored.get('_photoGuidance') or {}
            if 'toolPolicy' not in snapshot:
                # Older jobs have no decision guide. Retain their original project text.
                snapshot=prompts.guidance(prompts.Settings(revision=0,instructions=snapshot.get('instructions',prompts.WORKFLOW)))
            item['photoGuidance']=snapshot
        elif '_layout' in stored:
            item['layoutPreferences']=stored['_layout']
        return item

def finish(key,token='',status='done',receipt='',panel=None,*,cancel_thread=None):
    if status not in ('cancelled','failed','done','renew'):raise ValueError('Invalid status')
    now=time.time()
    with db(True) as c:
        r=c.execute('SELECT * FROM inbox WHERE id=?',(key,)).fetchone()
        if not r or r['status'] not in ('queued','running'):raise Conflict('Request closed')
        if status=='cancelled' and cancel_thread is not None:
            if r['kind']=='edit' and json.loads(r['data']).get('_channel','')!=channel(cancel_thread):
                raise Conflict('Request belongs to another panel')
        elif not token or not secrets.compare_digest(r['lease'],token) or r['expires']<now:
            raise Conflict('Invalid or expired lease')
        if status=='renew':
            c.execute('UPDATE inbox SET expires=?,updated=? WHERE id=?',(now+600,now,key))
            return public(r)
        if r['kind']=='panel' and status=='done':
            data=public(r)
            d=get(r['doc'],resolve=False)
            stage=(d['state'].get('custom') or {}).get('toneStage','before')
            if d['paused'] or d['schema']!=data['schema'] or d['panelRev']!=data['panelRev'] or stage!=data.get('toneStage','before'):
                status='superseded'
            else:
                if not isinstance(panel,dict) or set(panel)-{'text','scenes','suggestAfter'}:raise ValueError('Invalid panel')
                if not panel.get('text') and not panel.get('scenes'):raise ValueError('Empty panel')
                suggest=panel.get('suggestAfter') is True and bool(d['state'].get('custom')) and stage=='before'
                save(c,d,panel.get('text',d['panelText']),panel.get('scenes',[]),data['panelRev'],suggest)
        c.execute("UPDATE inbox SET status=?,receipt=?,updated=?,lease='',expires=0 WHERE id=?",(status,receipt[:360],now,key))
        return public(c.execute('SELECT * FROM inbox WHERE id=?',(key,)).fetchone())
