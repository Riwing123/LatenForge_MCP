import asyncio
import webbrowser
from types import SimpleNamespace
import pytest
from app.live import Live,Progress

A='a'*20
B='b'*20
C='c'*20


def req(enabled=True,**items):
    return SimpleNamespace(state=SimpleNamespace(live=enabled,**items))


def watch(hub,doc,visible=True,follow=True):
    viewer=hub.attach(doc)
    hub.watch(viewer,dict(event='watch',doc=doc,follow=follow,visible=visible))
    return viewer.queue


def test_no_external_browser_and_fast_results_replay(monkeypatch):
    monkeypatch.delenv('PHOTOCORE_AUTO_UI',raising=False)
    launches=[]
    monkeypatch.setattr(webbrowser,'open',launches.append)
    now=[12.]
    live=Live(7926,clock=lambda:now[0])
    with live.track(req(False),A,'edit'):pass
    assert not live.pending
    with live.track(req(),A,'segment'):pass
    with live.track(req(),B,'view'):pass
    event=watch(live,A).get_nowait()
    assert event['doc']==B and event['focus'] and event['operation']['status']=='done'
    live.detach(A)
    now[0]+=20
    live.report(C,Progress(title='next photo'))
    assert watch(live,C).get_nowait()['stage']['title']=='next photo'
    assert not launches
    assert watch(live,B).empty()


def test_panel_arguments_only_for_interactive_agents():
    live=Live(7927)
    doc={'meta':{'id':A,'name':'test.jpg'},'rev':1}
    assert live.with_panel(req(),doc)=={**doc,'codexPanel':{
        'placement':'right','target':{'type':'browser','url':'http://127.0.0.1:7927/?doc='+A}}}
    assert 'codexPanel' not in doc and 'codexPanel' not in doc['meta']
    assert live.with_panel(req(False),doc) is doc
    assert 'codexPanel' not in live.with_panel(req(),{'meta':{'id':A+'&other=1'}})
    assert not live.pending


def test_bound_panel_per_thread_with_independent_follow():
    import uuid
    a,b=str(uuid.uuid4()),str(uuid.uuid4())
    live=Live(7926)
    def url(thread,doc):
        return live.with_panel(req(thread=thread),{'meta':{'id':doc}})['codexPanel']['target']['url']
    def key(thread,doc):return url(thread,doc).split('#pc=')[1]
    assert a not in url(a,A)
    assert key(a,A)==key(a,B)!=key(b,A)
    assert live.panel_thread(key(b,A))==b
    assert not live.panel_thread(b)
    v=live.attach('a')
    w=live.attach('b')
    live.watch(v,dict(event='watch',doc=A,panel=key(a,A),follow=True,visible=True))
    live.watch(w,dict(event='watch',doc=B,panel=key(b,B),follow=True,visible=True))
    with live.track(req(thread=a),C,'view'):pass
    assert v.queue.get_nowait()['focus'] and w.queue.empty()
    live.detach('a')
    with live.track(req(thread=a),B,'view'):pass
    assert w.queue.empty()
    v=live.attach('a2')
    live.watch(v,dict(event='watch',doc=C,panel=key(a,C),follow=True))
    assert v.queue.get_nowait()['doc']==B
    w=live.attach('b2')
    live.watch(w,dict(event='watch',doc=B,panel=key(b,B),follow=True))
    assert w.queue.empty()
    with live.track(req(thread=b),B,'edit'):pass
    assert live._snapshot(B,a)['operation']['action']=='view'
    assert live._snapshot(B,b)['operation']['action']=='edit'

def test_finishing_a_background_edit_keeps_user_focus():
    import uuid
    thread=str(uuid.uuid4())
    live=Live(7926)
    v=live.attach('linked')
    live.watch(v,dict(event='watch',doc=A,panel=live.panel_key(thread),follow=True,visible=True))
    with live.track(req(thread=thread),B,'edit',focus=False):pass
    with live.track(req(),C,'view'):pass
    assert v.queue.empty()
    with live.track(req(thread=thread),A,'edit',focus=False):pass
    assert v.queue.qsize()==2 and not v.queue.get_nowait().get('focus')


def test_launcher_requires_explicit_browser_opt_in(monkeypatch):
    from scripts import launch
    launches=[]
    monkeypatch.setattr(launch,'ensure_studio',lambda:None)
    monkeypatch.setattr(webbrowser,'open',launches.append)
    launch.main([])
    launch.main(['--no-browser'])
    assert not launches
    launch.main(['--browser'])
    assert launches==['http://127.0.0.1:7926/']


def test_no_focus_steal_and_only_one_follower():
    live=Live(7927)
    first=watch(live,A,visible=False)
    second=watch(live,B)
    with live.track(req(),A,'view'):pass
    assert first.qsize()==2 and second.empty()
    with live.track(req(),C,'edit','Test'):pass
    assert first.qsize()==2 and second.qsize()==1
    assert second.get_nowait()['focus']
    for v in live.clients.values():v.follow=False
    live.report(C,Progress(title='step',completed=2,total=3))
    assert first.qsize()==2 and second.empty()


def test_observer_errors_do_not_change_the_operation_result(monkeypatch):
    live=Live(7927)
    def broken(*args):raise RuntimeError('Viewer unavailable')
    commits=[]
    monkeypatch.setattr(live,'_publish',broken)
    with live.track(req(),A,'edit'):commits.append(A)
    assert commits==[A]
    with pytest.raises(ValueError,match='original error'):
        with live.track(req(),A,'edit'):raise ValueError('original error')


def test_slow_import_cannot_steal_focus_from_a_newer_one():
    live=Live(7927)
    with live.track(req(imported=A),'','import'):
        with live.track(req(imported=B),'','import'):pass
    assert live.pending[''][0]==B


def test_import_failure_and_stage_lifecycle():
    live=Live(7927)
    with live.track(req(imported=A),'','import'):pass
    assert live._snapshot(A)['operation']['action']=='import'
    assert live._snapshot('') is None
    live.report(A,Progress(title='test',completed=0,total=2))
    with pytest.raises(ValueError):
        with live.track(req(),A,'edit'):raise ValueError('private details')
    event=live._snapshot(A)
    assert event['operation']['status']=='failed' and 'private' not in str(event)
    assert event['stage']['total']==2
    live.report(A,Progress(title='finished',status='done',completed=2,total=2))
    assert 'operation' not in live._snapshot(A)
    with live.track(req(),A,'view'):pass
    assert 'stage' not in live._snapshot(A)


def test_older_completion_does_not_replace_newer_result():
    live=Live(7927)
    with live.track(req(),A,'view'):
        with live.track(req(),A,'develop'):pass
    assert live._snapshot(A)['operation']['action']=='develop'
    assert live._snapshot(A)['operation']['status']=='done'


def test_preview_data_is_bounded_and_not_sent_over_socket():
    async def check():
        live=Live(7927)
        for i in range(6):
            with live.track(req(frame=(b'trial','image/png',i,i,None)),A,'view'):pass
        assert len(live.frames)==4
        event=live._snapshot(A)
        frame=event['operation']['preview']
        assert frame['head']==5 and live.frames[frame['token']][1]==b'trial'
        assert 'trial' not in str(event)
        with live.track(req(frame=(bytes(4*1024**2+1),'image/png',6,6,None)),A,'view'):pass
        assert not live._snapshot(A)['operation'].get('preview')
    asyncio.run(check())


def test_slow_tab_has_bounded_queue():
    live=Live(7927)
    stalled=watch(live,A)
    for _ in range(100):
        with live.track(req(),A,'view'):pass
    assert stalled.qsize()<=stalled.maxsize
    assert stalled.get_nowait() is None


@pytest.mark.parametrize('args',[
    {'completed':2},{'total':3},{'total':2,'completed':3},{'completed':0,'total':1,'status':'done'},
    {'total':0,'completed':0},{'status':'invalid'},{'completed':True,'total':2}])
def test_no_invented_progress(args):
    with pytest.raises(ValueError):Progress(title='stage',**args)


def test_launcher_rejects_a_previous_studio_without_starting_a_second_server(monkeypatch):
    import json
    from unittest.mock import Mock
    from scripts import launch
    import pytest
    connection=Mock()
    monkeypatch.setattr(launch.http.client,'HTTPConnection',lambda *a,**kw:connection)
    response=connection.getresponse.return_value
    response.read.return_value=json.dumps({'service':'PhotoCore','version':'0.2'}).encode()
    with pytest.raises(RuntimeError,match='previous studio'):launch.ready()
    connection.close.assert_called_once()
    response.read.return_value=json.dumps({'service':'PhotoCore','engine':'RawTherapee'}).encode()
    assert launch.ready()
