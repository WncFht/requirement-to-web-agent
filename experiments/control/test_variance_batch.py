import json
import sys
import types
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
import variance_batch as batch
from submit_experiment import check_capacity


@pytest.fixture
def queue(tmp_path, monkeypatch):
    api = types.ModuleType('arcbench_mcp.api')
    api._unwrap_id = lambda value, key: value['id']
    monkeypatch.setitem(sys.modules, 'arcbench_mcp.api', api)
    policy = {'authorized_by_user': True, 'status': 'active', 'global_concurrency_limit': 6,
              'submission_id': 'one-frozen-submission', 'out': str(tmp_path),
              'root_thread': 'thread', 'zip_sha256': 'frozen',
              'existing_runs': [{'status': 'started', 'out': str(tmp_path / f'old{i}')} for i in range(2)],
              'jobs': [{'job_id': f'task-r{i}', 'task_id': f'task{i}', 'status': 'pending'} for i in range(8)]}
    path = tmp_path / 'policy.json'
    path.write_text(json.dumps(policy))
    return path


class Client:
    def __init__(self):
        self.calls = []

    def _request(self, method, path, **kwargs):
        self.calls.append((method, path, kwargs))
        if path == '/runs':
            return {'id': f'run{len(self.calls)}'}
        return {}


def watcher(rid, out, thread):
    (out / 'watcher-service.json').write_text('{}')


def run(path, client, installer=watcher):
    return batch.fill(path, client=client, installer=installer, verify=lambda p: None)


def test_global_six_and_no_duplicate_writes(queue):
    client = Client()
    result = run(queue, client)
    assert len(result['started']) == 4
    assert len(client.calls) == 8
    assert all(c[2]['data']['submission_id'] == 'one-frozen-submission' for c in client.calls if c[1] == '/runs')
    run(queue, client)
    assert len(client.calls) == 8


def test_terminal_local_evidence_releases_exactly_one_slot(queue):
    client = Client()
    run(queue, client)
    policy = json.loads(queue.read_text())
    out = Path(policy['jobs'][0]['out'])
    (out / 'run.json').write_text(json.dumps({'status': 'FAILED', 'finished_at': 'now'}))
    assert len(run(queue, client)['started']) == 1
    assert len(client.calls) == 10


def test_ambiguous_start_preserves_ids_and_blocks_repeat(queue):
    class Broken(Client):
        def _request(self, method, path, **kw):
            if path.endswith('/start'):
                raise TimeoutError('uncertain response')
            return super()._request(method, path, **kw)
    client = Broken()
    with pytest.raises(RuntimeError, match='start_run'):
        run(queue, client)
    policy = json.loads(queue.read_text())
    assert policy['jobs'][0]['run_id'] == 'run1'
    assert policy['jobs'][0]['status'] == 'write_ambiguous'
    with pytest.raises(RuntimeError, match='Unresolved'):
        run(queue, client)
    assert len(client.calls) == 1


def test_registration_recovery_does_not_recreate_paid_run(queue):
    client = Client()
    def broken(*args):
        raise OSError('registration unavailable')
    with pytest.raises(OSError):
        run(queue, client, broken)
    assert json.loads(queue.read_text())['jobs'][0]['status'] == 'started'
    run(queue, client)
    assert len(client.calls) == 8
    assert sum(c[1] == '/runs' for c in client.calls) == 4


def test_hard_ceiling_and_exploration_lockout(queue):
    policy = json.loads(queue.read_text())
    policy['global_concurrency_limit'] = 7
    with pytest.raises(RuntimeError, match='six'):
        batch.capacity(policy)
    with pytest.raises(RuntimeError, match='variance'):
        check_capacity({'submissions_suspended_for_variance': True})


def test_real_queue_has_exact_authorized_replicates():
    policy = json.loads(batch.POLICY.read_text())
    assert len(policy['jobs']) == len({r['job_id'] for r in policy['jobs']}) == 24
    assert {t: sum(r['task'] == t for r in policy['jobs']) for t in policy['tasks']} == dict.fromkeys(policy['tasks'], 3)
    assert [r['sample_number'] for r in policy['jobs'] if r['task'] == 'ctrip'] == [3, 4, 5]
    batch.verify_snapshot(policy)


def test_submission_id_saved_before_failed_run_creation(queue, monkeypatch):
    policy = json.loads(queue.read_text())
    policy.update(submission_id=None, competition='arc-bench-web', display_name='test', model='deepseek-flash', zip=str(queue.parent/'agent.zip'))
    Path(policy['zip']).write_bytes(b'zip')
    queue.write_text(json.dumps(policy))
    dotenv = types.ModuleType('dotenv')
    dotenv.dotenv_values = lambda path: {'OPENAI_API_KEY': 'test-secret'}
    monkeypatch.setitem(sys.modules, 'dotenv', dotenv)
    class Broken(Client):
        def _request(self, method, path, **kw):
            self.calls.append((method, path))
            if path == '/submissions':
                return {'id': 'saved-before-next-write'}
            assert json.loads(queue.read_text())['submission_id'] == 'saved-before-next-write'
            raise TimeoutError('test-secret')
    client = Broken()
    with pytest.raises(RuntimeError, match='create_run') as error:
        run(queue, client)
    assert 'test-secret' not in str(error.value)
    assert json.loads(queue.read_text())['submission_id'] == 'saved-before-next-write'
    with pytest.raises(RuntimeError, match='Unresolved'):
        run(queue, client)
    assert len(client.calls) == 2
