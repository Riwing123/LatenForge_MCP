"""Codex routing tests never contact a real conversation."""
import subprocess
import uuid
from types import SimpleNamespace
import pytest


@pytest.mark.parametrize('exitcode,warning,expected',[
    (0,'','queued'),
    (0,'Warning: failed to resume thread','queued'),
    (0,'start a local daemon or specify a server with --remote','queued'),
    (1,'queue not supported','failed'),
    (1,'login required','failed'),
    (None,'','unknown'),
])
def test_only_targeted_conversation(monkeypatch,exitcode,warning,expected,caplog):
    from app import dispatch
    key=uuid.uuid4().hex
    target=str(uuid.uuid4())
    monkeypatch.setenv('CODEX_THREAD_ID',str(uuid.uuid4()))
    monkeypatch.setenv('CODEX_SESSION_ID',str(uuid.uuid4()))
    calls=[]
    def run(args,**kw):
        calls.append(args[1])
        assert kw['env']['PHOTOCORE_PORT']=='7927' and 'CODEX_THREAD_ID' not in kw['env']
        assert kw['stdin']==subprocess.DEVNULL
        assert 'CODEX_SESSION_ID' not in kw['env']
        assert args[:5]==['codex','queue','--thread',target,'--message']
        assert args[6:]==['--resume']
        message=args[5]
        assert message==f'$latent-forge 领取并执行修图 #{key}（端口 7927）'
        if exitcode is None:raise subprocess.TimeoutExpired(args,kw['timeout'])
        return SimpleNamespace(returncode=exitcode,stderr=warning)
    monkeypatch.setattr(dispatch,'codex',lambda:'codex')
    monkeypatch.setattr(dispatch.subprocess,'run',run)
    assert dispatch.deliver(key,target,7927)==expected
    assert calls==['queue']
    assert target not in caplog.text and 'pc_next_event' not in caplog.text
    with pytest.raises(ValueError):dispatch.deliver(key,'not-a-uuid',7927)
    with pytest.raises(ValueError):dispatch.deliver('untrusted text',target,7927)


@pytest.mark.parametrize('key',['LF-G032KQQ7RYJAFPNV',str(uuid.uuid4()),'a'*64])
def test_compact_notification(key):
    from app.dispatch import instruction
    message=instruction(key,7926)
    assert message.splitlines()==[f'$latent-forge 领取并执行修图 #{key}']
    assert message.count(key)==1 and len(message)<90


@pytest.mark.parametrize('key,port',[('short',7926),('A'*65,7926),('Bad-Key!9',7926),
    ('ABCDEFGH\nextra',7926),('12345678',0),('12345678',65536),('12345678','7926\nextra')])
def test_reject_invalid_notification(key,port):
    from app.dispatch import instruction
    with pytest.raises(ValueError):instruction(key,port)


def test_sdk_does_not_replay_a_claim_after_a_read_timeout(monkeypatch, tmp_path):
    from unittest.mock import Mock
    import photocore
    monkeypatch.setattr(photocore,'ROOT',tmp_path)
    (tmp_path/'.runtime').mkdir()
    (tmp_path/'.runtime/agent-7926.key').write_text('test')
    client=Mock()
    connection=Mock(return_value=client)
    monkeypatch.setattr(photocore.http.client,'HTTPConnection',connection)
    client.getresponse.side_effect=TimeoutError()
    with pytest.raises(TimeoutError):
        photocore.Studio(7926).next_event(key='LF-1VK38Q9A2G4STB7M')
    connection.assert_called_once_with('127.0.0.1',7926,timeout=3)
    client.sock.settimeout.assert_called_once_with(300)
    client.request.assert_called_once()
    client.close.assert_called_once()
