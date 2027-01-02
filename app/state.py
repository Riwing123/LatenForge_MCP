"""Immutable revision graph. One durable head per photograph; compare-and-swap on every write."""
import contextlib,sqlite3,json,time,re,hashlib
from xml.etree import ElementTree as ET
from pydantic import BaseModel,ConfigDict,Field,model_validator,create_model
from pathlib import Path
from typing import Literal
from .media import PROJECT,blob,master_exists
from . import warp as motion
from .portrait_axes import Axis
DB=PROJECT/'project.sqlite'
from . import rt_profile
DEFAULT_PANEL="""## RawTherapee
<Slider label="曝光" bind="develop.exposure" unit="EV" />
<Slider label="对比度" bind="develop.contrast" />
<Slider label="高光压缩" bind="develop.highlightCompression" />
<Slider label="阴影" bind="develop.shadows" />
<Slider label="色温" bind="develop.temperature" unit="K" />
<Slider label="饱和度" bind="develop.saturation" />
<Slider label="自然饱和度" bind="develop.vibrance" />"""
class Base(BaseModel):
    model_config=ConfigDict(extra='forbid',allow_inf_nan=False)
class Tone(Base):
    # Only mask-local work belongs to the LF compositor.
    localEV:float=Field(0,ge=-5,le=5)
    localSat:float=Field(0,ge=-100,le=100)

class Point(Base):
    x:float
    y:float
    dx:float=0
    dy:float=0
    r:float=200
    name:str=Field('控制点',max_length=64)
class Stroke(Base):
    mode:Literal['add','subtract']='add'
    kind:Literal['brush','path','polygon']='brush'
    radius:float=Field(40,gt=0,le=4000)
    points:list[tuple[float,float]]=Field(default_factory=list,max_length=20000)
    path:str=Field('',max_length=60000)
    opacity:float=Field(1,ge=0,le=1)
class Mask(Base):
    asset:str|None=None
    label:str=Field('空白',max_length=64)
    strokes:list[Stroke]=Field(default_factory=list,max_length=500)
    invert:bool=False
    feather:float=Field(0,ge=0,le=200)
class Layer(Base):
    name:str=Field(max_length=72)
    heal:bool=False
    enabled:bool=True
    opacity:float=Field(1,ge=0,le=1)
    mode:Literal['normal','screen','multiply']='normal'
    rgb:str|None=None
    color:str=Field('#ffffff',pattern=r'^#[0-9a-fA-F]{6}$')
    mask:Mask
class Heal(Base):
    spots:list[tuple[float,float,float]]=Field(default_factory=list,max_length=64)
    strokes:list[Stroke]=Field(default_factory=list,max_length=64)
    opacity:float=Field(1,gt=0,le=1)

    def layer(self):
        marks=[Stroke(radius=r,points=[(x,y)]) for x,y,r in self.spots]
        mask=Mask(label='局部修复',strokes=marks+self.strokes)
        return Layer(name='局部修复',heal=True,mask=mask,opacity=self.opacity).model_dump()
class Look(Base):
    asset:str
    name:str=Field(max_length=96)
    strength:float=Field(1,ge=0,le=1)
    # Preserve the processing order of existing recipes and history entries.
    afterCustom:bool=False

class ControlHint(Base):
    target:str=Field(min_length=1,max_length=32,pattern=r'^[\w \-·]+$')
    dependsOn:list[str]=Field(default_factory=list,max_length=6)

class PanelHints(Base):
    sensitiveTo:list[Literal['color','luminance','geometry']]=Field(default_factory=list,max_length=3)
    controls:dict[str,ControlHint]=Field(default_factory=dict,max_length=48)

    def checked(self,custom):
        fields=slider_axes(custom,None)
        for name,hint in self.controls.items():
            if not name.startswith('custom.') or name not in fields:raise ValueError('未知自定义控件')
            if any(k==name or k not in fields for k in hint.dependsOn):raise ValueError('未知控件依赖')
        return self.model_dump()

class AssignedProfile(Base):
    space:str=Field(max_length=68)
    inputProfile:str=Field(max_length=100)
    inputModel:Literal['RGB']='RGB'
    profileHash:str=Field(pattern=r'^[a-f0-9]{64}$')
    bits:Literal[8,16,32]
    tagged:bool
    wide:str|None=None
    master:str|None=None


class State(Base):
    rt:dict|None=None
    develop:dict=Field(default_factory=dict)
    inputICC:AssignedProfile|None=None
    warp:motion.Warp|None=None
    axes:list[Axis]=Field(default_factory=list,max_length=384)
    look:Look|None=None
    tone:Tone=Tone()
    mask:Mask=Mask()
    points:list[Point]=Field(default_factory=list,max_length=128)
    layers:list[Layer]=Field(default_factory=list,max_length=40)
    panelKey:str=''
    panel:str=Field(DEFAULT_PANEL,max_length=24000)
    master:str
    protection:dict|None=None
    custom:dict|None=None

MAX_PORTRAIT_BLOCKS=16
PORTRAIT_SECTIONS={
    'face':('脸型','比例','面部','眼睛','鼻子','眉毛'),
    'mouth':('嘴型',),
    'skin':('肤质','肤色','祛瑕','祛纹','面部丰盈','面部提拉'),
    'body':('一键身材','比例','局部'),
}
class PortraitWidget(Base):
    category:Literal['face','mouth','skin','body']|None=None
    section:str|None=None
    label:str|None=None
    bind:str|None=Field(None,min_length=1)
    min:float|None=None
    max:float|None=None
    step:float|None=None
    unit:str|None=None
    @model_validator(mode='after')
    def valid_section(self):
        if self.section is not None and self.section not in PORTRAIT_SECTIONS.get(self.category,()):
            raise ValueError('请指定与人像分类匹配的子页')
        if not self.bind and any(v is not None for v in (self.min,self.max,self.step,self.unit)):
            raise ValueError('人像滑杆需要绑定参数')
        return self

def slider_axes(custom,plan):
    """Numeric channels shared by plan sliders, scenes and the layout designer."""
    axes={'tone.localEV':[-5,5,.05],'tone.localSat':[-100,100,1]}
    axes.update({'develop.'+k:v[2:5] for k,v in rt_profile.NUMERIC.items()})
    axes['mask.feather']=[0,200,1]
    for control in (plan or {}).get('controls',[]):
        axes['warp.'+control['id']]=[control[k] for k in ('min','max','step')]
    for k in (custom or {}).get('params',{}):
        if re.fullmatch(r'[a-zA-Z][a-zA-Z_0-9]{0,47}',k) and k not in ('constructor','prototype'):
            axes['custom.'+k]=[-1e5,1e5,.01]
    return axes

def parse_panel(text,custom=None,plan=None):
    blocks=[]
    portraits=0
    axes=slider_axes(custom,plan)
    for line in text.splitlines():
        s=line.strip()
        if not s:continue
        if s.startswith('#'):blocks.append({'type':'heading','label':s.lstrip('# ')});continue
        if not s.startswith('<'):blocks.append({'type':'note','label':s});continue
        if not s.endswith('/>') or '<!' in s or '<?' in s:raise ValueError('面板组件须独占一行并闭合')
        node=ET.fromstring(s)
        if len(node):raise ValueError('面板组件不可嵌套')
        if node.tag=='Portrait':
            portraits+=1
            if portraits>MAX_PORTRAIT_BLOCKS:raise ValueError('人像组件过多')
            widget=PortraitWidget.model_validate(node.attrib)
            b=dict(type=node.tag,**widget.model_dump(exclude_none=True))
            if not widget.bind:  # Legacy layouts predate parameter bindings.
                blocks.append(b)
                continue
        else:
            if node.tag not in ('Slider','PointEditor','MaskEditor','CompareView','CropView','Histogram','Reset','WarpEditor','WarpDifference'):raise ValueError('未注册组件 '+node.tag)
            if set(node.attrib)-{'label','bind','min','max','step','unit'}:raise ValueError('未知组件属性')
            b=dict(node.attrib,type=node.tag)
        if node.tag in ('Slider','Portrait'):
            k=b.get('bind','')
            if k not in axes:
                # Plain sliders can also address manually placed points or older custom keys.
                point=re.fullmatch(r'points\.[0-9]{1,3}\.(?:dx|dy|r)',k)
                extra=k.startswith('custom.') and k[7:] in (custom or {}).get('params',{})
                if node.tag=='Portrait' or not (point or extra):raise ValueError('未绑定参数 '+k)
            channel=next((c for c in (plan or {}).get('controls',[]) if k=='warp.'+c['id']),None)
            if channel:
                for attr in ('label','unit'):b.setdefault(attr,channel[attr])
            defaults=axes[k] if channel or node.tag=='Portrait' or k.startswith(('tone.','develop.')) else (-100,100,1)
            for attr,val in zip(('min','max','step'),defaults):
                b[attr]=float(b.get(attr,val))
                if not abs(b[attr])<=1.e6:raise ValueError('参数无效')
            if b['min']>=b['max'] or b['step']<=0:raise ValueError('数轴范围无效')
            if k.startswith(('tone.','develop.')) and (b['min']<defaults[0] or b['max']>defaults[1]):
                raise ValueError('高级调色滑杆超出范围')
            if node.tag=='Portrait':
                b.setdefault('unit','')
                if b['min']<defaults[0] or b['max']>defaults[1] or b['step']>b['max']-b['min']:
                    raise ValueError('人像参数超出方案范围')
        blocks.append(b)
    if len(blocks)>100:raise ValueError('面板过大')
    return blocks
def validate(s,d):
    obj=State.model_validate(s)
    if obj.rt:
        from .rawtherapee import recipe
        if obj.rt.get('version')!=rt_profile.VERSION:raise ValueError('RT 版本不符')
        if obj.rt.get('pending') and (obj.master or obj.rt.get('wide') or obj.rt.get('master')):
            raise ValueError('待显影版本不能引用其他版本的底图')
        if obj.rt.get('wide') and (not blob(obj.rt['wide']).is_file() or obj.master!=obj.rt['master']):
            raise ValueError('显影底图缺失或与配方不匹配')
        if not rt_profile.matches(recipe(obj.rt['recipe']),obj.develop):
            raise ValueError('显影参数与 PP3 不符')
    if obj.inputICC:
        if d.get('raw'):raise ValueError('指定输入配置仅适用于 RGB 文件')
        if obj.inputICC.wide and not blob(obj.inputICC.wide).is_file():
            raise ValueError('缺少输入色彩底图')
    if obj.custom is not None:
        if 'nativePreview' in obj.custom:
            from .custom import preview_layout
            preview_layout(obj.custom['nativePreview'])
        if obj.custom.get('colorSpace','srgb') not in ('srgb','linear-rec2020'):
            raise ValueError('不支持的扩展色彩空间')
        if obj.custom.get('toneStage','before') not in ('before','after'):raise ValueError('无效的调色顺序')
        if 'panelHints' in obj.custom:
            obj.custom['panelHints']=PanelHints.model_validate(obj.custom['panelHints']).checked(obj.custom)
    motion.validate(obj.warp,d)
    parse_panel(obj.panel,obj.custom,obj.warp.model_dump() if obj.warp else None)
    for p in obj.points:
        if not (0<=p.x<d['w'] and 0<=p.y<d['h'] and 1<=p.r<=2*max(d['w'],d['h']) and max(abs(p.dx),abs(p.dy))<=p.r):
            raise ValueError('控制点超出画面或位移大于半径')
    for layer in obj.layers:
        if layer.heal:
            from .repair import check
            check(layer,d)
    if not obj.master and not (obj.rt or {}).get('pending'):raise ValueError('缺失底图')
    if obj.master and not master_exists(obj.master,(obj.rt or {}).get('wide')):
        raise ValueError('显影底图缺失或与配方不匹配')
    for key in [obj.mask.asset]+[l.mask.asset for l in obj.layers]+[l.rgb for l in obj.layers]:
        if key and not blob(key).is_file():raise ValueError('缺失素材')
    if obj.look:
        from .media import array,np
        lut=array(obj.look.asset)
        if lut.ndim!=4 or lut.dtype!=np.float32 or lut.shape!=(lut.shape[0],)*3+(3,) or not 2<=lut.shape[0]<=65:
            raise ValueError('无效 LUT')
    for m in [obj.mask]+[l.mask for l in obj.layers]:
        for stroke in m.strokes:
            if stroke.kind=='path':
                from .masks import validate_path
                validate_path(stroke.path)
            elif not stroke.points or any(abs(x)>1000000 or abs(y)>1000000 for x,y in stroke.points):raise ValueError('笔触无效')
    return obj.model_dump(mode='json')
def dump(d):return json.dumps(d,separators=(',',':'),ensure_ascii=False,allow_nan=False)
class Conflict(ValueError):pass
@contextlib.contextmanager
def db(write=False):
    c=sqlite3.connect(DB,timeout=15)
    c.row_factory=sqlite3.Row
    try:
        c.execute('BEGIN IMMEDIATE' if write else 'BEGIN')
        yield c
        c.commit()
    finally:c.close()
with db(True) as c:
    c.executescript("""
    CREATE TABLE IF NOT EXISTS docs(id TEXT PRIMARY KEY, metadata TEXT, head INTEGER, rev INTEGER, redo TEXT, paused INTEGER);
    CREATE TABLE IF NOT EXISTS closed_docs(doc TEXT PRIMARY KEY REFERENCES docs(id));
    CREATE TABLE IF NOT EXISTS lut_library(asset TEXT PRIMARY KEY, name TEXT NOT NULL, filename TEXT NOT NULL, hidden INTEGER NOT NULL DEFAULT 0);
    CREATE TABLE IF NOT EXISTS project_instructions(id INTEGER PRIMARY KEY CHECK(id=1), revision INTEGER NOT NULL, body TEXT);
    CREATE TABLE IF NOT EXISTS portrait_taste(id INTEGER PRIMARY KEY CHECK(id=1), revision INTEGER NOT NULL, body TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS aesthetic_preferences(id INTEGER PRIMARY KEY CHECK(id=1), revision INTEGER NOT NULL,
        body TEXT NOT NULL, refs TEXT NOT NULL, next_id INTEGER NOT NULL);
    CREATE TABLE IF NOT EXISTS revisions(id INTEGER PRIMARY KEY, doc TEXT, parent INTEGER, at REAL, author TEXT, title TEXT, state TEXT);
    CREATE INDEX IF NOT EXISTS rev_doc ON revisions(doc,id DESC);
    CREATE TABLE IF NOT EXISTS panels(doc TEXT PRIMARY KEY, scope TEXT, seq INTEGER, content TEXT);
    CREATE TABLE IF NOT EXISTS contexts(client TEXT PRIMARY KEY, at REAL, data TEXT);
    CREATE TABLE IF NOT EXISTS inbox(id TEXT PRIMARY KEY, doc TEXT, kind TEXT, at REAL, updated REAL,
        status TEXT, data TEXT, receipt TEXT, lease TEXT, expires REAL);
    CREATE INDEX IF NOT EXISTS pending ON inbox(kind,status,at);
    CREATE TABLE IF NOT EXISTS edit_unread(channel TEXT, doc TEXT, ticket TEXT, PRIMARY KEY(channel,doc));
    CREATE TABLE IF NOT EXISTS requests(doc TEXT, request TEXT, fingerprint TEXT, PRIMARY KEY(doc,request));
    """)
def initial_state(meta,protection=None):
    return State(master=meta['master'],protection=protection,rt=meta.get('rt'),
                 develop=meta.get('develop',{})).model_dump()

def add(meta):
    doc=meta['id']
    with db(True) as c:
        if not c.execute('SELECT id FROM docs WHERE id=?',(doc,)).fetchone():
            state=initial_state(meta)
            head=c.execute('INSERT INTO revisions(doc,parent,at,author,title,state) VALUES(?,?,?,?,?,?)',
                (doc,None,time.time(),'local','导入原片',dump(state))).lastrowid
            c.execute('INSERT INTO docs VALUES(?,?,?,0,?,0)',(doc,dump(meta),head,'[]'))
        c.execute('DELETE FROM closed_docs WHERE doc=?',(doc,))
    return doc
def catalog():
    with db() as c:
        # Keep every project document accessible to the SDK and the restore list.
        return [dict(json.loads(row[0]),rev=row[1],closed=bool(row[2])) for row in c.execute(
            'SELECT metadata,rev,doc IS NOT NULL FROM docs LEFT JOIN closed_docs ON doc=id ORDER BY docs.rowid')]

def filmstrip(ids,visible):
    # Clear only the IDs the user confirmed, leaving concurrent imports alone.
    sql=('DELETE FROM closed_docs WHERE doc=?' if visible else
         'INSERT OR IGNORE INTO closed_docs(doc) SELECT id FROM docs WHERE id=?')
    with db(True) as c:
        return c.executemany(sql,[(key,) for key in ids]).rowcount

def materialize(d,stop=None):
    """Fill only the derived pixels of this exact revision, without moving the head."""
    from . import rawtherapee as rt
    s=d['state']
    if not rt.pending(s):return
    result=rt.resolve(d['meta'],s,stop)
    ready=validate({**s,**result},d['meta'])
    with db(True) as c:
        c.execute('UPDATE revisions SET state=? WHERE doc=? AND id=? AND state=?',
                  (dump(ready),d['meta']['id'],d['head'],dump(s)))

def get(doc,rev_id=None,*,resolve=True):
    with db() as c:
        r=c.execute('SELECT * FROM docs WHERE id=?',(doc,)).fetchone()
        if not r: raise ValueError('找不到照片')
        head=rev_id or r['head']
        row=c.execute('SELECT * FROM revisions WHERE doc=? AND id=?',(doc,head)).fetchone()
        if not row:raise ValueError('找不到编辑版本')
        state=json.loads(row['state'])
        visual=hashlib.sha256(dump({k:v for k,v in state.items() if k not in ('panel','panelKey')}).encode()).hexdigest()[:24]
        out=dict(visual=visual,meta=json.loads(r['metadata']),head=head,rev=r['rev'],paused=bool(r['paused']),
                    undo=bool(row['parent']),redo=r['redo']!='[]',state=state,ui=parse_panel(state['panel'],state['custom'],state.get('warp')))
        from .bridge import attach
        from .color import describe
        from .rt_preview import staged
        out['rtPreview']=staged.available()
        if state.get('custom'):
            from .custom import native_profile
            out['nativePreview']=bool(native_profile(state['custom']))
        from .rawtherapee import DRAFT_EDGE
        out['rtDraftEdge']=DRAFT_EDGE
        out['color']=describe(out)
        attach(c,out)
    # Never wait for RT with an open SQLite transaction. Pixel consumers
    # (SDK, masks, 1:1, proof and export) opt into quality by default.
    if resolve and (state.get('rt') or {}).get('pending'):
        materialize(out)
        ready=get(doc,rev_id,resolve=False)
        if (ready['state'].get('rt') or {}).get('pending'):
            raise Conflict('显影期间版本已更新，请重新观察')
        return ready
    return out
def history(doc):
    with db() as c:
        return [dict(x) for x in c.execute('SELECT id,parent,at,author,title FROM revisions WHERE doc=? ORDER BY id DESC',(doc,))]
def commit(doc,base,actor,title,s,act='edit',target=None,request='',fingerprint='',event=None):
    with db(True) as c:
        row=c.execute('SELECT * FROM docs WHERE id=?',(doc,)).fetchone()
        if not row: raise ValueError('照片不存在')
        if request:
            old=c.execute('SELECT fingerprint FROM requests WHERE doc=? AND request=?',(doc,request)).fetchone()
            if old:
                if old[0]!=fingerprint: raise Conflict('重复请求 ID 内容不同')
                return
        if row['rev']!=base:raise Conflict('已有更新，请重新读取工程')
        if row['paused'] and actor!='user':raise Conflict('用户已暂停 Agent 写入')
        if event is not None:
            # Check ownership, user cancellation and the original base inside the pixel transaction.
            if actor!='agent' or not event.get('lease'):raise Conflict('Agent lease required')
            changed=c.execute("""UPDATE inbox SET status='done',updated=?,receipt=?,lease='',expires=0
                WHERE doc=? AND id=? AND kind='edit' AND status='running' AND lease=? AND expires>?
                AND json_extract(data,'$.rev')=?""",(time.time(),event.get('receipt','')[:360],
                doc,event['id'],event['lease'],time.time(),base))
            if not changed.rowcount:raise Conflict('Request closed, expired or stale')
            # Write the notice with the pixels and receipt. Never infer unread
            # edits from old receipts or from a reply without an edit.
            c.execute("""INSERT OR REPLACE INTO edit_unread(channel,doc,ticket)
                SELECT coalesce(json_extract(data,'$._channel'),''),doc,id FROM inbox WHERE id=?""",
                (event['id'],))
        head,redo,paused=row['head'],json.loads(row['redo']),row['paused']
        if act=='pause':paused=int(not paused)
        elif act=='undo':
            prev=c.execute('SELECT parent FROM revisions WHERE id=?',(head,)).fetchone()[0]
            if prev is None:raise ValueError('没有可撤销的操作')
            redo.append(head);head=prev
        elif act=='redo':
            if not redo:raise ValueError('没有可重做的操作')
            head=redo.pop()
        elif act=='goto':
            if not c.execute('SELECT id FROM revisions WHERE doc=? AND id=?',(doc,target)).fetchone():raise ValueError('历史版本不存在')
            head=target;redo=[]
        else:
            checked=validate(s,json.loads(row['metadata']))
            head=c.execute('INSERT INTO revisions(doc,parent,at,author,title,state) VALUES(?,?,?,?,?,?)',
                           (doc,head,time.time(),actor,title[:80],dump(checked))).lastrowid
            redo=[]
        c.execute('UPDATE docs SET head=?,rev=rev+1,redo=?,paused=? WHERE id=?',(head,dump(redo),paused,doc))
        # Queued or claimed edits from any chat no longer own the base version.
        c.execute("""UPDATE inbox SET status='superseded',receipt='photo_changed',updated=?,lease='',expires=0
            WHERE kind='edit' AND status IN ('queued','running') AND doc=?""",(time.time(),doc))
        if request:c.execute('INSERT INTO requests VALUES(?,?,?)',(doc,request,fingerprint))
