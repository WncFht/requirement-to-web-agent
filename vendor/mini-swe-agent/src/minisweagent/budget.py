"""One monotonic budget shared by requests, retries and tools."""

import time

from minisweagent.exceptions import TimeExceeded


class Deadline:
    def __init__(self, seconds=0, reserve=2):
        self.end = time.monotonic() + seconds if seconds > 0 else None
        self.reserve = min(reserve, seconds / 10) if seconds > 0 else 0

    def remaining(self):
        return max(0.0, self.end - time.monotonic()) if self.end is not None else None

    def limit(self, requested):
        remaining = self.remaining()
        available = requested if remaining is None else min(requested, remaining - self.reserve)
        if available <= 0:
            raise TimeExceeded(
                {
                    "role": "exit",
                    "content": "Run budget exhausted",
                    "extra": {"exit_status": "TimeExceeded", "submission": ""},
                }
            )
        return available

    def sleep(self, seconds):
        time.sleep(self.limit(seconds))
        self.limit(0.001)
