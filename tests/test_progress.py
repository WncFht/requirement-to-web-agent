import base64
import hashlib
import json
import os
import signal
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("outcome", ["success", "disconnect", "terminate"])
def test_entry_live_progress(tmp_path, outcome):
    """A piped CLI must publish request-start before the local server responds."""
    released = threading.Event()
    received = []

    def response(request_id, command):
        return {
            "id": request_id,
            "object": "chat.completion",
            "created": 0,
            "model": "local",
            "choices": [
                {
                    "index": 0,
                    "finish_reason": "tool_calls",
                    "message": {
                        "role": "assistant",
                        "content": None,
                        "reasoning_content": "CANARY-REASONING",
                        "tool_calls": [
                            {
                                "id": f"call-{request_id}",
                                "type": "function",
                                "function": {
                                    "name": "bash",
                                    "arguments": json.dumps({"command": command}),
                                },
                            }
                        ],
                    },
                }
            ],
            "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
        }

    final = response("local-2", "unused")
    final["choices"][0]["finish_reason"] = "stop"
    final["choices"][0]["message"].pop("tool_calls")
    final["choices"][0]["message"]["content"] = "Completed local mock run."

    def file_calls(request_id, calls):
        result = response(request_id, "unused")
        result["choices"][0]["message"]["tool_calls"] = [
            {
                "id": f"{request_id}-{i}",
                "type": "function",
                "function": {"name": name, "arguments": json.dumps(args)},
            }
            for i, (name, args) in enumerate(calls)
        ]
        return result

    responses = [
        response("local-1", "ls -la"),
        file_calls(
            "files",
            [
                ("write", {"path": "tests/mock.txt", "content": "before"}),
                ("read", {"path": "tests/mock.txt"}),
                ("read", {"path": ".arc_requirements/reference/home.png"}),
            ],
        ),
        file_calls(
            "edit",
            [
                (
                    "edit",
                    {
                        "path": "tests/mock.txt",
                        "expected_sha256": hashlib.sha256(b"before").hexdigest(),
                        "replacements": [{"old": "before", "new": "after"}],
                    },
                )
            ],
        ),
        final,
    ]

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            received.append(
                json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            )
            assert released.wait(10), "stdout did not flush while model was pending"
            if outcome == "terminate":
                process.send_signal(signal.SIGTERM)
                self.close_connection = True
                return
            if outcome == "disconnect":
                self.close_connection = True
                return
            body = json.dumps(responses.pop(0)).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    src = tmp_path / "requirements"
    src.mkdir()
    (src / "requirements.yaml").write_text("id: ROOT\nchildren: []\n")
    (src / "reference").mkdir()
    (src / "reference" / "home.png").write_bytes(
        base64.b64decode(
            "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVQIHWP4z8DwHwAFgAI/ScL/nwAAAABJRU5ErkJggg=="
        )
    )
    env = dict(
        os.environ,
        OPENAI_API_KEY="CANARY_SECRET_123",
        OPENAI_BASE_URL=f"http://127.0.0.1:{server.server_port}/v1",
        MSWEA_MODEL_RETRY_STOP_AFTER_ATTEMPT="2",
        ARC_REQUEST_TIMEOUT="3",
        MSWEA_GLOBAL_CONFIG_DIR=str(tmp_path / "config"),
    )
    process = subprocess.Popen(
        [
            sys.executable,
            str(ROOT / "main.py"),
            str(src),
            "--output-dir",
            str(tmp_path / "output"),
            "--model",
            "local",
        ],
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    timer = threading.Timer(45, process.kill)
    timer.start()
    lines = []
    events = []
    events_data = []
    try:
        for line in process.stdout:
            lines.append(line)
            try:
                item = json.loads(line)
            except json.JSONDecodeError:
                continue
            if not isinstance(item, dict):
                continue
            event = item.get("event")
            if event:
                events.append(event)
                events_data.append(item)
            if event == "model_request_start":
                released.set()
        process.wait(timeout=5)
        assert released.is_set()
        text = "".join(lines)
        assert "CANARY_SECRET_123" not in text
        assert "engine_import_end" in events
        engine = next(
            item for item in events_data if item["event"] == "engine_import_end"
        )
        assert Path(engine["engine_source"]).is_relative_to(
            ROOT / "vendor/mini-swe-agent/src"
        )
        assert (
            engine["engine_upstream_commit"]
            == "a83fcae82d2a08f0ee0c688f9d137b3566c097f8"
        )
        assert "environment_check" in events
        arc = tmp_path / "output" / ".arc_adapter"
        calls = [
            json.loads(line) for line in (arc / "calls.jsonl").read_text().splitlines()
        ]
        if outcome == "terminate":
            assert process.returncode == 1, text
            summary = json.loads((arc / "run_summary.json").read_text())
            assert summary["status"] == "UserInterruption"
            assert len(calls) == 1 and calls[0]["error"]
            trajectory = json.loads((arc / "trajectory.json").read_text())
            assert trajectory["info"]["exit_status"] == "UserInterruption"
        elif outcome == "disconnect":
            assert process.returncode == 1
            assert events.count("model_request_start") == 2
            assert events.count("model_request_error") == 2
            assert events.index("model_request_error") < len(events) - 1 - events[
                ::-1
            ].index("model_request_start")
            assert "RemoteProtocolError" in text
            assert "Server disconnected" in text
            # Failed attempts: records carry the redacted cause chain, delta log exists.
            assert len(calls) == 2 and all(c["error"] for c in calls)
            deltas = [
                json.loads(line)
                for line in (arc / "payloads.jsonl").read_text().splitlines()
            ]
            assert len(deltas) == 2 and deltas[1]["append"] == []
        else:
            assert process.returncode == 0, text
            assert "model_request_end" in events
            assert "tool_start" in events
            assert "tool_end" in events
            # Successful attempts: token usage on stdout and in the per-attempt log.
            end = next(
                item for item in events_data if item["event"] == "model_request_end"
            )
            assert (
                end["usage"]["prompt_tokens"] == 1
                and end["usage"]["completion_tokens"] == 1
            )
            assert calls[0]["usage"] == end["usage"] and len(calls) == 4
            # Append-only delta log: fold of appends reconstructs each exact payload.
            deltas = [
                json.loads(line)
                for line in (arc / "payloads.jsonl").read_text().splitlines()
            ]
            assert len(deltas) == 4
            assert deltas[0]["prefix_len"] == 0 and [
                m["role"] for m in deltas[0]["append"]
            ] == ["system", "user"]
            assert deltas[1]["prefix_len"] == 2 and len(deltas[1]["append"]) == 2
            # Image data URLs are elided from audit artifacts by default (verifiable placeholders).
            first_line = (arc / "payloads.jsonl").read_text().splitlines()[0]
            assert (
                "base64,[elided sha256=" in first_line
                and "iVBORw0KGgo" not in first_line
            )
            tr_text = (arc / "trajectory.json").read_text()
            assert "iVBORw0KGgo" not in tr_text and "elided sha256=" in tr_text
            # Default transport policy replays reasoning byte-exact (passthrough).
            assert (
                "CANARY-REASONING"
                in (arc.parent / ".arc_adapter" / "trajectory.json").read_text()
            )
            assert any("CANARY-REASONING" in json.dumps(req) for req in received[1:])
            summary = json.loads((arc / "run_summary.json").read_text())
            build = json.loads((arc / "build_info.json").read_text())
            assert summary["build_info"]["source_sha256"] == build["source_sha256"]
            assert "build_info" in events
            assert summary["input_tokens"] == 4 and summary["output_tokens"] == 4
            assert summary["model_http_attempts"] == 4
            assert (arc.parent / "tests/mock.txt").read_text() == "after"
            trajectory = json.loads(tr_text)
            assert trajectory["trajectory_format"] == "mini-swe-agent-local-tools-2"
            assert [
                a["name"]
                for m in trajectory["messages"]
                for a in m.get("extra", {}).get("actions", [])
            ] == ["bash", "write", "read", "read", "edit"]
            wire_images = [
                part["image_url"]["url"]
                for message in received[2]["messages"]
                if isinstance(message.get("content"), list)
                for part in message["content"]
                if part["type"] == "image_url"
            ]
            # LiteLLM moves tool images into a marked user message after all tool replies.
            assert len(wire_images) == 2
            assert "base64,iVBORw0KGgo" in wire_images[-1]
            folded = []
            for delta, request in zip(deltas, received, strict=True):
                folded = folded[: delta["prefix_len"]] + delta["append"]
                from progress import elide_images
                from litellm.litellm_core_utils.prompt_templates.common_utils import (
                    hoist_images_from_tool_messages,
                )

                # LiteLLM omits null message fields during wire normalization.
                def omit_nulls(value):
                    if isinstance(value, dict):
                        return {
                            k: omit_nulls(v) for k, v in value.items() if v is not None
                        }
                    if isinstance(value, list):
                        return [omit_nulls(v) for v in value]
                    return value

                assert omit_nulls(
                    hoist_images_from_tool_messages(folded)
                ) == omit_nulls(
                    json.loads(elide_images(json.dumps(request["messages"])))
                )
        assert received
        assert len(received) == len(calls)  # No hidden SDK HTTP retries.
        assert [tool["function"]["name"] for tool in received[0]["tools"]] == [
            "bash",
            "read",
            "write",
            "edit",
        ]
    finally:
        timer.cancel()
        if process.poll() is None:
            process.kill()
        process.wait()
        server.shutdown()
        server.server_close()


def test_exception_redacts_secret(monkeypatch, capsys):
    import time
    from progress import failure

    monkeypatch.setenv("OPENAI_API_KEY", "CANARY_SECRET_456")
    try:
        try:
            raise OSError("transport CANARY_SECRET_456")
        except OSError as exc:
            raise RuntimeError("outer") from exc
    except RuntimeError as exc:
        failure("model_request_error", exc, time.monotonic())
    text = capsys.readouterr().out
    assert "CANARY_SECRET_456" not in text
    assert "[REDACTED]" in text and "OSError" in text and "RuntimeError" in text


def test_reasoning_transport_policy(monkeypatch):
    from minisweagent.models.litellm_model import LitellmModel

    history = [
        {"role": "system", "content": "s"},
        {
            "role": "assistant",
            "content": "x",
            "function_call": None,
            "reasoning_content": "CANARY-REASONING",
            "provider_specific_fields": {"reasoning_content": "CANARY-REASONING"},
        },
        {"role": "tool", "content": "out"},
    ]
    from minisweagent.budget import Deadline

    model = LitellmModel(deadline=Deadline(), tools={}, model_name="openai/local")
    # Default passthrough: upstream replay behavior, input list untouched.
    assert "CANARY-REASONING" in json.dumps(model._prepare_messages_for_api(history))
    # Explicit opt-in strip: copy-on-write, in-memory history keeps reasoning for audit.
    model.config.reasoning_transport = "strip"
    cleaned = model._prepare_messages_for_api(history)
    assert "CANARY-REASONING" not in json.dumps(cleaned)
    assert history[1]["reasoning_content"] == "CANARY-REASONING"
    assert cleaned[1]["function_call"] is None
