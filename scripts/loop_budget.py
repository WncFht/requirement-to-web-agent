"""Runtime budget hooks for the upstream query/action loop (no automatic submission)."""

import math
import time

from minisweagent.exceptions import InterruptAgentFlow, TimeExceeded


class BudgetBoundary(RuntimeError):
    """A model request exhausted its phase budget; do not retry it indefinitely."""


class LoopBudget:
    def __init__(self, seconds, clock=time.monotonic):
        self.clock = clock
        self.deadline = clock() + seconds
        self.reserve = min(300, seconds * .15)
        self.finishing = False

    def remaining(self):
        return max(0, self.deadline - self.clock())

    def boundary(self):
        if self.remaining() <= self.reserve:
            self.finishing = True
        return self.deadline if self.finishing else self.deadline - self.reserve

    def notice(self):
        self.boundary()
        state = 'FINALIZE' if self.finishing else 'WORK'
        instruction = (
            'Stop adding features or launching full suites. Preserve the working artifact; '
            'use short targeted checks/builds, retain failed/blocked/not_run evidence, then '
            'issue COMPLETE_TASK_AND_SUBMIT_FINAL_OUTPUT. Submission does not certify passes.'
            if self.finishing else
            'Choose work that fits before the finalization reserve. Fix shared causes before '
            'rerunning dependent groups.'
        )
        return (f'[Runtime budget: {state}; {math.ceil(self.remaining())}s remaining; '
                f'{math.ceil(self.reserve)}s reserved for finalization.] {instruction}')

    def exhausted(self):
        raise TimeExceeded({'role': 'exit', 'content': 'TimeExceeded',
                            'extra': {'exit_status': 'TimeExceeded', 'submission': ''}})


class BudgetAgent:
    """Mixin: append live budget after resolved tool results, preserving history/cache."""
    def query(self):
        if self.budget.remaining() <= 0:
            self.budget.exhausted()
        if 0 < self.config.step_limit - self.n_calls <= 3:
            self.budget.finishing = True
        self.add_messages(self.model.format_message(role='user', content=self.budget.notice()))
        try:
            return super().query()
        except BudgetBoundary as error:
            if self.budget.finishing:
                if self.budget.remaining() > 0 and error.__cause__ is not None:
                    raise error.__cause__
                self.budget.exhausted()
            self.budget.finishing = True
            raise InterruptAgentFlow(self.model.format_message(role='user', content=self.budget.notice()))

    def execute_actions(self, message):
        self.env.action_deadline = self.budget.boundary()
        try:
            return super().execute_actions(message)
        finally:
            del self.env.action_deadline


class BudgetModel:
    """Mixin: bound every transport attempt, including retries, to the query's phase."""
    def query(self, messages, **kwargs):
        self._phase_deadline = self.budget.boundary()
        return super().query(messages, **kwargs)

    def _query(self, messages, **kwargs):
        left = self._phase_deadline - self.budget.clock()
        if left <= 0:
            raise BudgetBoundary('Model phase deadline reached')
        kwargs['timeout'] = min(self.config.model_kwargs['timeout'], left)
        try:
            return super()._query(messages, **kwargs)
        except Exception as error:
            if isinstance(error, tuple(getattr(self, 'abort_exceptions', ()))):
                raise
            # Upstream retry backoff is at most 60s. Do not start a backoff that can
            # outlive this phase, and never retry a deadline exception.
            if self._phase_deadline - self.budget.clock() <= 60:
                raise BudgetBoundary('No phase budget remains for model retry') from error
            raise


class BudgetEnvironment:
    """Mixin: clamp each sequential action, rather than one timeout for the batch."""
    def execute(self, action, *args, **kwargs):
        deadline = getattr(self, 'action_deadline', None)
        left = (deadline if deadline is not None else self.budget.boundary()) - self.budget.clock()
        if self.budget.remaining() <= 0:
            self.budget.exhausted()
        if left <= 0:
            return {'returncode': -1, 'output': '',
                    'exception_info': 'Action not executed: work budget exhausted. Replan for finalization.'}
        kwargs['timeout'] = min(kwargs.get('timeout') or self.config.timeout, max(.001, left))
        return super().execute(action, *args, **kwargs)
