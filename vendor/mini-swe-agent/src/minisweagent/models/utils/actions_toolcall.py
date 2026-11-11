"""Parse the local tool protocol and format one observation per executed call."""

import json
import time

from jinja2 import StrictUndefined, Template

from minisweagent.exceptions import FormatError
from minisweagent.models.utils.openai_multimodal import expand_multimodal_content
from minisweagent.tools import validate_arguments


def parse_toolcall_actions(tool_calls):
    actions = []
    seen = set()
    for call in tool_calls:
        try:
            if not call.id or call.id in seen:
                raise ValueError("Tool call IDs must be nonempty and unique")
            seen.add(call.id)
            arguments = validate_arguments(call.function.name, json.loads(call.function.arguments))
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


def format_toolcall_observation_messages(
    *, actions, outputs, observation_template, template_vars=None, multimodal_regex=""
):
    results = []
    for action, output in zip(actions, outputs, strict=True):
        content = Template(observation_template, undefined=StrictUndefined).render(
            output=output, **(template_vars or {})
        )
        msg = {
            "role": "tool",
            "tool_call_id": action["tool_call_id"],
            "content": content,
            "extra": {**output, "timestamp": time.time()},
        }
        if multimodal_regex:
            msg = expand_multimodal_content(msg, pattern=multimodal_regex)
        results.append(msg)
    return results
