"""Listen for ARC-Bench completion events, then invoke one local callback.

Uses the installed arcbench_mcp client and its existing site session. There is
no timer-based run/log polling, model API request, submission, or cancellation.
"""

import argparse
import fcntl
import json
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path

import httpx

TERMINAL = {'PASSED', 'FAILED', 'CANCELLED', 'CANCELED', 'ERROR', 'COMPLETED'}


def sse_events(lines):
    """Parse SSE frames, including multiline data; ignore heartbeat comments."""
    event = {}
    data = []
    for line in lines:
        if not line:
            if data:
                yield {**event, 'data': '\n'.join(data)}
            event, data = {}, []
        elif not line.startswith(':'):
            name, _, value = line.partition(':')
            value = value.removeprefix(' ')
            if name == 'data':
                data.append(value)
            elif name in {'event', 'id'}:
                event[name] = value


def needs_status(event):
    return event.get('event') == 'submission-update' and bool(
        json.loads(event['data']).get('refresh', {}).get('submission')
    )


def finished(run):
    return bool(run.get('finished_at')) or run.get('status') in TERMINAL


def save(path, data):
    temp = path.with_suffix(path.suffix + '.tmp')
    temp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n')
    temp.replace(path)


def wait(client, run_id, folder, callback=(), *, stream=None, pause=time.sleep):
    """Resume an event cursor; never fetch status for log-only events."""
    folder.mkdir(parents=True, exist_ok=True)
    lock = (folder / 'completion.lock').open('a')
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    receipt = folder / 'completion.json'
    if receipt.exists():
        return json.loads(receipt.read_text())
    cursor_file = folder / 'event-cursor.json'
    cursor = json.loads(cursor_file.read_text()) if cursor_file.exists() else {'version': 0}
    reconnects, status_reads = 0, 0
    connect = stream or client._http.stream
    try:
        while True:
            try:
                with connect(
                    'GET', f'/runs/{run_id}/events',
                    params={'since_version': cursor['version']},
                    headers={'Accept': 'text/event-stream'},
                    timeout=httpx.Timeout(90, connect=15),
                ) as response:
                    response.raise_for_status()
                    if not response.headers.get('content-type', '').startswith('text/event-stream'):
                        raise ValueError('Expected an SSE event stream')
                    for event in sse_events(response.iter_lines()):
                        if event.get('event') != 'submission-update':
                            continue
                        payload = json.loads(event['data'])
                        version = int(payload.get('version', 0))
                        if version <= cursor['version']:
                            continue
                        # Save only after any required status read succeeds; a
                        # transient GET failure must not lose a terminal event.
                        # Trace replay snapshots also request a UI refresh, but
                        # they are not lifecycle transitions. Read the initial
                        # snapshot once so an already completed run is caught.
                        check_state = needs_status(event) and (
                            payload.get('reason') != 'replay_snapshot' or status_reads == 0
                        )
                        with (folder / 'completion-events.jsonl').open('a') as log:
                            log.write(json.dumps({'version': version, 'reason': payload.get('reason'),
                                                  'read_state': check_state}) + '\n')
                        if check_state:
                            run = client.call('run', {'id': run_id, 'include_tests': True})
                            status_reads += 1
                            save(folder / 'run.json', run)
                            print(json.dumps({'event': 'run_state_changed', 'run_id': run_id,
                                              'status': run['status'], 'status_reads': status_reads}), flush=True)
                            if finished(run):
                                result = {'run_id': run_id, 'status': run['status'],
                                          'completed_at': datetime.now(timezone.utc).isoformat(),
                                          'event_version': version, 'status_reads': status_reads,
                                          'reconnects': reconnects,
                                          'callback': list(callback),
                                          'callback_status': 'starting' if callback else 'none'}
                                # A durable receipt prevents another listener
                                # from repeating a callback after a crash.
                                save(receipt, result)
                                if callback:
                                    with (folder / 'completion-callback.log').open('ab') as log:
                                        code = subprocess.run(callback, stdout=log, stderr=subprocess.STDOUT).returncode
                                    result.update(callback_exit_code=code,
                                                  callback_status='completed' if code == 0 else 'failed')
                                    save(receipt, result)
                                return result
                        cursor['version'] = version
                        save(cursor_file, cursor)
                reconnects += 1
                pause(min(5 * reconnects, 60))
            except httpx.HTTPStatusError as error:
                # Authorization and missing endpoints need repair, not retries.
                if error.response.status_code < 500:
                    raise
                reconnects += 1
                pause(min(5 * reconnects, 60))
            except httpx.TransportError:
                reconnects += 1
                print(json.dumps({'event': 'stream_reconnecting', 'attempt': reconnects}), flush=True)
                pause(min(5 * reconnects, 60))
    finally:
        lock.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run', required=True)
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--on-complete', nargs=argparse.REMAINDER, default=[])
    args = parser.parse_args()
    from arcbench_mcp.api import ArcBenchClient
    result = wait(ArcBenchClient(), args.run, args.out, args.on_complete)
    print(json.dumps(result, ensure_ascii=False), flush=True)
    return 1 if result.get('callback_status') == 'failed' else 0


if __name__ == '__main__':
    raise SystemExit(main())
