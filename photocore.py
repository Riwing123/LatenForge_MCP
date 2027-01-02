"""PhotoCore local SDK and CLI. All writes carry the observed revision number."""
import sys,json,os,uuid,hashlib,argparse,shutil
from pathlib import Path
from urllib.parse import urlencode
import http.client, urllib.parse
ROOT=Path(__file__).resolve().parent
class Studio:
    def __init__(self,port=None,*,thread=None):
        self.port=port or int(os.getenv('PHOTOCORE_PORT','7926'))
        self.url=f'http://127.0.0.1:{self.port}/api/'
        # A fork can share CODEX_SESSION_ID with its parent. Route only by thread.
        self.thread=thread
    def request(self,path,body=None,files=None):
        key=ROOT/f'.runtime/agent-{self.port}.key'
        auto=self.port==7926 and path!='doctor' and os.getenv('PHOTOCORE_AUTOSTART','1')!='0'
        def start():
            from scripts.launch import ensure_studio
            ensure_studio(from_client=True)
            return key.read_text().strip()
        headers={'X-Agent':start() if auto and not key.is_file() else key.read_text().strip()}
        thread=os.getenv('CODEX_THREAD_ID') if self.thread is None else self.thread
        if thread:
            try:headers['X-PC-Thread']=str(uuid.UUID(thread))
            except ValueError:
                if self.thread is not None:raise
        if os.getenv('PHOTOCORE_AUTO_UI')=='0':headers['X-PC-Auto-UI']='0'
        if files:
            import httpx
            with httpx.Client(trust_env=False,timeout=300) as c:
                try:r=c.post(self.url+path,headers=headers,files=files)
                except httpx.ConnectError:
                    if not auto:raise
                    headers['X-Agent']=start()
                    r=c.post(self.url+path,headers=headers,files=files)
                if not r.is_success:raise ValueError(r.text)
                return r.json()
        # Detect blocked loopback connections quickly. Rendering and exporting
        # still get the full timeout once the studio has accepted a connection.
        c=http.client.HTTPConnection('127.0.0.1',self.port,timeout=3)
        try:
            data=None if body is None else json.dumps(body,allow_nan=False).encode()
            # Only reconnect before sending any bytes. A committed write must
            # never be replayed when the response was delayed or interrupted.
            try:c.connect()
            except ConnectionRefusedError:
                if not auto:raise
                headers['X-Agent']=start()
                c.connect()
            c.sock.settimeout(300)
            c.request('GET' if body is None else 'POST','/api/'+path,data,{**headers,'Content-Type':'application/json'})
            r=c.getresponse()
            payload=r.read()
            if r.status==404 and path.startswith('develop/'):
                raise ValueError('当前工作台不提供 RawTherapee 接口。切换前请先完成正在进行的编辑和导出，参见 docs/rawtherapee.md')
            if r.status!=200:raise ValueError(payload.decode('utf8',errors='replace'))
            return json.loads(payload) if 'json' in r.getheader('content-type','') else payload
        finally:c.close()
    def docs(self):return self.request('docs')
    def aesthetics(self):
        """Read the shared text and numbered reference index without selecting a photo."""
        return self.request('prompts/aesthetics')
    def save_aesthetics(self,revision,*,text=None,references=None):
        """Only on user request. Omit unchanged fields. Supply the full index if editing references."""
        body=dict(revision=revision)
        if text is not None:body['text']=text
        if references is not None:body['references']=references
        return self.request('prompts/aesthetics',body)
    def index(self,path,recursive=False):return self.request('catalog/index',dict(folder=str(Path(path).resolve()),recursive=recursive))
    def catalog(self,**options):return self.request('catalog?'+urlencode(options))
    def open_source(self,key):return self.request('catalog/open/'+key,{})
    def link(self,path):return self.request('link',{'path':str(Path(path).resolve())})
    def get(self,doc,compact=False):return self.request('doc/'+doc+('?compact=1' if compact else ''))
    def progress(self,doc,title,status='running',completed=None,total=None):
        """Optional stage for long jobs. Never writes document state."""
        return self.request('progress/'+doc,dict(title=title,status=status,completed=completed,total=total))
    def edit(self,doc,base,op='edit',title=None,**kwargs):
        if op=='strokes' and 'file' in kwargs:
            # Only the trusted local SDK resolves paths. No path is sent to the web service.
            path=Path(kwargs.pop('file'))
            if 'strokes' in kwargs or str(path).startswith(('\\\\','//')) or path.suffix.lower() not in ('.path','.json') or not path.is_file():
                raise ValueError('请指定一个本地 .path 或 .json 笔触文件')
            with path.open('rb') as stream:data=stream.read(8*1024**2+1)
            if len(data)>8*1024**2:raise ValueError('笔触文件不能超过 8 MiB')
            text=data.decode('utf-8-sig')
            kwargs['strokes']=([dict(kind='path',path=text.strip())] if path.suffix.lower()=='.path' else json.loads(text))
        body={'base':base,'op':op,'title':title or op,'request':uuid.uuid4().hex,**kwargs}
        return self.request('change/'+doc,body)
    def connect(self,thread=''):
        """Bind standalone tabs until shutdown. An empty string clears that binding."""
        return self.request('bridge/thread',dict(thread=thread))
    def apply_event(self,event,operation,receipt=''):
        """Commit one operation and its receipt atomically at the originally observed revision."""
        if {'base','request','event'} & operation.keys():raise ValueError('Reserved operation keys')
        ticket=dict(id=event['id'],lease=event['lease'],receipt=receipt)
        return self.edit(event['doc'],event['rev'],event=ticket,**operation)
    def contexts(self):return self.request('bridge/contexts')
    def events(self,doc):return self.request('bridge/recent/'+doc)
    def next_event(self,kind='edit',key='',doc='',wait=0):
        item=self.request('bridge/claim',dict(kind=kind,key=key,doc=doc,wait=wait))
        # Older running studios cannot snapshot the bundled definitions. Only
        # fill that gap locally, never reload preferences or replace a snapshot.
        if item and kind=='edit' and (item.get('portrait') or item.get('preset')):
            snapshot=item.get('photoGuidance')
            if isinstance(snapshot,dict) and 'portraitGuide' not in snapshot:
                from app.portrait import guidance
                guide=guidance(item.get('portrait'),item.get('preset',''),source='claim')
                if guide:
                    return dict(item,photoGuidance=dict(snapshot,portraitGuide=guide))
        return item
    def finish(self,event,receipt='',status='done',panel=None):
        return self.request('bridge/finish',dict(id=event['id'],lease=event['lease'],status=status,receipt=receipt,panel=panel))
    def panel(self,d,scenes,text=None):
        return self.edit(d['meta']['id'],d['rev'],'ui',text=d['panelText'] if text is None else text,
                         mode='replace',scenes=scenes,panelRev=d['panelRev'])
    def pixels(self,doc,rect,source='current',**opts):
        """Read an unscaled ROI as a contiguous 16-bit RGB (or single-channel) array."""
        import numpy as np,cv2
        data=self.view(doc,rect=rect,source=source,format='png',**opts)
        a=cv2.imdecode(np.frombuffer(data,np.uint8),cv2.IMREAD_UNCHANGED)
        return a[:,:,::-1].copy() if a.ndim==3 else a
    def view(self,doc,**params):return self.request('view/'+doc,params)
    def color(self,doc,*,space='srgb',intent='perceptual',full=False,head=None,patch=None,bpc=True,dither=False):
        """Per-channel histogram, added clipping and gamut risk. No edit is committed."""
        return self.request('color/'+doc,dict(space=space,intent=intent,full=full,head=head,patch=patch,bpc=bpc,dither=dither))
    def sample(self,doc,x,y,*,radius=2,space='srgb',intent='perceptual',bpc=True,paper=False,head=None):
        """Read full-resolution output channels, D50 Lab and output conversion error."""
        return self.request('color/'+doc+'/sample',dict(x=x,y=y,radius=radius,space=space,intent=intent,
                                                       bpc=bpc,paper=paper,head=head))
    def profiles(self):
        return self.request('icc')
    def import_profile(self,path):
        """Install an RGB or CMYK print profile in the current local project, returning its stable ID."""
        f=Path(path)
        if f.suffix.lower() not in ('.icc','.icm') or not 132<=f.stat().st_size<=8*1024**2:
            raise ValueError('Expected an RGB or CMYK print .icc/.icm profile up to 8 MiB')
        return self.request('icc',files={'file':(f.name,f.read_bytes(),'application/vnd.iccprofile')})
    def develop(self,doc,full=False):
        """Read the shared RT parameters, bounds and optionally the complete PP3."""
        return self.request('develop/'+doc+('?full=1' if full else ''))
    def import_pp3(self,doc,base,path):
        p=Path(path)
        if p.suffix.lower()!='.pp3' or p.stat().st_size>2**20:raise ValueError('Expected a PP3 up to 1 MiB')
        return self.edit(doc,base,patch={'develop':{'pp3':p.read_text(encoding='utf-8-sig')}})
    def raw(self,doc,mode='inspect',**kw):return self.request('raw/'+doc+'?'+urlencode(dict(mode=mode,**kw)))
    def landmarks(self,doc,kind='face',pixels=True):
        if kind not in ('face','pose'):raise ValueError('face or pose')
        m=self.get(doc)['meta']
        points=self.request('landmarks/'+doc+'?kind='+kind)
        if not pixels:return points
        return [[[x*m['w'],y*m['h']] for x,y in person] for person in points]
    def field(self,xy,rect):
        """Register a dense or sparse sampled displacement grid, measured in full document pixels."""
        import numpy as np
        xy=np.ascontiguousarray(xy,dtype='<f4')
        if xy.ndim!=3 or xy.shape[2]!=2:raise ValueError('expected [height,width,2]')
        h,w=xy.shape[:2]
        key=self.request(f'field?width={w}&height={h}',files={'file':('motion.f32',xy.tobytes())})['asset']
        return dict(asset=key,rect=list(rect))
    def design(self,doc,base,plan,scope='free',panel=None):
        args=dict(plan=plan,scope=scope)
        if panel is not None:args['panel']=panel
        return self.edit(doc,base,'design',plan['title'] if plan else '移除自主修形',**args)
    def tune(self,doc,base,**values):
        return self.edit(doc,base,'edit','调整自主修形',patch={'values':values})
    def prepare(self,doc,base,rect=None,padding=128):
        return self.request('prepare/'+doc,dict(base=base,rect=rect,padding=padding))
    def patch(self,doc,base,path,rect,title='生成候选',resize=False):
        state=self.get(doc)
        if state['paused'] or state['rev']!=base:raise ValueError('请检查接管状态和文档版本')
        with open(path,'rb') as f:
            asset=self.request('upload?patch=true',files={'file':(Path(path).name,f)})['asset']
        return self.edit(doc,base,'patch',title,rect=rect,asset=asset,resize=resize)
    def export(self,doc,fmt='tif',head=None,options=None):
        body=dict(format=fmt,head=head)
        if options is not None:body['options']=options
        return self.request('export/'+doc,body)
    def panel_review(self,doc,base):
        """Inspect a few small trial renders locally without creating an edit."""
        return self.request('panel-review/'+doc,dict(base=base))
    def accelerate(self,operation_hash,script,*,halo=0,thumbnail=None):
        """Trust a reviewed local preview companion for one immutable operation.

        This is executable code with local user privileges. No HTTP upload,
        history mutation, or change to export. Pass None to detach it.
        """
        if len(operation_hash)!=64 or any(c not in '0123456789abcdef' for c in operation_hash):
            raise ValueError('Invalid operation hash')
        trust=ROOT/'.runtime'/'trusted'
        store=trust/'native'
        config=store/(operation_hash+'.json')
        if script is None:
            config.unlink(missing_ok=True)
            return
        base=Path(self.request('doctor')['project'])/'operations'/(operation_hash+'.py')
        if not (trust/operation_hash).is_file() or hashlib.sha256(base.read_bytes()).hexdigest()!=operation_hash:
            raise ValueError('Base operation is missing or not trusted')
        if type(halo)!=int or not 0<=halo<=128 or (thumbnail is not None and
            (not isinstance(thumbnail,list) or len(thumbnail)!=2 or
             not all(type(v)==int and 1<=v<=1024 for v in thumbnail))):
            raise ValueError('Invalid native preview dimensions')
        data=Path(script).read_bytes()
        digest=hashlib.sha256(data).hexdigest()
        store.mkdir(exist_ok=True)
        def publish(dst,data):
            tmp=store/(uuid.uuid4().hex+'.tmp')
            tmp.write_bytes(data)
            os.replace(tmp,dst)
        publish(store/(digest+'.py'),data)
        publish(config,json.dumps(dict(digest=digest,halo=halo,thumbnail=thumbnail)).encode())
        return digest

    def install(self,doc,base,script,params,panel,*,tone_stage='before',panel_hints=None,color_space='srgb',native_preview=None):
        """Install locally reviewed Python only. The worker has ordinary user rights.

        RT develops first. srgb supplies uint16, linear-rec2020 supplies float32.
        tone_stage selects masked adjustments before or after the algorithm.
        Optional native_preview declares the halo and global thumbnail used
        by the script's reviewed C++/OpenCL native_effect. See docs/native-effects.md.
        """
        if color_space not in ('srgb','linear-rec2020'):
            raise ValueError('Unsupported custom color space')
        data=Path(script).read_bytes()
        digest=hashlib.sha256(data).hexdigest()
        target=Path(self.request('doctor')['project'])/'operations'
        target.mkdir(exist_ok=True)
        script=target/(digest+'.py')
        script.write_bytes(data)
        stamp=ROOT/'.runtime/trusted'/digest
        stamp.parent.mkdir(exist_ok=True);stamp.touch()
        operation=dict(hash=digest,params=params,toneStage=tone_stage)
        if color_space!='srgb':operation['colorSpace']=color_space
        if panel_hints is not None:operation['panelHints']=panel_hints
        if native_preview is not None:operation['nativePreview']=native_preview
        return self.edit(doc,base,'custom','安装本地算法',operation=operation,panel=panel)
def main():
    ap=argparse.ArgumentParser(description='PhotoCore CLI. Use @file.json for a JSON body.')
    ap.add_argument('action',choices=['docs','doctor','link','get','history','edit','view','raw','develop','face','pose','export','panel','patch','install','index','catalog','open','prepare','design','tune','field','contexts','events','claim','finish','canvas','connect','disconnect','progress'])
    ap.add_argument('target',nargs='?',default='')
    ap.add_argument('arg',nargs='?',default='')
    ap.add_argument('--out');ap.add_argument('--base',type=int)
    ap.add_argument('--recursive',action='store_true')
    ap.add_argument('--file');ap.add_argument('--panel');ap.add_argument('--trust-code',action='store_true')
    a=ap.parse_args();s=Studio();d=a.target;k=a.action
    def obj():return json.loads(Path(a.arg[1:]).read_text(encoding='utf-8-sig') if a.arg.startswith('@') else a.arg or '{}')
    if k in ('edit','panel','patch','prepare','install','design','tune') and a.base is None:ap.error('write requires --base REV')
    if k in ('docs','doctor'):out=s.request(k)
    elif k=='connect':
        if not d:ap.error('Pass an explicit thread UUID')
        out=s.connect(d)
    elif k=='disconnect':out=s.connect()
    elif k=='contexts':out=s.contexts()
    elif k=='events':out=s.events(d)
    elif k=='claim':out=s.next_event(key=d,**obj())
    elif k=='finish':out=s.request('bridge/finish',dict(id=d,**obj()))
    elif k=='canvas':out=s.panel(s.get(d),obj())
    elif k=='link':out=s.link(d)
    elif k=='catalog':out=s.catalog(q=d,**obj())
    elif k=='index':out=s.index(d,a.recursive)
    elif k=='open':out=s.open_source(d)
    elif k=='get':out=s.get(d,**obj())
    elif k=='progress':out=s.progress(d,**obj())
    elif k=='history':out=s.request('history/'+d)
    elif k=='develop':out=s.develop(d,**obj())
    elif k=='raw':out=s.raw(d,a.arg or 'inspect')
    elif k in ('pose','face'):out=s.request('landmarks/'+d+'?kind='+k)
    elif k=='export':out=s.export(d,a.arg or 'tif')
    elif k=='panel':out=s.edit(d,a.base,'ui','智能面板',text=Path(a.file).read_text(encoding='utf-8-sig'),mode=a.arg or 'append')
    elif k=='edit':out=s.edit(d,a.base,**obj())
    elif k=='view':out=s.view(d,**obj())
    elif k=='design':out=s.design(d,a.base,**obj())
    elif k=='tune':out=s.tune(d,a.base,**obj())
    elif k=='field':
        import numpy as np
        out=s.field(np.load(a.file,allow_pickle=False),obj()['rect'])
    elif k=='prepare':out=s.prepare(d,a.base,**obj())
    elif k=='patch':out=s.patch(d,a.base,a.file,**obj())
    elif k=='install':
        if not a.trust_code:ap.error('review local script and pass --trust-code')
        out=s.install(d,a.base,a.file,obj(),Path(a.panel).read_text(encoding='utf-8-sig'))
    if isinstance(out,bytes):
        if not a.out:ap.error('image requires --out PATH')
        with open(a.out,'xb') as fp:fp.write(out)
        print(a.out)
    else:print(json.dumps(out,ensure_ascii=False,indent=2))
if __name__=='__main__':
    try:main()
    except Exception as e:sys.exit(str(e))
