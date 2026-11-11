"""ARC progress and audit serialization; execution lives in the engine."""

from copy import deepcopy
import hashlib
import json
import os
import re
import time
from datetime import UTC, datetime

IMAGE_DATA_URL = re.compile(r"data:image/[A-Za-z]+;base64,[A-Za-z0-9+/=]+")


def elide_images(text):
    """Replace image data URLs with placeholders keeping type, base64 length and a
    content hash — the exact payload stays reconstructible from the original files."""

    def repl(match):
        raw = match.group(0)
        header, _, b64 = raw.partition(";base64,")
        digest = hashlib.sha256(raw.encode()).hexdigest()[:16]
        return f"{header};base64,[elided sha256={digest} len={len(b64)}]"

    return IMAGE_DATA_URL.sub(repl, text)


def redact(text):
    for name, value in os.environ.items():
        if value and any(
            word in name.upper() for word in ("KEY", "TOKEN", "SECRET", "PASSWORD")
        ):
            text = text.replace(value, "[REDACTED]")
    # An endpoint may carry credentials in its URL.
    value = os.environ.get("OPENAI_BASE_URL")
    if value:
        text = text.replace(value, "[API_ENDPOINT]")
    return text


def emit(event, **fields):
    record = {"time": datetime.now(UTC).isoformat(), "event": event, **fields}
    print(redact(json.dumps(record, ensure_ascii=False, default=str)), flush=True)


def _append_jsonl(path, record):
    with path.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(record, ensure_ascii=False, default=str) + "\n")


TRACKED_VARS = ("OPENAI_API_KEY", "OPENAI_BASE_URL", "ARC_MODEL", "MODEL")


def variable_presence():
    """Presence (never values) of the platform-injected variables, for event logs."""
    return {name: bool(os.environ.get(name)) for name in TRACKED_VARS}


def exception_chain(exc):
    """Walk the __cause__/__context__ chain; every message is redacted."""
    chain, seen, cause = [], set(), exc
    while cause is not None and id(cause) not in seen:
        seen.add(id(cause))
        chain.append({"type": type(cause).__name__, "message": redact(str(cause))})
        cause = cause.__cause__ or cause.__context__
    return chain


def failure(event, exc, started, **fields):
    emit(
        event,
        seconds=round(time.monotonic() - started, 3),
        exception_chain=exception_chain(exc),
        **fields,
    )


class RunObserver:
    """ARC audit sink. Engine events carry semantics; this sink only serializes them."""

    def __init__(self, directory):
        self.directory = directory
        self.records = []
        self._sent_messages = []
        self._current = None

    def __call__(self, event, **fields):
        if event == "model_request_start":
            messages = fields.pop("messages")
            number = len(self.records) + 1
            prefix = 0
            while (
                prefix < min(len(messages), len(self._sent_messages))
                and messages[prefix] == self._sent_messages[prefix]
            ):
                prefix += 1
            delta = {
                "request": number,
                "prefix_len": prefix,
                "append": messages[prefix:],
            }
            line = json.dumps(delta, ensure_ascii=False, default=str)
            if os.environ.get("ARC_LOG_IMAGES") != "1":
                line = elide_images(line)
            with (self.directory / "payloads.jsonl").open(
                "a", encoding="utf-8"
            ) as stream:
                stream.write(redact(line) + "\n")
            self._sent_messages = deepcopy(messages)
            self._current = {
                "time": datetime.now(UTC).isoformat(),
                "request": number,
                "messages": len(messages),
                "payload_bytes": len(
                    json.dumps(messages, ensure_ascii=False, default=str).encode()
                ),
                "payload_snapshot": f"payloads.jsonl#{number}",
            }
            emit(event, **self._current, **fields)
        elif event in {"model_request_end", "model_request_error"}:
            record = self._current
            record["duration_seconds"] = round(fields["duration_seconds"], 3)
            if event == "model_request_error":
                record["error"] = exception_chain(fields["exception"])
            else:
                response = fields["response"]
                record["usage"] = (
                    response.usage.model_dump(exclude_none=True)
                    if response.usage
                    else None
                )
                record["finish_reason"] = (
                    response.choices[0].finish_reason if response.choices else None
                )
            self.records.append(record)
            _append_jsonl(self.directory / "calls.jsonl", record)
            emit(
                event, **{key: value for key, value in record.items() if key != "time"}
            )
        elif event == "tool_end":
            result = fields.pop("result")
            emit(
                event,
                **fields,
                **{
                    key: result.get(key)
                    for key in (
                        "returncode",
                        "status",
                        "duration_seconds",
                        "remaining_seconds",
                        "cleanup_confirmed",
                    )
                },
            )
        else:
            emit(event, **fields)
