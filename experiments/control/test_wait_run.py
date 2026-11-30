import importlib.util
import json
import sys
from pathlib import Path

import httpx

spec = importlib.util.spec_from_file_location('completion_wait', Path(__file__).with_name('wait_run.py'))
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


def frame(version, submission=True):
    return ('event: submission-update\ndata: ' + json.dumps({
        'version': version, 'refresh': {'submission': submission},
    }) + '\n\n').splitlines()


class Response:
    headers = {'content-type': 'text/event-stream'}

    def __init__(self, lines):
        self.lines = lines

    def __enter__(self):
        return self

    def __exit__(self, *args):
        pass

    def raise_for_status(self):
        pass

    def iter_lines(self):
        yield from self.lines


class Client:
    def __init__(self, runs):
        self.runs = iter(runs)
        self.reads = 0

    def call(self, resource, params):
        assert resource == 'run'
        self.reads += 1
        result = next(self.runs)
        if isinstance(result, Exception):
            raise result
        return result


def test_ignore_heartbeats_and_log_updates_and_run_callback_only_after_completion(tmp_path):
    lines = [': heartbeat', ''] + frame(1, False) + frame(2) + frame(3, False) + frame(4)
    client = Client([{'status': 'RUNNING'}, {'status': 'PASSED', 'passed_count': 60}])
    target = tmp_path / 'callback'
    callback = [sys.executable, '-c', f'from pathlib import Path; Path({str(target)!r}).write_text("once")']
    result = module.wait(client, 'test', tmp_path, callback,
                         stream=lambda *args, **kwargs: Response(lines))
    assert client.reads == 2
    assert result['status_reads'] == 2
    assert target.read_text() == 'once'
    target.write_text('do not overwrite')
    module.wait(client, 'test', tmp_path, callback)
    assert target.read_text() == 'do not overwrite'
    assert client.reads == 2


def test_reconnect_resumes_cursor_and_does_not_repeat_old_events(tmp_path):
    client = Client([{'status': 'RUNNING'}, {'status': 'FAILED'}])
    streams = iter([frame(1), frame(1) + frame(2, False) + frame(3)])
    versions = []

    def connect(*args, **kwargs):
        versions.append(kwargs['params']['since_version'])
        return Response(next(streams))

    result = module.wait(client, 'test', tmp_path, stream=connect, pause=lambda unused: None)
    assert versions == [0, 1]
    assert client.reads == 2
    assert result['reconnects'] == 1


def test_failed_status_fetch_does_not_advance_cursor_past_terminal_event(tmp_path):
    client = Client([httpx.ReadTimeout('temporary'), {'status': 'PASSED'}])
    cursors = []

    def connect(*args, **kwargs):
        cursors.append(kwargs['params']['since_version'])
        return Response(frame(1))

    module.wait(client, 'test', tmp_path, stream=connect, pause=lambda unused: None)
    assert cursors == [0, 0]
    assert client.reads == 2


def test_callback_failure_is_recorded_without_automatic_retry(tmp_path):
    client = Client([{'status': 'FAILED'}])
    result = module.wait(client, 'test', tmp_path, [sys.executable, '-c', 'raise SystemExit(7)'],
                         stream=lambda *args, **kwargs: Response(frame(1)))
    assert result['callback_status'] == 'failed'
    assert result['callback_exit_code'] == 7
    assert module.wait(client, 'test', tmp_path) == result


def test_multiline_data_and_heartbeat_frames():
    events = list(module.sse_events([': connected', '', 'event: test', 'data: first',
                                    'data: second', 'id: 4', '']))
    assert events == [{'event': 'test', 'id': '4', 'data': 'first\nsecond'}]


def test_replay_snapshots_do_not_cause_repeated_status_reads(tmp_path):
    def snapshot(version):
        lines = frame(version)
        lines[1] = lines[1].replace('"version":', '"reason": "replay_snapshot", "version":')
        return lines

    client = Client([{'status': 'RUNNING'}, {'status': 'PASSED'}])
    lines = snapshot(1) + snapshot(2) + snapshot(3) + frame(4)
    result = module.wait(client, 'test', tmp_path,
                         stream=lambda *args, **kwargs: Response(lines))
    assert client.reads == 2
    assert result['status'] == 'PASSED'
