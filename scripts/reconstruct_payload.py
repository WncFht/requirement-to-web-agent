"""Reconstruct recorded messages for attempt N (redacted and image-elided by default).

Usage: python scripts/reconstruct_payload.py <output-dir>/.arc_adapter/payloads.jsonl <request-number>
Keep prefix_len messages, then append the delta on every line up to N. These are
pre-LiteLLM messages, not the complete HTTP body or its normalized wire encoding.
"""

import json
import sys
from pathlib import Path

log, want = Path(sys.argv[1]), int(sys.argv[2])
messages = []
for line in log.read_text(encoding="utf-8").splitlines():
    record = json.loads(line)
    if record["prefix_len"] < len(messages):  # full-snapshot fallback: reset prefix
        messages = messages[: record["prefix_len"]]
    messages.extend(record["append"])
    if record["request"] == want:
        print(
            json.dumps(
                {"request": want, "messages": messages}, ensure_ascii=False, indent=2
            )
        )
        break
else:
    raise SystemExit(f"request {want} not found in {log}")
