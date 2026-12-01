import json
from scripts.loop_budget import LoopBudget
from scripts.unrun_frontier import UnrunFrontier


def source():
    return {'id':'ROOT','description':'Keep original identity', 'children':[
        {'id':f'R{i}', 'scenarios':[{'id':f'C{i}', 'steps':[{'Given':'signed out',
                  'When':'Save invalid', 'Then':'No record created'}]}]} for i in range(6)]}


def test_latest_execution_and_cross_group_source_selection(tmp_path):
    folder=tmp_path/'.agent';folder.mkdir()
    ledger=folder/'checks.jsonl'
    # Later started snapshot must invalidate an earlier successful execution.
    ledger.write_text('\n'.join(json.dumps(x) for x in [
        {'case_results':{'C0':{'status':'passed'},'C1':{'status':'failed'},'C2':{'status':'blocked'}}},
        {'status':'started','case_results':{'C0':{'status':'not_run'}}}])+'\n')
    before=ledger.read_bytes()
    review=UnrunFrontier(tmp_path,source(),LoopBudget(3600,clock=lambda:0))
    text=review.feedback()
    assert '4/6' in text and 'Keep original identity' in text and 'No record created' in text
    report=json.loads((tmp_path/'.arc_adapter/unrun-frontier.json').read_text())
    assert report['selected']==['C0','C4','C5']
    assert ledger.read_bytes()==before and review.feedback() is None


def test_no_continuation_for_complete_ledger_or_insufficient_budget(tmp_path):
    (tmp_path/'.agent').mkdir()
    (tmp_path/'.agent/checks.jsonl').write_text(json.dumps({'case_results':{
        f'C{i}':{'status':'failed'} for i in range(6)}})+'\n')
    review=UnrunFrontier(tmp_path,source(),LoopBudget(3600,clock=lambda:0))
    assert review.feedback() is None
    budget=LoopBudget(3600,clock=lambda:0); budget.clock=lambda:3200
    review=UnrunFrontier(tmp_path,source(),budget)
    assert review.feedback() is None and not review.sent
    budget.clock=lambda:3450
    assert review.feedback() is None and budget.finishing


def test_real_environment_submission_returns_frontier_only_once(tmp_path):
    import pytest
    from minisweagent.environments.local import LocalEnvironment
    from minisweagent.exceptions import Submitted
    frontier=UnrunFrontier(tmp_path,source(),LoopBudget(3600))
    class Env(LocalEnvironment):
        def _check_finished(self, output):
            if output.get('output','').strip()=='COMPLETE_TASK_AND_SUBMIT_FINAL_OUTPUT':
                feedback=frontier.feedback()
                if feedback:
                    output.update(output=feedback,returncode=1);return
            super()._check_finished(output)
    env=Env(cwd=str(tmp_path))
    first=env.execute({'command':'echo COMPLETE_TASK_AND_SUBMIT_FINAL_OUTPUT'})
    assert first['returncode']==1 and 'No record created' in first['output']
    with pytest.raises(Submitted):
        env.execute({'command':'echo COMPLETE_TASK_AND_SUBMIT_FINAL_OUTPUT'})
