import asyncio
import threading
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


def test_launch_never_blocks_and_fast_results_replay(monkeypatch):
    monkeypatch.delenv('PHOTOCORE_AUTO_UI',raising=False)
    called=threading.Event()
    release=threading.Event()
    launches=[]
    def open_page(url):
        launches.append(url)
        called.set()
        release.wait(timeout=4)
    now=[12.]
    live=Live(7926,opener=open_page,clock=lambda:now[0])
    with live.track(req(False),A,'edit'):pass
    assert not launches
    try:
        with live.track(req(),A,'segment'):
            assert called.wait(1)
            assert not release.is_set()
        with live.track(req(),B,'view'):pass
        assert launches==['http://127.0.0.1:7926/?doc='+A]
        event=watch(live,A).get_nowait()
        assert event['doc']==B and event['focus'] and event['operation']['status']=='done'
    finally:release.set()
    now[0]+=12
    assert watch(live,B).empty()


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
    assert live.pending[0]==B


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
