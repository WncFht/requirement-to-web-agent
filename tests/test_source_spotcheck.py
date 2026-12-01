import json
from types import SimpleNamespace
from scripts.source_spotcheck import SourceSpotcheck, scenario_sources


def test_real_registered_pass_is_spotchecked_once_and_started_not_consumed(tmp_path):
    from minisweagent.environments.local import LocalEnvironment
    class Env(SourceSpotcheck, LocalEnvironment):
        pass
    env = Env(cwd=str(tmp_path))
    env.failure_sources = {'CASE': 'Then: invalid save creates no record'}
    env.budget = SimpleNamespace(finishing=False)
    (tmp_path / '.agent').mkdir()
    ledger = tmp_path / '.agent/checks.jsonl'
    record = {'status': 'started', 'case_results': {'CASE': {'status': 'not_run'}}}
    ledger.write_text(json.dumps(record)+'\n')
    assert 'spot check' not in env.execute({'command': 'echo hello'})['output']
    record.update(status='passed', case_results={'CASE': {'status': 'passed'}})
    with ledger.open('a') as f:
        f.write(json.dumps(record)+'\n')
    result = env.execute({'command': 'echo original; exit 7'})
    assert result['returncode'] == 7
    assert 'self-status passed' in result['output']
    assert 'invalid save creates no record' in result['output']
    assert 'spot check' not in env.execute({'command': 'true'})['output']


def test_budget_cap_and_finalization(tmp_path):
    class Base:
        def execute(self, *a, **k): return {'output': 'ok', 'returncode': 0}
    class Env(SourceSpotcheck, Base): pass
    env = Env(); env.config = SimpleNamespace(cwd=tmp_path)
    env.budget = SimpleNamespace(finishing=False)
    env.failure_sources = {f'C{i}': 'original source' for i in range(8)}
    (tmp_path/'.agent').mkdir()
    ledger = tmp_path/'.agent/checks.jsonl'
    for i in range(8):
        with ledger.open('a') as f:
            f.write(json.dumps({'status':'passed','case_results':{f'C{i}':{'status':'passed'}}})+'\n')
        output = env.execute({})['output']
        assert ('spot check' in output) == (i < 6)
    env._spotchecks = 0; env.budget.finishing = True
    assert env.execute({})['output'] == 'ok'


def test_source_preserves_inherited_negative_outcome():
    source = {'id':'R','description':'Keep original data', 'children':[
        {'id':'S','scenarios':[{'id':'C','steps':[{'Given':'signed out','Then':'no record'}]}]}]}
    rendered = scenario_sources(source)['C']
    assert all(x in rendered for x in ('Keep original data','signed out','no record'))
