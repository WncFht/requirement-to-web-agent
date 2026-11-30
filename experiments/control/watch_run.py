"""Completion events with a 20-minute status watchdog and one completion callback."""

import argparse
import fcntl
import json
import queue
import threading
import time
from pathlib import Path

import httpx

from check_every_20m import INTERVAL, tick
from wait_run import sse_events


def lifecycle_event(frame):
    if frame.get('event') != 'submission-update':
        return False
    data = json.loads(frame['data'])
    return bool(data.get('refresh', {}).get('submission')) and data.get('reason') != 'replay_snapshot'


def listen(client, run_id, signals, stop):
    version = 0
    while not stop.is_set():
        try:
            with client._http.stream(
                'GET', f'/runs/{run_id}/events', params={'since_version': version},
                headers={'Accept': 'text/event-stream'}, timeout=httpx.Timeout(90, connect=15),
            ) as response:
                response.raise_for_status()
                for event in sse_events(response.iter_lines()):
                    if stop.is_set():
                        return
                    if event.get('event') != 'submission-update':
                        continue
                    data = json.loads(event['data'])
                    version = max(version, int(data.get('version', 0)))
                    if lifecycle_event(event):
                        try:
                            signals.put_nowait('lifecycle-event')
                        except queue.Full:
                            pass
        except Exception as error:
            # The watchdog remains active even if SSE is unsupported or broken.
            print(json.dumps({'event': 'event_stream_disconnected',
                              'error_type': type(error).__name__}), flush=True)
        stop.wait(60)


def watch(client, run_id, folder, callback, *, signals, now=time.monotonic):
    """Initial check, event-driven checks, and a watchdog independent of SSE."""
    deadline = now()
    while True:
        if now() >= deadline:
            trigger = '20-minute-watchdog'
        else:
            try:
                trigger = signals.get(timeout=min(60, max(0, deadline - now())))
            except queue.Empty:
                continue
        try:
            print(json.dumps({'event': 'completion_hook', 'trigger': trigger}), flush=True)
            # Anchor to invocation time so request latency does not add to the
            # maximum interval between watchdog hooks.
            deadline = now() + INTERVAL
            if tick(client, run_id, folder, callback, trigger=trigger):
                return
        except Exception as error:
            print(json.dumps({'event': 'check_failed', 'error_type': type(error).__name__}), flush=True)
            if (folder / 'completion.json').exists():
                raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run', required=True)
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--on-complete', nargs=argparse.REMAINDER, default=[])
    args = parser.parse_args()
    from arcbench_mcp.api import ArcBenchClient
    args.out.mkdir(parents=True, exist_ok=True)
    with (args.out / 'completion.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        signals, stop = queue.Queue(maxsize=1), threading.Event()
        client = ArcBenchClient()
        # Use one process/lock for both paths, preventing duplicate analysis.
        threading.Thread(target=listen, args=(client, args.run, signals, stop), daemon=True).start()
        try:
            watch(client, args.run, args.out, args.on_complete, signals=signals)
        finally:
            stop.set()


if __name__ == '__main__':
    main()
