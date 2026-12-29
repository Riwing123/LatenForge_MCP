"""Transient studio presence and activity. Only the server event loop touches this state."""
import asyncio
import logging
import os
import re
import secrets
import threading
import time
import webbrowser
from collections import OrderedDict
from contextlib import contextmanager
from dataclasses import dataclass,field
from typing import Literal

from pydantic import BaseModel,ConfigDict,Field,model_validator

log=logging.getLogger('uvicorn.error')
DOC=re.compile('[a-f0-9]{20}')


@contextmanager
def optional_update():
    # The observer must never abort an edit, mask its error or make a
    # successful commit appear to have failed. Keep the edit outside this block.
    try:yield
    except Exception:log.warning('Studio activity update skipped',exc_info=True)


class Progress(BaseModel):
    model_config=ConfigDict(extra='forbid',str_strip_whitespace=True,strict=True)
    title:str=Field(min_length=1,max_length=100)
    status:Literal['running','done','failed','cancelled']='running'
    completed:int|None=Field(None,ge=0)
    total:int|None=Field(None,gt=0,le=1000000)

    @model_validator(mode='after')
    def counts(self):
        if (self.completed is None)!=(self.total is None) or (self.total and self.completed>self.total):
            raise ValueError('Provide completed and total together, with 0 <= completed <= total')
        if self.status=='done' and self.completed!=self.total:
            raise ValueError('A finished task must have completed all steps')
        return self


@dataclass
class Viewer:
    queue:asyncio.Queue=field(default_factory=lambda:asyncio.Queue(maxsize=64))
    connected:float=0
    doc:str=''
    follow:bool=False
    visible:bool=False
    watched:float=0

    def send(self,event):
        # A stalled tab must never back up a render or a commit. Force a fresh
        # snapshot on reconnect instead of silently losing revision events.
        if self.queue.full():
            while not self.queue.empty():self.queue.get_nowait()
            self.queue.put_nowait(None)
        else:self.queue.put_nowait(event)


class Live:
    def __init__(self,port,*,opener=None,clock=time.monotonic):
        self.url=f'http://127.0.0.1:{port}/'
        self.opener=opener or webbrowser.open
        self.clock=clock
        self.enabled=os.getenv('PHOTOCORE_AUTO_UI','1')!='0'
        self.launch=port==7926 or opener is not None
        self.clients={}
        self.latest=OrderedDict()
        self.frames=OrderedDict()
        self.pending=None
        self.next_launch=0
        self.launch_timer=None
        self.seq=0

    def attach(self,ws):
        client=self.clients[ws]=Viewer(connected=self.clock())
        return client

    def detach(self,ws):
        self.clients.pop(ws,None)
        if not self.clients:self.next_launch=0

    def watch(self,client,msg):
        if not isinstance(msg,dict) or msg.get('event')!='watch':return
        doc=msg.get('doc','')
        if not isinstance(doc,str) or (doc and not DOC.fullmatch(doc)):return
        changed=not client.watched or doc!=client.doc or client.follow!=msg.get('follow')
        client.doc=doc
        client.visible=msg.get('visible') is True
        client.follow=msg.get('follow') is True
        client.watched=self.clock()
        if self.pending:
            target,until=self.pending
            self.pending=None
            if self.launch_timer:
                self.launch_timer.cancel()
                self.launch_timer=None
            event=self._snapshot(target)
            if client.follow and until>self.clock() and target and target!=doc:
                client.send(dict(event or {'event':'activity','doc':target},focus=True))
                return
        if changed:
            for target in ([doc,''] if doc else ['']):
                event=self._snapshot(target)
                if event:client.send(event)

    def _open(self,doc):
        def launch():
            try:self.opener(self.url+('?doc='+doc if doc else ''))
            except Exception:log.warning('Could not open the studio browser',exc_info=True)
        try:threading.Thread(target=launch,daemon=True,name='studio-browser').start()
        except RuntimeError:log.warning('Could not start browser thread')

    def _launch_pending(self):
        self.launch_timer=None
        if self.pending and self.clock()>=self.next_launch:
            self.next_launch=self.clock()+15
            self._open(self.pending[0])

    def _snapshot(self,doc):
        slot=self.latest.get(doc,{})
        event=dict(event='activity',doc=doc)
        for key in ('operation','stage'):
            if key not in slot:continue
            item,expires=slot[key]
            ttl=int((expires-self.clock())*1000)
            if ttl>0:
                event[key]=dict(item,ttl=ttl)
                preview=item.get('preview')
                if preview and preview['token'] not in self.frames:event[key].pop('preview')
        return event if len(event)>2 else None

    def _publish(self,doc,key,item,lifetime,focus):
        if doc not in self.latest and len(self.latest)>=48:
            self.latest.popitem(last=False)
        slot=self.latest.setdefault(doc,{})
        other='operation' if key=='stage' else 'stage'
        if other in slot and slot[other][0]['status']!='running':slot.pop(other)
        slot[key]=(item,self.clock()+lifetime)
        self.latest.move_to_end(doc)
        event=self._snapshot(doc)
        if not event:return
        clients=list(self.clients.values())
        target=None
        if focus:
            ready=[v for v in clients if v.watched]
            if not ready:
                self.pending=(doc,self.clock()+30)
                # Give connecting clients time to subscribe. Legacy pages that
                # never send a watch event cannot display a live task.
                connecting=any(self.clock()-v.connected<2 for v in clients)
                if self.launch and not self.launch_timer and self.clock()>=self.next_launch:
                    if connecting:
                        self.launch_timer=asyncio.get_running_loop().call_later(2,self._launch_pending)
                    else:self._launch_pending()
            elif doc and not any(v.doc==doc for v in ready):
                target=max((v for v in ready if v.follow),key=lambda v:(v.visible,v.watched),default=None)
        for client in clients:
            if client is target:client.send(dict(event,focus=True))
            elif not doc or client.doc==doc:client.send(event)

    def report(self,doc,stage):
        self._publish(doc,'stage',stage.model_dump(exclude_none=True),
                      600 if stage.status=='running' else 8,True)

    def _frame(self,doc,result):
        # Reuse what the agent just rendered. No second render, file I/O,
        # untrusted edit payload, or base64 data over the event socket.
        data,media,head,rev,rect=result
        if len(data)>4*1024**2:return None
        token=secrets.token_hex(12)
        if len(self.frames)>=4:self.frames.popitem(last=False)
        self.frames[token]=(doc,data,media)
        asyncio.get_running_loop().call_later(25,self.frames.pop,token,None)
        return dict(token=token,head=head,rev=rev,rect=rect)

    @contextmanager
    def track(self,request,doc,action,title=''):
        state=request.state
        if not state.live or (doc and not DOC.fullmatch(doc)):
            yield
            return
        self.seq+=1
        op=dict(seq=self.seq,action=str(action)[:32],title=str(title or '')[:100],status='running')
        with optional_update():
            self._publish(doc,'operation',op,600,True)
        try:
            yield
        except BaseException as exc:
            op['status']='cancelled' if isinstance(exc,asyncio.CancelledError) else 'failed'
            raise
        else:op['status']='done'
        finally:
            with optional_update():
                current=self.latest.get(doc,{}).get('operation')
                if current and current[0]['seq']==op['seq']:
                    preview=getattr(state,'frame',None)
                    if preview and op['status']=='done':
                        op['preview']=self._frame(doc,preview)
                    self._publish(doc,'operation',op,20 if op.get('preview') else 7,False)
                    imported=getattr(state,'imported',None)
                    if imported and op['status']=='done':
                        self.latest.pop('',None)
                        recent=self.latest.get(imported,{}).get('operation')
                        if not recent or recent[0]['seq']<op['seq']:
                            self._publish(imported,'operation',op,7,True)
