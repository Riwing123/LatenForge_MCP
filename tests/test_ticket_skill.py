"""Exercise the skill CLI against a temporary project and a fake Studio."""
import json
import runpy
import shutil
import sys
import uuid
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest


KEY = 'LF-0123456789ABCDEF'
PRIVATE = dict(id=KEY, doc='photo', rev=4, lease='private-test-token')


@pytest.fixture
def cli(tmp_path, monkeypatch, capsys):
    relative = Path('.agents/skills/latent-forge/scripts/ticket.py')
    script = tmp_path / relative
    script.parent.mkdir(parents=True)
    shutil.copyfile(Path(__file__).resolve().parents[1] / relative, script)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, 'path', sys.path.copy())
    monkeypatch.setenv('CODEX_THREAD_ID', str(uuid.uuid4()))
    monkeypatch.setenv('PHOTOCORE_AUTOSTART', '0')
    factory = Mock()
    monkeypatch.setitem(sys.modules, 'photocore', SimpleNamespace(Studio=factory))
    studio = factory.return_value
    studio.next_event.return_value = dict(PRIVATE, head=17, prompt='微调曝光')
    studio.view.return_value = b'preview'
    studio.finish.side_effect = lambda *a, status: dict(PRIVATE, status=status)

    def invoke(action, *args, key=KEY, port=7927):
        monkeypatch.setattr(sys, 'argv', [str(script), action, key, '--port', str(port), *args])
        runpy.run_path(str(script), run_name='__main__')
        out, err = capsys.readouterr()
        assert PRIVATE['lease'] not in out + err
        return json.loads(out)

    return invoke, factory


def test_claim_renew_apply(cli, tmp_path, monkeypatch):
    invoke, factory = cli
    thread = str(uuid.uuid4())
    monkeypatch.setenv('CODEX_THREAD_ID', thread)
    job = invoke('claim')
    factory.assert_called_once_with(7927, thread=thread)
    studio = factory.return_value
    studio.next_event.assert_called_once_with(kind='edit', key=KEY)
    studio.view.assert_called_once_with('photo', head=17, edge=1280, format='jpg')
    preview = Path(job['preview'])
    assert preview.is_relative_to(tmp_path) and preview.read_bytes() == b'preview'
    assert job['prompt'] == '微调曝光' and 'lease' not in job
    with monkeypatch.context() as other:
        other.setenv('CODEX_THREAD_ID', str(uuid.uuid4()))
        with pytest.raises(FileNotFoundError):
            invoke('renew')
    assert invoke('renew')['status'] == 'renew'
    studio.finish.assert_called_once_with(PRIVATE, '', status='renew')
    operation = {'op': 'edit', 'patch': {'tone': {'ev': .2}}}
    Path('edit.json').write_text(json.dumps(operation), encoding='utf8')
    studio.apply_event.return_value = dict(PRIVATE, rev=5, head=18)
    result = invoke('apply', '--operation', 'edit.json', '--receipt', '完成')
    studio.apply_event.assert_called_once_with(PRIVATE, operation, '完成')
    assert result == dict(status='done', rev=5, head=18)
    assert not list(preview.parent.iterdir())


def test_empty_claim_stops(cli):
    invoke, factory = cli
    studio = factory.return_value
    studio.next_event.return_value = None
    assert invoke('claim') is None
    studio.next_event.assert_called_once_with(kind='edit', key=KEY)
    studio.view.assert_not_called()
    studio.finish.assert_not_called()
    studio.apply_event.assert_not_called()


def test_failure_receipt_and_cleanup(cli):
    invoke, factory = cli
    preview = Path(invoke('claim')['preview'])
    assert invoke('fail', '--receipt', '无法处理') == {'status': 'failed'}
    factory.return_value.finish.assert_called_once_with(PRIVATE, '无法处理', status='failed')
    assert not list(preview.parent.iterdir())


def test_preview_failure_closes_ticket(cli, tmp_path):
    invoke, factory = cli
    studio = factory.return_value
    studio.view.side_effect = OSError('preview failed')
    with pytest.raises(OSError):
        invoke('claim')
    studio.finish.assert_called_once_with(studio.next_event.return_value, '无法准备原版本预览', status='failed')
    assert not list(tmp_path.rglob('*.json'))


@pytest.mark.parametrize('key,port', [('../invalid', 7926), ('short', 7926), (KEY, 0), (KEY, 65536)])
def test_reject_invalid_notification_before_connecting(cli, key, port):
    invoke, factory = cli
    with pytest.raises(ValueError):
        invoke('claim', key=key, port=port)
    factory.assert_not_called()
