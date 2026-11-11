"""Optional observations must never cause an operation to be replayed."""

import logging


def notify(observer, event, **fields):
    if observer is None:
        return
    try:
        observer(event, **fields)
    except Exception:
        # Do not print exception text: observer errors can contain credentials/payloads.
        logging.getLogger(__name__).warning("Audit observer failed for %s; operation will not be replayed", event)
