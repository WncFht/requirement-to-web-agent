"""One local process owns durable run registrations and per-run watcher threads."""

import argparse
import fcntl
import json
import queue
import threading
import time
from pathlib import Path

from wait_run import save
from watch_run import listen, watch

STATE = Path.home() / '.local/state/arcbench-watchers'
DONE = {'completed', 'none', 'handled_in_current_turn'}


def register(state, run_id, out, thread_id):
    if not run_id or any(c not in '0123456789abcdef' for c in run_id):
        raise ValueError('Expected a hexadecimal run ID')
    folder = Path(state) / 'runs'
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f'{run_id}.json'
    record = {'run_id': run_id, 'out': str(Path(out).resolve()), 'thread_id': thread_id}
    with (folder / '.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if path.exists():
            if json.loads(path.read_text()) != record:
                raise ValueError('Run already registered with a different destination or thread')
        else:
            save(path, record)
    return record


def completed(record):
    path = Path(record['out']) / 'completion.json'
    return path.exists() and json.loads(path.read_text()).get('callback_status') in DONE


def run_registered(record):
    from arcbench_mcp.api import ArcBenchClient
    from resume_exploration import resume

    folder = Path(record['out'])
    folder.mkdir(parents=True, exist_ok=True)
    # Same lock as the legacy watcher prevents migration from double-delivering.
    with (folder / 'completion.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if completed(record):
            return
        signals, stop = queue.Queue(maxsize=1), threading.Event()
        client = ArcBenchClient()
        threading.Thread(target=listen, args=(client, record['run_id'], signals, stop),
                         daemon=True).start()
        try:
            watch(client, record['run_id'], folder,
                  lambda: resume(record['run_id'], folder, record['thread_id']), signals=signals)
        finally:
            stop.set()
            client._http.close()


class Manager:
    def __init__(self, state, worker=run_registered, *, now=time.monotonic):
        self.state, self.worker, self.now = Path(state), worker, now
        self.running, self.retry_after = {}, {}

    def scan(self):
        for path in sorted((self.state / 'runs').glob('*.json')):
            try:
                record = json.loads(path.read_text())
                run_id = record['run_id']
                thread = self.running.get(run_id)
                if thread and thread.is_alive():
                    continue
                if completed(record) or self.now() < self.retry_after.get(run_id, 0):
                    continue
                # A crashed worker is retried locally without a rapid remote loop.
                self.retry_after[run_id] = self.now() + 60
                thread = threading.Thread(target=self._run, args=(record,), daemon=True)
                self.running[run_id] = thread
                thread.start()
            except Exception as error:
                print(json.dumps({'event': 'registration_error', 'file': path.name,
                                  'error_type': type(error).__name__}), flush=True)

    def _run(self, record):
        try:
            self.worker(record)
        except Exception as error:
            print(json.dumps({'event': 'watch_worker_failed', 'run': record['run_id'],
                              'error_type': type(error).__name__}), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--state', type=Path, default=STATE)
    args = parser.parse_args()
    args.state.mkdir(parents=True, exist_ok=True)
    with (args.state / 'service.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        manager = Manager(args.state)
        while True:
            manager.scan()  # Local registry only; remote checks remain event/20-minute driven.
            time.sleep(5)


if __name__ == '__main__':
    main()
