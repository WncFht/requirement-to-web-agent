"""Parse the local tool protocol and format one observation per executed call."""

import json
import time

from minisweagent.exceptions import FormatError


def parse_toolcall_actions(tool_calls, tools):
    actions = []
    seen = set()
    for call in tool_calls:
        try:
            if not call.id or call.id in seen:
                raise ValueError("Tool call IDs must be nonempty and unique")
            seen.add(call.id)
            if call.function.name not in tools:
                raise ValueError(f"Unknown tool {call.function.name!r}")
            arguments = json.loads(call.function.arguments)
            if not isinstance(arguments, dict):
                raise ValueError("Tool arguments must be a JSON object")
        except (ValueError, TypeError) as exc:
            raise FormatError(
                {
                    "role": "user",
                    "content": f"Invalid tool call: {exc}. Reread its schema and retry.",
                    "extra": {"interrupt_type": "FormatError"},
                }
            ) from exc
        actions.append({"name": call.function.name, "arguments": arguments, "tool_call_id": call.id})
    return actions


def format_toolcall_observation_messages(*, actions, outputs):
    results = []
    for action, output in zip(actions, outputs, strict=True):
        text = {key: value for key, value in output.items() if key != "images"}
        content = [{"type": "text", "text": json.dumps(text, ensure_ascii=False)}]
        content += [{"type": "image_url", "image_url": {"url": url}} for url in output.get("images", [])]
        results.append(
            {
                "role": "tool",
                "tool_call_id": action["tool_call_id"],
                "content": content,
                "extra": {**output, "timestamp": time.time()},
            }
        )
    return results
