"""Manage a frozen-source replication queue using durable, non-retried writes.

The shared watcher owns all remote status checks. fill() reads local terminal
snapshots only; completion hooks invoke fill again to release account-wide slots.
"""
import argparse
import fcntl
import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess
from datetime import datetime, timezone

from wait_run import save, finished
from install_watcher import install

ROOT = Path(__file__).resolve().parents[2]
POLICY = Path(__file__).with_name('variance-policy.json')
SOURCE_HASH = 'b436d186c06945762fe94e22cb1d374d2fc063e1c156c922a19bc0c70fabaf96'
COMMIT = 'c78ab2ad1ac4ed5aecc5e03c0c3f4220e1c7e701'


def now():
    return datetime.now(timezone.utc).isoformat()


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def refresh_local(policy):
    """Local watcher evidence releases slots, even before lengthy trajectory analysis."""
    for row in policy['jobs']:
        if row['status'] != 'started':
            continue
        path = Path(row['out']) / 'run.json'
        if path.exists():
            run = json.loads(path.read_text())
            if finished(run):
                row.update(status='completed', terminal_status=run['status'],
                           passed_count=run.get('passed_count'), failed_count=run.get('failed_count'),
                           finished_at=run.get('finished_at'))
    for row in policy['existing_runs']:
        path = Path(row['out']) / 'run.json'
        if path.exists() and finished(json.loads(path.read_text())):
            row['status'] = 'completed'


def capacity(policy):
    if not 1 <= policy['global_concurrency_limit'] <= 6:
        raise RuntimeError('Global concurrency must remain between one and six')
    # Ambiguous writes reserve capacity and block all further writes until reconciled.
    if any(row['status'] in ('intent', 'write_ambiguous') for row in policy['jobs']):
        raise RuntimeError('Unresolved variance write intent; reconcile server IDs before any new write')
    used = sum(row['status'] in ('created', 'started') for row in policy['jobs'])
    used += sum(row['status'] != 'completed' for row in policy['existing_runs'])
    return max(0, policy['global_concurrency_limit'] - used)


def verify_snapshot(policy):
    source = Path(policy['source'])
    if subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=source, text=True).strip() != COMMIT:
        raise RuntimeError('Replication source HEAD changed')
    if not Path(policy['zip']).is_file() or digest(policy['zip']) != policy['zip_sha256']:
        raise RuntimeError('Frozen replication ZIP missing or changed')
    # Source tree is checked before every refill; the same immutable ZIP is reused.
    spec = importlib.util.spec_from_file_location('variance_package', source / 'scripts/package_agent.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    info = module.create_build_info(source, module.source_files(source))
    if info['dirty'] or info['source_sha256'] != SOURCE_HASH:
        raise RuntimeError('Replication source is dirty or not byte-identical to selected c78ab2a')


def register_started(policy, row, installer):
    receipt = Path(row['out']) / 'watcher-service.json'
    if not receipt.exists():
        installer(row['run_id'], Path(row['out']), policy['root_thread'])


def fill(policy_path=POLICY, *, client=None, installer=install, verify=verify_snapshot):
    policy_path = Path(policy_path)
    # All batch submitters serialize writes and capacity decisions through this lock.
    with policy_path.with_suffix('.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        policy = json.loads(policy_path.read_text())
        if not policy.get('authorized_by_user') or policy['status'] == 'completed':
            raise RuntimeError('Replication batch is not authorized or already completed')
        refresh_local(policy)
        save(policy_path, policy)
        verify(policy)
        # Recover a watcher registration failure without recreating its paid run.
        for row in policy['jobs']:
            if row['status'] == 'started':
                register_started(policy, row, installer)
        slots = capacity(policy)
        if not any(row['status'] == 'pending' for row in policy['jobs']):
            if all(row['status'] == 'completed' for row in policy['jobs']):
                policy['status'] = 'completed'
                save(policy_path, policy)
            return {'started': [], 'free_slots': slots, 'status': policy['status']}
        if not slots:
            return {'started': [], 'free_slots': 0, 'reason': 'Global six-run slots full'}
        if client is None:
            from arcbench_mcp.api import ArcBenchClient
            client = ArcBenchClient()
        started = []
        for row in policy['jobs']:
            if row['status'] != 'pending' or slots <= 0:
                continue
            # Persist intent BEFORE each resource creation. Never retry any POST.
            row.update(status='intent', write_stage='create_submission' if not policy['submission_id'] else 'create_run',
                       intent_at=now())
            save(policy_path, policy)
            try:
                if not policy['submission_id']:
                    from dotenv import dotenv_values
                    key = dotenv_values(ROOT / '.env')['OPENAI_API_KEY']
                    result = client._request('POST', '/submissions', data={
                        'runtime': 'python', 'catalog': 'competition', 'agent_source': 'upload',
                        'credential_mode': 'self_funded', 'requirement_id': row['task_id'],
                        'competition_id': policy['competition'], 'display_name': policy['display_name'],
                        'model': policy['model'], 'base_url': 'https://api.arc-bench.com/v1', 'api_key': key,
                    }, files={'file': ('agent.zip', Path(policy['zip']).read_bytes(), 'application/zip')})
                    from arcbench_mcp.api import _unwrap_id
                    policy['submission_id'] = _unwrap_id(result, 'submission')
                    row['write_stage'] = 'create_run'
                    save(policy_path, policy)
                # Save the ID as soon as create_run returns, before requesting start.
                result = client._request('POST', '/runs', data={
                    'submission_id': policy['submission_id'], 'requirement_id': row['task_id']})
                from arcbench_mcp.api import _unwrap_id
                row['run_id'] = _unwrap_id(result, 'run')
                row.update(status='created', write_stage='start_run', out=str(Path(policy['out']) / 'runs' / row['run_id']))
                save(policy_path, policy)
                Path(row['out']).mkdir(parents=True, exist_ok=True)
                save(Path(row['out']) / 'variance-job.json', {**row, 'submission_id': policy['submission_id'],
                      'source_commit': COMMIT, 'source_sha256': SOURCE_HASH, 'zip_sha256': policy['zip_sha256']})
                client._request('POST', f"/runs/{row['run_id']}/start")
                row.update(status='started', started_requested_at=now(), write_stage='done')
                save(policy_path, policy)
            except Exception as error:
                # Only an error type is logged: the client exception could contain credentials.
                row.update(status='write_ambiguous', error_type=type(error).__name__)
                save(policy_path, policy)
                raise RuntimeError(f"Replication write stopped at {row['job_id']} / {row['write_stage']}; "
                                   'inspect saved submission/run ID and do not retry creation') from None
            register_started(policy, row, installer)
            started.append({'job': row['job_id'], 'run': row['run_id']})
            slots -= 1
        policy['status'] = 'waiting_for_runs'
        save(policy_path, policy)
        return {'started': started, 'free_slots': slots, 'submission_id': policy['submission_id']}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['fill', 'status'])
    args = parser.parse_args()
    if args.action == 'fill':
        print(json.dumps(fill(), ensure_ascii=False))
    else:
        policy = json.loads(POLICY.read_text())
        refresh_local(policy)
        print(json.dumps({'status': policy['status'], 'free_slots': capacity(policy),
                          'jobs': [{k: r.get(k) for k in ('job_id', 'status', 'run_id')} for r in policy['jobs']]},
                         ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
