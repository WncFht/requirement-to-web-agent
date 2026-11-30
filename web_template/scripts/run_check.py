"""Capture command logs and derive scenario coverage from execution events."""

import argparse
import json
import os
import re
import signal
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path


@contextmanager
def fresh_app(env, record, enabled):
    """Launch the existing build with disposable business state for one case."""
    if not enabled:
        yield env
        return
    server_log = Path(record['log']).with_suffix('.server.log')
    record['server_log'] = str(server_log)
    with tempfile.TemporaryDirectory(prefix='arc-case-') as folder, server_log.open('wb') as log:
        isolated = {**env, 'PORT': '0', 'DATABASE_URL': str(Path(folder) / 'state.sqlite')}
        with subprocess.Popen(['node', 'server.mjs'], env=isolated, stdout=log,
                              stderr=subprocess.STDOUT, start_new_session=True) as server:
            try:
                deadline = time.monotonic() + 10
                while True:
                    output = server_log.read_text(encoding='utf-8', errors='replace')
                    match = re.search(r'Application listening at http://localhost:(\d+)', output)
                    if match and server.poll() is None:
                        base = 'http://127.0.0.1:' + match[1]
                        record['isolation'] = {'base_url': base, 'database': 'disposable',
                                               'case': next(iter(record['case_results']))}
                        yield {**isolated, 'BASE_URL': base,
                               'RUN_CASES': record['isolation']['case']}
                        break
                    if server.poll() is not None or time.monotonic() >= deadline:
                        raise RuntimeError('Fresh application did not start. See ' + str(server_log))
                    time.sleep(0.05)
            finally:
                # Stop descendants before deleting the database, including on interruption.
                try:
                    os.killpg(server.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                server.wait()


def read_cases(path, expected):
    results = {case: {'status': 'not_run'} for case in expected}
    started = set()
    errors = []
    for line in path.read_text(encoding='utf-8').splitlines():
        try:
            event = json.loads(line)
            case, status = event['case'], event['status']
            if case not in results:
                raise ValueError(f'undeclared case: {case}')
            if status == 'started' and case not in started:
                started.add(case)
            elif (status in {'passed', 'failed', 'blocked'} and case in started
                  and results[case]['status'] == 'not_run'):
                results[case] = {'status': status}
                if event.get('error'):
                    results[case]['error'] = event['error']
            else:
                raise ValueError(f'invalid case transition: {case} -> {status}')
        except (ValueError, KeyError, TypeError) as exc:
            errors.append(str(exc))
    return results, errors


def save_record(record):
    ledger = Path('.agent/checks.jsonl')
    with ledger.open('a', encoding='utf-8') as stream:
        stream.write(json.dumps(record, ensure_ascii=False) + '\n')
    # Latest execution wins, including a new attempt that never completes.
    coverage = {}
    for line in ledger.read_text(encoding='utf-8').splitlines():
        check = json.loads(line)
        for case, result in check.get('case_results', {}).items():
            coverage[case] = {**result, 'check_id': check['check_id'], 'check_status': check['status']}
    Path('.agent/coverage.json').write_text(json.dumps(coverage, indent=2) + '\n', encoding='utf-8')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--check', help='command-only check, e.g. build or backend')
    mode.add_argument('--case', action='append', dest='cases', help='expected executed scenario ID; repeat for groups')
    parser.add_argument('--fresh-app', action='store_true',
                        help='start a disposable app for exactly one --case; supplies BASE_URL and RUN_CASES')
    parser.add_argument('command', nargs=argparse.REMAINDER)
    args = parser.parse_args()
    command = args.command[1:] if args.command[:1] == ['--'] else args.command
    if not command:
        parser.error('a check command is required after --')
    if args.cases and len(set(args.cases)) != len(args.cases):
        parser.error('case IDs must be unique')
    if args.fresh_app and len(args.cases or []) != 1:
        parser.error('--fresh-app requires exactly one --case')
    folder = Path('.agent/checks')
    folder.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix='check-', suffix='.log', dir=folder)
    log_path = Path(name).resolve()
    record = {
        'check_id': log_path.stem,
        'check': args.check,
        'case_results': {case: {'status': 'not_run'} for case in args.cases or []},
        'started_at': datetime.now(timezone.utc).isoformat(),
        'cwd': str(Path.cwd()),
        'command': command,
        'log': str(log_path),
        'status': 'started',
    }

    events = log_path.with_suffix('.cases.jsonl')
    events.touch()
    record['events'] = str(events)
    env = {**os.environ, 'ARC_CHECK_RESULTS': str(events),
           'RUN_CASES': ','.join(args.cases or []), 'ARC_STOP_ON_TIMEOUT': '1'}
    with os.fdopen(fd, 'wb') as log:
        save_record(record)
        try:
            with fresh_app(env, record, args.fresh_app) as check_env:
                result = subprocess.run(command, stdout=log, stderr=subprocess.STDOUT, env=check_env)
                code = result.returncode if result.returncode >= 0 else 128 - result.returncode
        except (OSError, RuntimeError) as exc:
            log.write(f'Unable to start check: {exc}\n'.encode())
            code = 127
    record['command_exit_code'] = code
    results, errors = read_cases(events, args.cases or [])
    record['case_results'] = results
    if errors:
        record['event_errors'] = errors
        # Invalid evidence cannot certify coverage, even when the command succeeds.
        for value in results.values():
            if value['status'] == 'passed':
                value.update(status='not_run', error='Invalid scenario event stream')
    if errors or any(value['status'] != 'passed' for value in results.values()):
        code = code or 1
    record.update(status='passed' if code == 0 else 'failed', exit_code=code,
                  finished_at=datetime.now(timezone.utc).isoformat())
    save_record(record)
    with log_path.open('rb') as log:
        while chunk := log.read(65536):
            sys.stdout.buffer.write(chunk)
    sys.stdout.flush()
    print('\n<check_record>' + json.dumps(record, ensure_ascii=False) + '</check_record>', flush=True)
    return code


if __name__ == '__main__':
    sys.exit(main())
