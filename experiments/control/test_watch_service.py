import json
import sys
import threading
from pathlib import Path
from unittest.mock import Mock

import pytest

sys.path.insert(0, str(Path(__file__).parent))
from check_every_20m import tick
from watch_service import Manager, register


def test_registration_is_idempotent_and_rejects_destination_changes(tmp_path):
    register(tmp_path, 'abc1', tmp_path / 'out', 'thread')
    register(tmp_path, 'abc1', tmp_path / 'out', 'thread')
    assert len(list((tmp_path / 'runs').glob('*.json'))) == 1
    with pytest.raises(ValueError):
        register(tmp_path, 'abc1', tmp_path / 'other', 'thread')


def test_one_manager_runs_multiple_registrations_without_duplicate_workers(tmp_path):
    release = threading.Event()
    started = [threading.Event(), threading.Event()]
    def worker(record):
        started[int(record['run_id'][-1])].set()
        assert release.wait(5)
    for i in range(2):
        register(tmp_path, f'abc{i}', tmp_path / str(i), 'thread')
    manager = Manager(tmp_path, worker)
    manager.scan()
    try:
        assert all(event.wait(5) for event in started)
        original = dict(manager.running)
        manager.scan()
        assert manager.running == original
    finally:
        release.set()
        for thread in manager.running.values():
            thread.join(5)


def test_restart_skips_delivered_callbacks_but_resumes_failed_ones(tmp_path):
    folder = tmp_path / 'out'
    folder.mkdir()
    register(tmp_path, 'abc', folder, 'thread')
    receipt = folder / 'completion.json'
    receipt.write_text(json.dumps({'callback_status': 'completed'}))
    called = threading.Event()
    manager = Manager(tmp_path, lambda record: called.set())
    manager.scan()
    assert not manager.running
    receipt.write_text(json.dumps({'callback_status': 'failed'}))
    manager.scan()
    assert called.wait(5)
    manager.running['abc'].join(5)


def test_in_process_callback_retries_without_refetch_or_subprocess(tmp_path, monkeypatch):
    import check_every_20m
    monkeypatch.setattr(check_every_20m.subprocess, 'run',
                        lambda *a, **k: pytest.fail('No callback child process expected'))
    client = Mock()
    client.call.return_value = {'status': 'PASSED'}
    attempts = []
    def callback():
        attempts.append(1)
        if len(attempts) == 1:
            raise RuntimeError('Temporary collection failure')
    with pytest.raises(RuntimeError):
        tick(client, 'abc', tmp_path, callback)
    assert json.loads((tmp_path / 'completion.json').read_text())['callback_status'] == 'failed'
    assert tick(client, 'abc', tmp_path, callback)
    assert tick(client, 'abc', tmp_path, callback)
    assert len(attempts) == 2 and client.call.call_count == 1


def test_install_reuses_loaded_service_and_never_boots_it_out(tmp_path, monkeypatch):
    import install_watcher
    import plistlib
    monkeypatch.setattr(install_watcher, 'STATE', tmp_path / 'state')
    monkeypatch.setattr(install_watcher.Path, 'home', lambda: tmp_path)
    calls = []
    loaded = [False]
    def command(args, **kwargs):
        calls.append(args)
        if args[1] == 'print':
            return Mock(returncode=0 if loaded[0] else 1)
        if args[1] == 'bootstrap':
            loaded[0] = True
        return Mock(returncode=0)
    monkeypatch.setattr(install_watcher.subprocess, 'run', command)
    first = install_watcher.install('abc', tmp_path / 'one', 'thread')
    second = install_watcher.install('def', tmp_path / 'two', 'thread')
    assert first['label'] == second['label']
    assert sum(c[1] == 'bootstrap' for c in calls) == 1
    assert all(c[1] != 'bootout' for c in calls)
    assert len(list((tmp_path / 'state/runs').glob('*.json'))) == 2
    config = plistlib.loads(Path(first['plist']).read_bytes())
    assert config['KeepAlive'] is True
    assert 'watch_service.py' in config['ProgramArguments'][1]
