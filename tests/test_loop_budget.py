"""Exercise the actual upstream loop with a controlled clock and scripted tools."""
from types import SimpleNamespace

import pytest

from minisweagent.agents.default import DefaultAgent
from minisweagent.environments.local import LocalEnvironment
from scripts.loop_budget import BudgetAgent, BudgetBoundary, BudgetEnvironment, BudgetModel, LoopBudget


class Clock:
    now = 0
    def __call__(self):
        return self.now


class ScriptModel:
    def __init__(self, commands):
        self.commands = iter(commands)
        self.notices = []
    def query(self, messages):
        self.notices.append(messages[-1]['content'])
        return {'role': 'assistant', 'content': '',
                'extra': {'actions': [{'command': c} for c in next(self.commands)]}}
    def format_message(self, **kwargs):
        return kwargs
    def get_template_vars(self):
        return {}
    def format_observation_messages(self, message, outputs, variables):
        return [{'role': 'user', 'content': str(o)} for o in outputs]
    def serialize(self):
        return {}


@pytest.mark.parametrize('controlled', [False, True])
def test_real_loop_interrupts_work_batch_then_submits_with_honest_failure(tmp_path, monkeypatch, controlled):
    clock = Clock()
    monkeypatch.setattr('minisweagent.agents.default.time.time', clock)
    budget = LoopBudget(100, clock)
    executed = []
    # Keep the upstream submission protocol but replace only the subprocess boundary.
    class Boundary:
        config = SimpleNamespace(timeout=300)
        def execute(self, action, **kwargs):
            timeout = kwargs.get('timeout', self.config.timeout)
            executed.append((action['command'], timeout))
            if action['command'] == 'slow checks':
                clock.now += timeout
                return {'returncode': -1, 'output': '5 cases not completed',
                        'exception_info': 'Command timed out'}
            result = {'returncode': 0, 'output': action['command']}
            LocalEnvironment._check_finished(self, result)
            return result
        def get_template_vars(self): return {}
        def serialize(self): return {}
    class Env(BudgetEnvironment, Boundary): pass
    class Agent(BudgetAgent, DefaultAgent): pass
    env = Env() if controlled else Boundary(); env.budget = budget
    model = ScriptModel([['slow checks', 'must not run'], ['COMPLETE_TASK_AND_SUBMIT_FINAL_OUTPUT']])
    agent = (Agent if controlled else DefaultAgent)(model, env, system_template='system', instance_template='{{task}}',
                  step_limit=10, cost_limit=0, wall_time_limit_seconds=100, output_path=tmp_path/'traj.json')
    agent.budget = budget
    result = agent.run('task')
    if not controlled:
        assert result['exit_status'] == 'TimeExceeded'
        assert [c for c, _ in executed] == ['slow checks', 'must not run']
        assert clock.now == 300
        return
    assert result['exit_status'] == 'Submitted'
    assert [c for c, _ in executed] == ['slow checks', 'COMPLETE_TASK_AND_SUBMIT_FINAL_OUTPUT']
    assert executed[0][1] == 85 and executed[1][1] == 15
    assert 'WORK' in model.notices[0] and 'FINALIZE' in model.notices[1]
    assert any('5 cases not completed' in str(m) for m in agent.messages)
    assert any('Action not executed' in str(m) for m in agent.messages)


def test_transport_attempts_share_phase_deadline_and_stop_retry_before_reserve():
    clock = Clock(); budget = LoopBudget(1000, clock)
    timeouts = []
    class Transport:
        config = SimpleNamespace(model_kwargs={'timeout':600})
        def query(self, messages, **kwargs):
            # Simulate retry after a transient failure and backoff.
            self._query(messages)
            clock.now += 100
            return self._query(messages)
        def _query(self, messages, **kwargs):
            timeouts.append(kwargs['timeout'])
            return 'response'
    class Model(BudgetModel, Transport): pass
    model = Model(); model.budget = budget
    clock.now = 300
    assert model.query([]) == 'response'
    assert timeouts == [550, 450]
    model._phase_deadline = 850
    clock.now = 850
    with pytest.raises(BudgetBoundary): model._query([])
    assert len(timeouts) == 2


def test_request_error_near_boundary_enters_finalize_without_retry():
    clock = Clock(); budget = LoopBudget(100, clock)
    class Transport:
        config = SimpleNamespace(model_kwargs={'timeout':600})
        def _query(self, *args, **kwargs):
            clock.now = 85
            raise TimeoutError('transport timeout')
    class Model(BudgetModel, Transport): pass
    model = Model(); model.budget = budget; model._phase_deadline = 85
    with pytest.raises(BudgetBoundary) as error: model._query([])
    assert isinstance(error.value.__cause__, TimeoutError)
    assert budget.remaining() == 15


def test_phase_timeout_returns_to_loop_and_hard_deadline_is_not_submission(tmp_path):
    clock = Clock(); budget = LoopBudget(100, clock)
    class Model(ScriptModel):
        def query(self, messages):
            if not self.notices:
                self.notices.append(messages[-1]['content'])
                clock.now = 85
                raise BudgetBoundary('request consumed work phase')
            return super().query(messages)
    class Agent(BudgetAgent, DefaultAgent): pass
    class Env(BudgetEnvironment, LocalEnvironment): pass
    model = Model([['echo COMPLETE_TASK_AND_SUBMIT_FINAL_OUTPUT']])
    env = Env(cwd=str(tmp_path)); env.budget = budget
    agent = Agent(model, env, system_template='system', instance_template='{{task}}',
                  step_limit=10, cost_limit=0)
    agent.budget = budget
    assert agent.run('task')['exit_status'] == 'Submitted'
    assert 'FINALIZE' in model.notices[-1]
    clock.now = 100
    result = agent.run('task')
    assert result['exit_status'] == 'TimeExceeded'
    assert result['submission'] == ''


def test_nonretryable_api_error_is_not_disguised_as_budget_exhaustion():
    class AuthenticationError(Exception): pass
    clock = Clock(); budget = LoopBudget(100, clock)
    class Transport:
        abort_exceptions = [AuthenticationError]
        config = SimpleNamespace(model_kwargs={'timeout':600})
        def _query(self, *args, **kwargs):
            clock.now = 80
            raise AuthenticationError('invalid credentials')
    class Model(BudgetModel, Transport): pass
    model = Model(); model.budget = budget; model._phase_deadline = 85
    with pytest.raises(AuthenticationError): model._query([])
