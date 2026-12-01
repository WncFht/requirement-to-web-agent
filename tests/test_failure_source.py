import json
from types import SimpleNamespace

from scripts.failure_source import FailureSourceFeedback, scenario_sources


def test_sources_retain_inheritance_and_scenario_identity_without_modifying_input():
    source = {'id': 'ROOT', 'description': {'text': 'Use the shared clock.'},
              'children': [{'id': 'REQ', 'description': {'text': 'Reject empty values.'},
                            'scenarios': [{'id': 'CASE', 'steps': [{'Given': 'Signed out',
                                'When': 'Save empty', 'Then': 'No record is created'}]}]}]}
    before = json.dumps(source)
    result = scenario_sources(source)['CASE']
    assert all(text in result for text in ['Use the shared clock.', 'Reject empty values.',
                                          'Signed out', 'Save empty', 'No record is created'])
    assert json.dumps(source) == before


def test_feedback_uses_new_failed_evidence_once_and_preserves_result(tmp_path):
    class Base:
        def execute(self, action):
            return {'output': 'original error', 'returncode': 7}
    class Environment(FailureSourceFeedback, Base):
        pass
    env = Environment()
    env.config = SimpleNamespace(cwd=str(tmp_path))
    env.failure_sources = {'CASE': 'Original scenario and inherited constraints'}
    folder = tmp_path / '.agent'
    folder.mkdir()
    ledger = folder / 'checks.jsonl'
    record = {'check_id': 'one', 'case_results': {'CASE': {'status': 'failed'}}}
    ledger.write_text(json.dumps(record) + '\n')
    before = ledger.read_bytes()
    output = env.execute({})
    assert output['returncode'] == 7
    assert output['output'].startswith('original error')
    assert 'Original scenario and inherited constraints' in output['output']
    assert 'not an independent verdict' in output['output']
    assert env.execute({})['output'] == 'original error'
    assert ledger.read_bytes() == before
    record['check_id'] = 'two'
    record['case_results']['CASE']['status'] = 'passed'
    with ledger.open('a') as stream:
        stream.write(json.dumps(record) + '\n')
    assert env.execute({})['output'] == 'original error'
    record['check_id'] = 'three'
    record['case_results']['CASE']['status'] = 'blocked'
    env.failure_sources['CASE'] = 'x' * 9000
    with ledger.open('a') as stream:
        stream.write(json.dumps(record) + '\n')
    output = env.execute({})['output']
    assert 'truncated' in output and len(output) < 8700


def test_missing_or_malformed_ledger_does_not_break_commands(tmp_path):
    class Base:
        def execute(self, action):
            return {'output': 'ok', 'returncode': 0}
    class Environment(FailureSourceFeedback, Base):
        pass
    env = Environment()
    env.config = SimpleNamespace(cwd=str(tmp_path))
    env.failure_sources = {}
    assert env.execute({})['output'] == 'ok'
    (tmp_path / '.agent').mkdir()
    (tmp_path / '.agent/checks.jsonl').write_text('broken\n[]\n{"check_id":null}\n')
    assert env.execute({})['output'] == 'ok'


def test_real_shell_receives_source_after_registered_failure_and_can_submit(tmp_path):
    import pytest
    from minisweagent.environments.local import LocalEnvironment
    from minisweagent.exceptions import Submitted

    class Environment(FailureSourceFeedback, LocalEnvironment):
        pass
    env = Environment(cwd=str(tmp_path))
    env.failure_sources = {'CASE': 'Then: rejected save creates no record'}
    output = env.execute({'command': '''mkdir -p .agent
printf '%s\n' '{"check_id":"real","case_results":{"CASE":{"status":"failed"}}}' > .agent/checks.jsonl
echo 'Actual failing assertion'
exit 1'''})
    assert output['returncode'] == 1
    assert 'Actual failing assertion' in output['output']
    assert 'Then: rejected save creates no record' in output['output']
    with pytest.raises(Submitted):
        env.execute({'command': 'echo COMPLETE_TASK_AND_SUBMIT_FINAL_OUTPUT'})


def test_real_runner_started_snapshot_does_not_hide_final_failure(tmp_path):
    import shlex
    import sys
    from pathlib import Path
    from minisweagent.environments.local import LocalEnvironment
    from minisweagent.models.utils.actions_toolcall import format_toolcall_observation_messages

    class Environment(FailureSourceFeedback, LocalEnvironment):
        pass
    env = Environment(cwd=str(tmp_path))
    env.failure_sources = {'CASE': 'Then: rejected save creates no record'}
    runner = Path(__file__).resolve().parents[1] / 'web_template/scripts/run_check.py'
    probe = tmp_path / 'fail.py'
    probe.write_text("""import os,json
with open(os.environ['ARC_CHECK_RESULTS'],'a') as f:
 for status in ['started','failed']:
  f.write(json.dumps({'case':'CASE','status':status,'error':'actual mismatch'})+'\\n')
raise SystemExit(1)
""")
    action = {'command': f'{shlex.quote(sys.executable)} {shlex.quote(str(runner))} --case CASE -- {shlex.quote(sys.executable)} {shlex.quote(str(probe))}',
              'tool_call_id': 'integration'}
    output = env.execute(action)
    records = [json.loads(line) for line in (tmp_path / '.agent/checks.jsonl').read_text().splitlines()]
    assert [r['status'] for r in records] == ['started', 'failed']
    assert records[0]['check_id'] == records[1]['check_id']
    assert records[1]['case_results']['CASE']['status'] == 'failed'
    assert output['returncode'] == 1
    import yaml
    template = yaml.safe_load((runner.parents[2] / 'vendor/mini-swe-agent/src/minisweagent/config/default.yaml').read_text())['model']['observation_template']
    observation = format_toolcall_observation_messages(actions=[action], outputs=[output],
                    observation_template=template)[0]
    assert 'Then: rejected save creates no record' in observation['content']
    assert 'Public source for self-check' in observation['content']
    assert 'Public source for self-check' not in env.execute({'command': 'true'})['output']


def test_started_snapshot_can_be_completed_in_later_command(tmp_path):
    from minisweagent.environments.local import LocalEnvironment
    class Environment(FailureSourceFeedback, LocalEnvironment):
        pass
    env = Environment(cwd=str(tmp_path))
    env.failure_sources = {'CASE': 'Original source'}
    folder = tmp_path / '.agent'
    folder.mkdir()
    ledger = folder / 'checks.jsonl'
    record = {'check_id': 'later', 'status': 'started', 'case_results': {'CASE': {'status': 'not_run'}}}
    ledger.write_text(json.dumps(record) + '\n')
    assert 'Public source' not in env.execute({'command': 'true'})['output']
    record.update(status='failed', case_results={'CASE': {'status': 'failed'}})
    with ledger.open('a') as stream:
        stream.write(json.dumps(record) + '\n')
    assert 'Original source' in env.execute({'command': 'true'})['output']
