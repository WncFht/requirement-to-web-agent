"""Submit one authorized branch snapshot, within the exploration policy limit.

Never retries writes. A durable intent blocks ambiguous/repeated submissions.
The completion listener resumes the same authorized task after collection.
"""

import argparse
import fcntl
import importlib.util
import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

from wait_run import save


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, required=True)
    parser.add_argument('--hypothesis', required=True)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[2]
    policy_path = Path(__file__).with_name('exploration-policy.json')
    with policy_path.with_suffix('.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        policy = json.loads(policy_path.read_text())
        history = policy['additional_paid_runs']
        if len(history) >= policy['additional_paid_run_limit']:
            raise RuntimeError('Authorized paid experiment limit reached')
        if any(row['status'] == 'intent' for row in history):
            raise RuntimeError('Unresolved submission intent: inspect server state before proceeding')
        source = args.source.resolve()
        sys.path.insert(0, str(source))
        spec = importlib.util.spec_from_file_location('experiment_package', source / 'scripts/package_agent.py')
        package = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(package)
        commit = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=source, text=True).strip()
        if any(row['commit'] == commit for row in history):
            raise RuntimeError('This commit was already submitted')
        out = root / 'results' / commit[:7]
        out.mkdir(parents=True, exist_ok=True)
        info = package.package(source, out / 'agent.zip')
        if info['dirty']:
            raise RuntimeError('Commit packaged source changes before a paid experiment')
        save(out / 'build_info.json', info)
        from dotenv import dotenv_values
        from arcbench_mcp.api import ArcBenchClient
        from arcbench_mcp.meter import query_meter
        key = dotenv_values(root / '.env')['OPENAI_API_KEY']
        save(out / 'meter-before.json', query_meter('balance', key))
        client = ArcBenchClient()
        task = client.call('task', {'id': policy['task'], 'catalog': 'competition'})
        (out / 'requirements.yaml').write_text(task['requirements_yaml'])
        intent = {'commit': commit, 'branch': info['branch'], 'source': str(source),
                  'source_sha256': info['source_sha256'], 'hypothesis': args.hypothesis,
                  'created_at': datetime.now(timezone.utc).isoformat(), 'status': 'intent'}
        history.append(intent)
        policy['status'] = 'submitting'
        save(policy_path, policy)
        save(out / 'experiment-plan.json', {**intent, 'baseline_run': policy['current_run'],
                                            'model': policy['model'],
                                            'reasoning_effort': policy['reasoning_effort']})
        try:
            result = client.submit(str(out / 'agent.zip'), policy['task'], api_key=key,
                                   base_url='https://api.arc-bench.com/v1',
                                   competition_id=policy['competition'], model=policy['model'],
                                   display_name=f'mini6-explore-{commit[:7]}-ctrip')
        except Exception as error:
            # Includes partial IDs, never credentials; do not clear intent.
            intent['error'] = str(error).replace(key, '[REDACTED]')
            save(policy_path, policy)
            raise
        intent.update(status='started', run_id=result['run_id'], submission_id=result['submission_id'])
        policy['status'] = 'waiting_for_run'
        save(policy_path, policy)
        save(out / 'submission.json', result)
        folder = out / 'runs' / result['run_id']
        folder.mkdir(parents=True, exist_ok=True)
        control = Path(__file__).parent
        command = [sys.executable, str(control / 'check_every_20m.py'), '--run', result['run_id'],
                   '--out', str(folder), '--on-complete', sys.executable,
                   str(control / 'resume_exploration.py'), '--run', result['run_id'],
                   '--out', str(folder), '--thread', policy['root_thread']]
        with (folder / 'completion-listener.log').open('ab') as log:
            listener = subprocess.Popen(command, cwd=root, stdin=subprocess.DEVNULL,
                                        stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
        (folder / 'completion-listener.pid').write_text(str(listener.pid) + '\n')
        print(json.dumps({'run_id': result['run_id'], 'submission_id': result['submission_id'],
                          'commit': commit, 'listener_pid': listener.pid}))


if __name__ == '__main__':
    main()
