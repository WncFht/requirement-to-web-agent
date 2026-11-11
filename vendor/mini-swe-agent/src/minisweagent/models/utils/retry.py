"""Retry utility for model queries."""

import logging
import os

from tenacity import Retrying, retry_if_not_exception_type, stop_after_attempt, wait_exponential

from minisweagent.budget import Deadline


def retry(*, logger: logging.Logger, abort_exceptions: list[type[Exception]], deadline: Deadline) -> Retrying:
    """Thin wrapper around tenacity.Retrying to make use of global config etc.

    Args:
        logger: Logger to use for reporting retries
        abort_exceptions: Exceptions to abort on.

    Returns:
        A tenacity.Retrying object.
    """

    def report(state):
        logger.warning(
            "Retrying model request after %s (attempt %s)",
            type(state.outcome.exception()).__name__,
            state.attempt_number,
        )

    return Retrying(
        reraise=True,
        stop=stop_after_attempt(int(os.getenv("MSWEA_MODEL_RETRY_STOP_AFTER_ATTEMPT", "10"))),
        wait=wait_exponential(multiplier=1, min=4, max=60),
        before_sleep=report,
        retry=retry_if_not_exception_type(tuple(abort_exceptions)),
        sleep=deadline.sleep,
    )
