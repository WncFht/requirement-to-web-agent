"""Cross-component regressions for service ownership, image results and audit faults."""

import base64
import json
import os
import shlex
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest

from minisweagent import package_dir
from minisweagent.agents.default import DefaultAgent
from minisweagent.budget import BudgetExceeded, Deadline
from minisweagent.environments.local import LocalEnvironment
from minisweagent.models.litellm_model import LitellmModel
from minisweagent.services import identity, live
from minisweagent.tools import Arguments, Tool, tool_schemas
from progress import RunObserver


@pytest.fixture
def runtime(tmp_path):
    deadline = Deadline(15)
    env = LocalEnvironment(deadline=deadline, cwd=str(tmp_path))
    model = LitellmModel(
        deadline=deadline,
        tools=env.tools,
        model_name="openai/local",
        cost_tracking="ignore_errors",
    )
    yield env, model
    env.close()


def action(name, **arguments):
    return {"name": name, "arguments": arguments, "tool_call_id": name}


def test_image_read_is_not_text_truncated_or_json_escaped(runtime, tmp_path):
    env, model = runtime
    from PIL import Image

    # Poorly compressible image: base64 exceeds the 20KB text observation limit.
    image = Image.frombytes("RGB", (160, 160), os.urandom(160 * 160 * 3))
    path = tmp_path / "screenshot.png"
    image.save(path)
    call = action("read", path="screenshot.png")
    result = env.execute(call)
    assert result["returncode"] == 0 and len(result["images"][0]) > 20000
    message = model.format_observation_messages(
        {"extra": {"actions": [call]}}, [result]
    )[0]
    assert [part["type"] for part in message["content"]] == ["text", "image_url"]
    url = message["content"][1]["image_url"]["url"]
    assert base64.b64decode(url.split(",", 1)[1]) == path.read_bytes()
    metadata = json.loads(message["content"][0]["text"])
    assert "images" not in metadata and metadata["sha256"] == result["sha256"]
    assert message["extra"]["images"] == result["images"]


def test_result_text_has_one_encoding_and_preserves_markup(runtime):
    _, model = runtime
    call = action("read", path="source")
    raw = '<div name="保存">line\n</div> & \\ literal'
    output = {"output": raw, "returncode": 0, "exception_info": ""}
    message = model.format_observation_messages(
        {"extra": {"actions": [call]}}, [output]
    )[0]
    assert json.loads(message["content"][0]["text"])["output"] == raw
    assert "\\u003c" not in message["content"][0]["text"]


@pytest.mark.parametrize("filename", ["payloads.jsonl", "calls.jsonl"])
def test_attempt_ids_and_usage_survive_audit_write_failure(
    runtime, tmp_path, monkeypatch, filename
):
    import litellm

    env, model = runtime
    directory = tmp_path / "audit"
    directory.mkdir()
    observer = RunObserver(directory)
    model.observer = observer
    calls = []

    def complete(**kwargs):
        calls.append(kwargs)
        return litellm.ModelResponse(
            choices=[
                {
                    "finish_reason": "stop",
                    "message": {"role": "assistant", "content": "Done"},
                }
            ],
            usage={
                "prompt_tokens": len(calls),
                "completion_tokens": 1,
                "total_tokens": len(calls) + 1,
            },
        )

    monkeypatch.setattr(litellm, "completion", complete)
    model.query([{"role": "user", "content": "first"}])
    original = Path.open

    def broken(path, *args, **kwargs):
        if path.name == filename:
            raise OSError("injected audit failure")
        return original(path, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(Path, "open", broken)
        model.query([{"role": "user", "content": "second"}])
    model.query([{"role": "user", "content": "third"}])
    assert model.http_attempts == len(calls) == 3
    assert [record["request"] for record in observer.records] == [1, 2, 3]
    assert [record["usage"]["prompt_tokens"] for record in observer.records] == [
        1,
        2,
        3,
    ]
    assert len({id(record) for record in observer.records}) == 3
    # Start failure did not advance the saved prefix; the next delta repairs the history.
    if filename == "payloads.jsonl":
        deltas = [
            json.loads(line)
            for line in (directory / "payloads.jsonl").read_text().splitlines()
        ]
        assert [delta["request"] for delta in deltas] == [1, 3]
        assert (
            deltas[-1]["prefix_len"] == 0
            and deltas[-1]["append"][0]["content"] == "third"
        )


def wait_until(predicate, seconds=3):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if predicate():
            return
        time.sleep(0.02)
    assert predicate(), "condition did not become true before deadline"


@pytest.mark.parametrize("exit_method", ["normal", "signal"])
def test_service_owner_cleans_children_after_application_entry_exits(
    runtime, tmp_path, exit_method
):
    env, _ = runtime
    with socket.socket() as stream:
        stream.bind(("127.0.0.1", 0))
        port = stream.getsockname()[1]
    wrapper = tmp_path / "wrapper.py"
    wrapper.write_text("""import json, os, subprocess, sys, time
from pathlib import Path
child = subprocess.Popen([sys.executable, '-m', 'http.server', sys.argv[1], '--bind', '127.0.0.1'])
Path('entry.json').write_text(json.dumps({'pid': os.getpid(), 'child': child.pid}))
while not Path('exit').exists():
    time.sleep(.01)
""")
    command = shlex.join(
        [
            sys.executable,
            str(package_dir / "services.py"),
            "start",
            "wrapper",
            "--url",
            f"http://127.0.0.1:{port}/",
            "--timeout",
            "5",
            "--",
            sys.executable,
            str(wrapper),
            str(port),
        ]
    )
    result = env.execute(action("bash", command=command))
    assert result["returncode"] == 0, result
    owner = json.loads(result["output"])
    entry = json.loads((tmp_path / "entry.json").read_text())
    assert owner["pid"] != entry["pid"] and live(owner)
    if exit_method == "normal":
        (tmp_path / "exit").touch()
    else:
        os.kill(entry["pid"], signal.SIGKILL)
    wait_until(lambda: identity(entry["child"]) is None)
    wait_until(lambda: not live(owner))
    # The retained group leader cleans the server before its own identity disappears.
    with socket.socket() as stream:
        assert stream.connect_ex(("127.0.0.1", port)) != 0


def test_deadline_round_trip_does_not_reserve_twice():
    parent = Deadline(10, reserve=2)
    child = Deadline.from_work_end(str(parent.work_end))
    assert child.end == parent.work_end and child.reserve == 0
    assert abs(parent.limit(100) - child.limit(100)) < 0.01
    child.end = time.monotonic() - 1
    with pytest.raises(BudgetExceeded):
        child.limit(1)


def test_registry_drives_schema_validation_and_dispatch(runtime):
    env, model = runtime

    class Echo(Arguments):
        """Echo text."""

        text: str

    invoked = []

    def echo(text):
        invoked.append(text)
        return {"output": text, "returncode": 0}

    env.tools["echo"] = Tool(Echo, echo)
    schema = next(
        item["function"]
        for item in tool_schemas(model.tools)
        if item["function"]["name"] == "echo"
    )
    assert schema["parameters"]["required"] == ["text"]
    assert env.execute(action("echo", text="hello"))["output"] == "hello"
    assert env.execute(action("echo", text=123))["status"] == "failed"
    assert invoked == ["hello"]


def test_budget_exhaustion_is_time_exceeded_without_request(runtime, monkeypatch):
    env, model = runtime

    def unexpected_request(*args, **kwargs):
        pytest.fail("exhausted run must not call the model")

    monkeypatch.setattr(model, "query", unexpected_request)
    agent = DefaultAgent(
        model,
        env,
        deadline=env.deadline,
        system_template="system",
        instance_template="{{task}}",
    )
    env.deadline.end = time.monotonic() - 1
    result = agent.run("task")
    assert result["exit_status"] == "TimeExceeded"
    assert agent.n_calls == model.http_attempts == 0


def test_oversized_image_is_rejected_before_read(runtime, tmp_path):
    env, _ = runtime
    with (tmp_path / "large.png").open("wb") as stream:
        stream.truncate(5 * 1024 * 1024 + 1)
    result = env.execute(action("read", path="large.png"))
    assert result["status"] == "failed" and "images" not in result
    assert "resize" in result["exception_info"].lower()


def test_large_write_returns_receipt_and_edit_still_returns_diff(runtime, tmp_path):
    env, _ = runtime
    source = "const name = 'original';\n" * 3000
    result = env.execute(action("write", path="large.ts", content=source))
    assert (tmp_path / "large.ts").read_text() == source
    assert len(result["output"]) < 300 and not result["output_truncated"]
    assert result["bytes_written"] == len(source.encode())
    assert "const name" not in json.dumps(result)
    overwrite = env.execute(
        action(
            "write", path="large.ts", content="unique", expected_sha256=result["sha256"]
        )
    )
    edited = env.execute(
        action(
            "edit",
            path="large.ts",
            expected_sha256=overwrite["sha256"],
            replacements=[{"old": "unique", "new": "updated"}],
        )
    )
    assert "-unique" in edited["output"] and "+updated" in edited["output"]


@pytest.mark.skipif(os.name != "posix", reason="POSIX process states and groups")
def test_zombie_group_is_not_a_running_group():
    from minisweagent.services import group_exists, terminate_group

    pid = os.fork()
    if pid == 0:
        os.setsid()
        os._exit(0)
    try:
        # Deliberately keep this child unreaped, as minimal container PID 1 can do.
        def zombie():
            result = subprocess.run(
                ["ps", "-p", str(pid), "-o", "stat="], capture_output=True, text=True
            )
            return result.stdout.strip().startswith("Z")

        wait_until(zombie)
        try:
            os.killpg(pid, 0)  # Linux reports existence; macOS may deny zombie signals.
        except PermissionError:
            pass
        assert group_exists(pid) is False
        assert terminate_group(pid) is True
    finally:
        os.waitpid(pid, 0)


@pytest.mark.parametrize("output,code", [("", 1), ("", 0), ("invalid process data", 0)])
def test_group_query_failure_does_not_confirm_cleanup(monkeypatch, output, code):
    from minisweagent import services

    monkeypatch.setattr(services.os, "killpg", lambda *args: None)
    monkeypatch.setattr(
        services.subprocess,
        "run",
        lambda *args, **kwargs: subprocess.CompletedProcess([], code, output, ""),
    )
    assert services.group_exists(123) is True


def test_confirmed_service_stop_is_preserved_by_final_cleanup(runtime):
    env, _ = runtime
    with socket.socket() as stream:
        stream.bind(("127.0.0.1", 0))
        port = stream.getsockname()[1]
    helper = shlex.join([sys.executable, str(package_dir / "services.py")])
    command = f"{helper} start app --url http://127.0.0.1:{port}/ --timeout 5 -- {shlex.join([sys.executable, '-m', 'http.server', str(port), '--bind', '127.0.0.1'])}"
    assert env.execute(action("bash", command=command))["returncode"] == 0
    result = env.execute(action("bash", command=f"{helper} stop app"))
    stopped = json.loads(result["output"])
    assert stopped["status"] == "stopped" and stopped["cleanup_confirmed"] is True
    final = env.close()[0]
    assert final["status"] == "stopped" and final["cleanup_confirmed"] is True
    assert final["signalled"] is False
