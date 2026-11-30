"""Check run status once every 20 minutes; resume exploration after completion."""

import argparse
import fcntl
import json
import subprocess
import time
from pathlib import Path

from wait_run import finished, save

INTERVAL = 20 * 60


def tick(client, run_id, folder, callback, *, trigger='20-minute-hook'):
    """One read-only status request, and at most one completion callback."""
    receipt = folder / 'completion.json'
    if receipt.exists():
        return True
    run = client.call('run', {'id': run_id, 'include_tests': True})
    save(folder / 'run.json', run)
    save(folder / 'scheduled-check.json', {'run_id': run_id, 'status': run['status'],
                                          'checked_at': time.time(),
                                          'next_check_at': time.time() + INTERVAL})
    print(json.dumps({'run_id': run_id, 'status': run['status'], 'interval_seconds': INTERVAL}), flush=True)
    if not finished(run):
        return False
    result = {'run_id': run_id, 'status': run['status'], 'trigger': trigger,
              'callback': list(callback), 'callback_status': 'starting' if callback else 'none'}
    save(receipt, result)
    if callback:
        with (folder / 'completion-callback.log').open('ab') as log:
            code = subprocess.run(callback, stdout=log, stderr=subprocess.STDOUT).returncode
        result.update(callback_exit_code=code, callback_status='completed' if code == 0 else 'failed')
        save(receipt, result)
    return True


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
        schedule = args.out / 'scheduled-check.json'
        next_check = json.loads(schedule.read_text())['next_check_at'] if schedule.exists() else time.time()
        save(schedule, {'run_id': args.run, 'next_check_at': next_check, 'interval_seconds': INTERVAL})
        client = ArcBenchClient()
        while True:
            # Chunked waits allow graceful termination; no network during waits.
            while time.time() < next_check:
                time.sleep(min(60, max(0, next_check - time.time())))
            try:
                if tick(client, args.run, args.out, args.on_complete):
                    return
            except Exception as error:
                # No rapid retries or repeated paid callbacks after ambiguity.
                print(json.dumps({'event': 'scheduled_check_failed', 'error_type': type(error).__name__}), flush=True)
                if (args.out / 'completion.json').exists():
                    raise
            next_check = time.time() + INTERVAL
            save(schedule, {'run_id': args.run, 'next_check_at': next_check, 'interval_seconds': INTERVAL})


if __name__ == '__main__':
    main()
