"""One monotonic budget shared by requests, retries and tools."""

import math
import time


class BudgetExceeded(Exception):
    """No usable run time remains."""


class Deadline:
    def __init__(self, seconds=0, reserve=2):
        if not math.isfinite(seconds) or not math.isfinite(reserve) or seconds < 0 or reserve < 0:
            raise ValueError("Budget and cleanup reserve must be finite and nonnegative")
        self.seconds = seconds
        self.end = time.monotonic() + seconds if seconds > 0 else None
        self.reserve = min(reserve, seconds / 10) if seconds > 0 else 0

    @classmethod
    def from_work_end(cls, end):
        """Receive a same-host subprocess's usable monotonic cutoff, without reserving twice."""
        budget = cls()
        if end:
            budget.end = float(end)
            if not math.isfinite(budget.end):
                raise ValueError("Work deadline must be finite")
        return budget

    @property
    def work_end(self):
        return self.end - self.reserve if self.end is not None else None

    def remaining(self):
        return max(0.0, self.end - time.monotonic()) if self.end is not None else None

    def limit(self, requested):
        remaining = self.remaining()
        available = requested if remaining is None else min(requested, remaining - self.reserve)
        if available <= 0:
            raise BudgetExceeded("Run budget exhausted")
        return available

    def sleep(self, seconds):
        time.sleep(self.limit(seconds))
        self.limit(0.001)
