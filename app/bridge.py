"""Data-only UI and intent transport. UI publication never calls the pixel engine."""
import hashlib,json,secrets,time,uuid,re
from typing import Literal
from pydantic import Field
from .state import Base,Conflict,Tone,db,dump,get,parse_panel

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
    a={'tone.'+k:([-5,5,.05] if k in ('ev','localEV') else [0 if k in ('fade','vignette') else -100,100,1]) for k in Tone.model_fields}
    a['mask.feather']=[0,200,1]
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
        a[name]=[control[k] for k in ('min','max','step')]
        for i,p in enumerate(control['pulls']):location(f'{name}.pulls.{i}',p,4*max(w,h)/max(-control['min'],control['max']))
    for k in (s.get('custom') or {}).get('params',{}):
        if re.fullmatch(r'[a-zA-Z][a-zA-Z_0-9]{0,47}',k) and k not in ('constructor','prototype'):
            a['custom.'+k]=[-1e5,1e5,.01]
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
    if text!=s['panel']:d['ui']=parse_panel(text,s.get('custom'),s.get('warp'))
    return d

def save(c,d,text,scenes,seq):
    if len(text)>24000:raise ValueError('Panel too large')
    parse_panel(text,d['state'].get('custom'),d['state'].get('warp'))
    content=dump(dict(text=text,scenes=validate_scenes(d,scenes),schema=d['schema']))
    doc=d['meta']['id']
    row=c.execute('SELECT seq FROM panels WHERE doc=?',(doc,)).fetchone()
    if (row[0] if row else 0)!=seq:raise Conflict('Panel was updated')
    if d['paused']:raise Conflict('用户已接管或锁定')
    c.execute('INSERT OR REPLACE INTO panels VALUES(?,?,?,?)',(doc,d['state'].get('panelKey',''),seq+1,content))

def publish_text(d,body,fingerprint):
    doc=d['meta']['id']
    with db(True) as c:
        current=get(doc)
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

class Context(Base):
    client:str=Field(pattern='^[a-zA-Z0-9-]{1,64}$')
    doc:str=Field(max_length=64)
    rev:int
    tool:str=Field(max_length=32)
    lang:Literal['en','zh']='zh'
    person:int=Field(0,ge=0,le=100)
    preset:str=Field('',max_length=48)
    point:int|None=Field(None,ge=0,le=127)
    region:tuple[float,float,float,float]|None=None

class Intent(Context):
    id:str=Field(pattern='^[a-zA-Z0-9-]{8,64}$')
    kind:Literal['edit','panel']
    prompt:str=Field('',max_length=1200)

def context(data):
    ctx=Context.model_validate(data)
    with db(True) as c:
        now=time.time()
        c.execute('DELETE FROM contexts WHERE at<?',(now-120,))
        c.execute('INSERT OR REPLACE INTO contexts VALUES(?,?,?)',(ctx.client,now,dump(ctx.model_dump())))
    return {'ok':True}

def contexts():
    with db() as c:
        return [dict(json.loads(r['data']),at=r['at']) for r in c.execute('SELECT * FROM contexts WHERE at>? ORDER BY at DESC LIMIT 16',(time.time()-90,))]

def public(r):
    return dict(json.loads(r['data']),status=r['status'],at=r['at'],updated=r['updated'],receipt=r['receipt'])

def recent(doc):
    with db() as c:
        return [public(r) for r in c.execute('SELECT * FROM inbox WHERE doc=? ORDER BY at DESC LIMIT 24',(doc,))]

def enqueue(data):
    event=Intent.model_validate(data)
    if event.kind=='edit' and not event.prompt.strip() and not event.preset:raise ValueError('Empty request')
    now=time.time()
    with db(True) as c:
        old=c.execute('SELECT * FROM inbox WHERE id=?',(event.id,)).fetchone()
        if old:
            if any(public(old).get(k)!=v for k,v in event.model_dump(mode='json').items()):raise Conflict('Duplicate request ID')
            return public(old),False
        d=get(event.doc)
        if event.rev!=d['rev'] or d['paused']:raise Conflict('版本已更新或已接管')
        if event.kind=='panel':
            c.execute("UPDATE inbox SET status='superseded',updated=? WHERE doc=? AND kind='panel' AND status IN ('queued','running')",(now,event.doc))
        item=dict(event.model_dump(mode='json'),head=d['head'],schema=d['schema'],panelRev=d['panelRev'])
        c.execute("INSERT INTO inbox VALUES (?,?,?,?,?,'queued',?,'','',0)",(event.id,event.doc,event.kind,now,now,dump(item)))
        return dict(item,status='queued',at=now,updated=now,receipt=''),True

def claim(kind='edit',key='',doc=''):
    if kind not in ('edit','panel'):raise ValueError('Invalid request kind')
    now=time.time()
    with db(True) as c:
        r=c.execute("""SELECT * FROM inbox WHERE kind=? AND (?='' OR id=?) AND (?='' OR doc=?)
          AND (status='queued' OR (status='running' AND expires<?)) ORDER BY at LIMIT 1""",(kind,key,key,doc,doc,now)).fetchone()
        if not r:return None
        token=secrets.token_urlsafe(24)
        c.execute("UPDATE inbox SET status='running',lease=?,expires=?,updated=? WHERE id=?",(token,now+600,now,r['id']))
        return dict(public(r),lease=token,status='running',updated=now)

def finish(key,token='',status='done',receipt='',panel=None):
    if status not in ('cancelled','failed','done','renew'):raise ValueError('Invalid status')
    now=time.time()
    with db(True) as c:
        r=c.execute('SELECT * FROM inbox WHERE id=?',(key,)).fetchone()
        if not r or r['status'] not in ('queued','running'):raise Conflict('Request closed')
        if status!='cancelled' and (not token or not secrets.compare_digest(r['lease'],token) or r['expires']<now):
            raise Conflict('Invalid or expired lease')
        if status=='renew':
            c.execute('UPDATE inbox SET expires=?,updated=? WHERE id=?',(now+600,now,key))
            return public(r)
        if r['kind']=='panel' and status=='done':
            data=public(r)
            d=get(r['doc'])
            if d['paused'] or d['schema']!=data['schema'] or d['panelRev']!=data['panelRev']:
                status='superseded'
            else:
                if not isinstance(panel,dict) or set(panel)-{'text','scenes'}:raise ValueError('Invalid panel')
                if not panel.get('text') and not panel.get('scenes'):raise ValueError('Empty panel')
                save(c,d,panel.get('text',d['panelText']),panel.get('scenes',[]),data['panelRev'])
        c.execute("UPDATE inbox SET status=?,receipt=?,updated=?,lease='',expires=0 WHERE id=?",(status,receipt[:360],now,key))
        return public(c.execute('SELECT * FROM inbox WHERE id=?',(key,)).fetchone())
