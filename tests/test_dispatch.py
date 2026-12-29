"""Codex routing tests never contact a real conversation."""
import subprocess
import uuid
from types import SimpleNamespace
import pytest


@pytest.mark.parametrize('daemon,exitcode,warning,expected,commands',[
    (True,0,'','queued',['app-server','queue']),
    (True,0,'Warning: failed to resume thread','wake_failed',['app-server','queue']),
    (True,1,'queue not supported','failed',['app-server','queue']),
    (False,0,'','finished',['app-server','exec']),
    (False,1,'thread writer lock held by another process','queued',['app-server','exec','queue']),
    (False,1,'login required','failed',['app-server','exec']),
])
def test_only_targeted_conversation(monkeypatch,daemon,exitcode,warning,expected,commands):
    from app import dispatch
    key=uuid.uuid4().hex
    target=str(uuid.uuid4())
    calls=[]
    def run(args,**kw):
        calls.append(args[1])
        assert kw['env']['PHOTOCORE_PORT']=='7927' and 'CODEX_THREAD_ID' not in kw['env']
        assert kw['stdin']==subprocess.DEVNULL
        if args[1]=='app-server':return SimpleNamespace(returncode=0 if daemon else 1)
        if args[1]=='queue':
            assert args[args.index('--thread')+1]==target
            assert ('--resume' in args)==daemon
            message=args[args.index('--message')+1]
            if not daemon:return SimpleNamespace(returncode=0,stderr='')
        else:
            assert args[1:3]==['exec','resume'] and args[-2]==target
            message=args[-1]
        assert key in message and 'pc_next_event' in message and 'pc_apply_event' in message
        assert all(term in message for term in ('portrait','side','direction','value','绝对值','画面左侧','右侧'))
        return SimpleNamespace(returncode=exitcode,stderr=warning)
    monkeypatch.setattr(dispatch,'codex',lambda:'codex')
    monkeypatch.setattr(dispatch.subprocess,'run',run)
    assert dispatch.deliver(key,target,7927)==expected
    assert calls==commands
    with pytest.raises(ValueError):dispatch.deliver(key,'not-a-uuid',7927)
    with pytest.raises(ValueError):dispatch.deliver('untrusted text',target,7927)
