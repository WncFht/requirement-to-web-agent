import json
import queue
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import watch_run


def test_event_and_watchdog_checks_without_repeated_remote_polling(tmp_path, monkeypatch):
    clock = [0]
    checks = []

    class Signals:
        sent = False

        def get(self, timeout):
            if not self.sent and clock[0] + timeout >= 100:
                self.sent = True
                clock[0] = 100
                return 'lifecycle-event'
            clock[0] += timeout
            raise queue.Empty

    def tick(*args, **kwargs):
        checks.append((clock[0], kwargs['trigger']))
        return len(checks) == 3

    monkeypatch.setattr(watch_run, 'tick', tick)
    watch_run.watch(None, 'test', tmp_path, [], signals=Signals(), now=lambda: clock[0])
    assert checks == [(0, '20-minute-watchdog'), (100, 'lifecycle-event'),
                      (1200, '20-minute-watchdog')]


def test_log_and_replay_events_do_not_trigger_status_queries():
    def event(reason, submission):
        return {'event': 'submission-update', 'data': json.dumps({
            'reason': reason, 'refresh': {'submission': submission},
        })}

    assert not watch_run.lifecycle_event(event('replay_snapshot', True))
    assert not watch_run.lifecycle_event(event('runner_events', False))
    assert not watch_run.lifecycle_event(event('steps_updated', True))
    assert watch_run.lifecycle_event(event('run_completed', True))


def test_completion_callback_is_invoked_once(tmp_path):
    from check_every_20m import tick
    from unittest.mock import Mock

    client = Mock()
    client.call.return_value = {'status': 'PASSED', 'passed_count': 59}
    output = tmp_path / 'woke-up'
    command = [sys.executable, '-c',
               f'from pathlib import Path; Path({str(output)!r}).write_text("resumed")']
    assert tick(client, 'test', tmp_path, command, trigger='lifecycle-event')
    assert output.read_text() == 'resumed'
    output.write_text('already handled')
    assert tick(client, 'test', tmp_path, command)
    assert output.read_text() == 'already handled'
    assert client.call.call_count == 1


def test_failed_callback_is_retried_from_receipt_without_refetch_or_losing_completion(tmp_path):
    from check_every_20m import tick
    from unittest.mock import Mock

    client = Mock()
    client.call.return_value = {'status': 'PASSED'}
    flag = tmp_path / 'attempt'
    callback = [sys.executable, '-c',
                f'from pathlib import Path; p=Path({str(flag)!r}); failed=not p.exists(); '
                'p.write_text("attempted"); raise SystemExit(1 if failed else 0)']
    assert not tick(client, 'test', tmp_path, callback)
    assert json.loads((tmp_path / 'completion.json').read_text())['callback_status'] == 'failed'
    assert tick(client, 'test', tmp_path, callback)
    assert json.loads((tmp_path / 'completion.json').read_text())['callback_status'] == 'completed'
    assert client.call.call_count == 1


def test_repeated_events_do_not_postpone_twenty_minute_watchdog(tmp_path, monkeypatch):
    clock = [0]
    checks = []

    class Signals:
        def get(self, timeout):
            if clock[0] + min(timeout, 10) < 1200:
                clock[0] += min(timeout, 10)
                return 'lifecycle-event'
            clock[0] += timeout
            raise queue.Empty

    def tick(*args, **kwargs):
        checks.append((clock[0], kwargs['trigger']))
        return clock[0] >= 1200

    monkeypatch.setattr(watch_run, 'tick', tick)
    watch_run.watch(None, 'test', tmp_path, [], signals=Signals(), now=lambda: clock[0])
    assert checks[-1] == (1200, '20-minute-watchdog')
