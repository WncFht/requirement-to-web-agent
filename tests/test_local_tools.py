"""Supported engine protocol: real filesystem/process boundaries, no paid API calls."""

import hashlib
import json
import os
import shlex
import signal
import socket
import sys
import time

import pytest

from minisweagent.agents.default import DefaultAgent
from minisweagent.budget import Deadline, BudgetExceeded
from minisweagent.environments.local import LocalEnvironment
from minisweagent.exceptions import FormatError
from minisweagent.models.litellm_model import LitellmModel
from minisweagent.services import cleanup_services, live, start, stop


def action(name, **arguments):
    return {"name": name, "arguments": arguments, "tool_call_id": f"call-{name}"}


@pytest.fixture
def env(tmp_path):
    instance = LocalEnvironment(deadline=Deadline(10), cwd=str(tmp_path))
    yield instance
    instance.close()


def test_file_tools_atomic_edit_and_stale(env, tmp_path):
    path = tmp_path / "new/child.txt"
    created = env.execute(
        action("write", path=str(path), content="alpha\nbeta\ngamma\n")
    )
    assert created["returncode"] == 0 and path.exists()
    read = env.execute(action("read", path=str(path), offset=2, limit=1))
    assert read["output"] == "2: beta\n" and read["sha256"] == created["sha256"]
    changed = env.execute(
        action(
            "edit",
            path=str(path),
            expected_sha256=read["sha256"],
            replacements=[{"old": "alpha", "new": "A"}, {"old": "gamma", "new": "G"}],
        )
    )
    assert (
        changed["returncode"] == 0
        and "-alpha" in changed["output"]
        and "+A" in changed["output"]
    )
    assert path.read_text() == "A\nbeta\nG\n"
    stale = env.execute(
        action(
            "edit",
            path=str(path),
            expected_sha256=read["sha256"],
            replacements=[{"old": "beta", "new": "B"}],
        )
    )
    assert stale["status"] == "failed" and "Stale" in stale["exception_info"]
    assert path.read_text() == "A\nbeta\nG\n"
    overwrite = env.execute(action("write", path=str(path), content="lost update"))
    assert overwrite["status"] == "failed" and path.read_text() == "A\nbeta\nG\n"


@pytest.mark.parametrize(
    "text,replacements",
    [
        ("a a", [{"old": "a", "new": "b"}]),
        ("abc", [{"old": "missing", "new": "b"}]),
        ("abcdef", [{"old": "abc", "new": "X"}, {"old": "cde", "new": "Y"}]),
        ("aaa", [{"old": "aa", "new": "X"}]),
    ],
)
def test_edit_validates_entire_batch_before_writing(env, tmp_path, text, replacements):
    path = tmp_path / "source"
    path.write_text(text)
    result = env.execute(
        action(
            "edit",
            path="source",
            expected_sha256=hashlib.sha256(text.encode()).hexdigest(),
            replacements=replacements,
        )
    )
    assert result["status"] == "failed" and path.read_text() == text


def test_atomic_write_failure_and_concurrent_change(env, tmp_path, monkeypatch):
    from minisweagent.environments import files as local

    path = tmp_path / "source"
    path.write_text("original")
    digest = hashlib.sha256(path.read_bytes()).hexdigest()

    def fail(*args):
        raise OSError("disk replacement failed")

    with monkeypatch.context() as patch:
        patch.setattr(local.os, "replace", fail)
        result = env.execute(
            action("write", path="source", content="new", expected_sha256=digest)
        )
    assert result["status"] == "failed" and path.read_text() == "original"
    assert sorted(p.name for p in tmp_path.iterdir()) == ["source"]
    fsync = local.os.fsync

    def change(fd):
        fsync(fd)
        path.write_text("external change")

    monkeypatch.setattr(local.os, "fsync", change)
    result = env.execute(
        action("write", path="source", content="new", expected_sha256=digest)
    )
    assert result["status"] == "failed" and path.read_text() == "external change"


def test_inherited_stdout_does_not_wait_for_background_child(env, tmp_path):
    pidfile = tmp_path / "child.pid"
    sentinel = tmp_path / "survived"
    child = f'import time; from pathlib import Path; time.sleep(1.2); Path({str(sentinel)!r}).write_text("bad")'
    command = f"{shlex.join([sys.executable, '-c', child])} & echo $! > {pidfile}; echo foreground"
    began = time.monotonic()
    result = env.execute(action("bash", command=command, timeout=5))
    assert time.monotonic() - began < 1.1
    assert result["status"] == "exited" and result["returncode"] == 0
    assert "foreground" in result["output"]
    time.sleep(1.25)
    assert not sentinel.exists()


def test_large_output_is_bounded_with_complete_log(env, tmp_path):
    result = env.execute(
        action("bash", command=shlex.join([sys.executable, "-c", 'print("x"*100000)']))
    )
    assert result["returncode"] == 0 and result["output_truncated"] is True
    assert len(result["output"]) < 21000
    assert (tmp_path / result["log_path"]).stat().st_size == 100001


def test_signal_exit_and_timeout_keep_distinct_results(env):
    signalled = env.execute(action("bash", command="kill -TERM $$"))
    assert (
        signalled["returncode"] == -signal.SIGTERM and signalled["status"] == "exited"
    )
    began = time.monotonic()
    timed = env.execute(action("bash", command="trap '' TERM; sleep 10", timeout=0.1))
    assert time.monotonic() - began < 1.5
    assert timed["status"] == "timeout" and timed["returncode"] != 0


def port():
    with socket.socket() as stream:
        stream.bind(("127.0.0.1", 0))
        return stream.getsockname()[1]


def test_service_helper_real_cli_start_status_stop(env, tmp_path):
    from minisweagent import package_dir

    helper = package_dir / "services.py"
    server_port = port()
    url = f"http://127.0.0.1:{server_port}/"
    command = shlex.join(
        [
            sys.executable,
            str(helper),
            "start",
            "web",
            "--url",
            url,
            "--timeout",
            "5",
            "--",
            sys.executable,
            "-m",
            "http.server",
            str(server_port),
            "--bind",
            "127.0.0.1",
        ]
    )
    started = env.execute(action("bash", command=command, timeout=10))
    assert started["returncode"] == 0, started
    record = json.loads(started["output"])
    assert record["status"] == "ready" and live(record)
    status = env.execute(
        action(
            "bash", command=shlex.join([sys.executable, str(helper), "status", "web"])
        )
    )
    assert json.loads(status["output"])["healthy"] is True
    conflict = env.execute(action("bash", command=command))
    assert conflict["returncode"] == 1 and "already running" in conflict["output"]
    # A distinct service name must not mistake the existing listener for its own readiness.
    conflict = env.execute(
        action("bash", command=command.replace("start web ", "start other "))
    )
    assert conflict["returncode"] == 1 and "already in use" in conflict["output"]
    stopped = env.execute(
        action("bash", command=shlex.join([sys.executable, str(helper), "stop", "web"]))
    )
    assert json.loads(stopped["output"])["signalled"] is True
    assert not live(record)
    restarted = env.execute(action("bash", command=command))
    assert restarted["returncode"] == 0, restarted
    record = json.loads(restarted["output"])
    results = env.close()
    assert results[0]["signalled"] is True and not live(record)


def test_stale_service_never_signals_reused_pid(tmp_path):
    record = {"run_id": "run", "pid": os.getpid(), "identity": "wrong-start-identity"}
    assert stop(record) == {
        "status": "stale",
        "signalled": False,
        "cleanup_confirmed": None,
    }
    (tmp_path / "web.json").write_text(json.dumps(record))
    assert cleanup_services(tmp_path, "another-run") == []
    assert cleanup_services(tmp_path, "run")[0]["signalled"] is False


def test_service_failed_health_and_registration_are_cleaned(tmp_path, monkeypatch):
    import minisweagent.services as services

    path = tmp_path / "web.json"
    url = f"http://127.0.0.1:{port()}/"
    command = [sys.executable, "-c", "import time; time.sleep(10)"]
    with pytest.raises(TimeoutError, match="Readiness failed"):
        start(path, "web", command, url, 0.15, "run")
    record = json.loads(path.read_text())
    assert record["status"] == "failed" and not live(record)
    real_save = services.save
    seen = []

    def fail_save(path, record):
        seen.append(record.copy())
        raise OSError("cannot register")

    monkeypatch.setattr(services, "save", fail_save)
    with pytest.raises(OSError, match="cannot register"):
        start(path, "web", command, url, 1, "run")
    assert seen and not live(seen[0])
    monkeypatch.setattr(services, "save", real_save)
    with pytest.raises(RuntimeError, match="exited"):
        start(path, "web", [sys.executable, "-c", "raise SystemExit(9)"], url, 1, "run")


def response(content="Done", finish="stop", calls=None):
    import litellm

    return litellm.ModelResponse(
        choices=[
            {
                "index": 0,
                "finish_reason": finish,
                "message": {
                    "role": "assistant",
                    "content": content,
                    "tool_calls": calls,
                },
            }
        ],
        usage={"prompt_tokens": 2, "completion_tokens": 1, "total_tokens": 3},
    )


def model(monkeypatch, result, env):
    import litellm

    monkeypatch.setattr(litellm, "completion", lambda **kwargs: result)
    return LitellmModel(
        deadline=env.deadline,
        tools=env.tools,
        model_name="openai/local",
        cost_tracking="ignore_errors",
    )


@pytest.mark.parametrize(
    "content,finish",
    [
        ("Done", "length"),
        ("", "stop"),
        ("No", "content_filter"),
        ("Done", "tool_calls"),
    ],
)
def test_invalid_response_cannot_complete(monkeypatch, env, content, finish):
    instance = model(monkeypatch, response(content, finish), env)
    with pytest.raises(FormatError) as caught:
        instance.query([{"role": "user", "content": "work"}])
    assert "response" in caught.value.messages[0]["extra"]


def test_final_reply_and_real_tool_schema(monkeypatch, env):
    import litellm

    received = []

    def completion(**kwargs):
        received.append(kwargs)
        return response("Verified the final source")

    monkeypatch.setattr(litellm, "completion", completion)
    agent = DefaultAgent(
        LitellmModel(
            deadline=env.deadline,
            tools=env.tools,
            model_name="openai/local",
            cost_tracking="ignore_errors",
        ),
        env,
        deadline=env.deadline,
        system_template="System",
        instance_template="{{task}}",
    )
    assert agent.run("task")["exit_status"] == "Submitted"
    assert [tool["function"]["name"] for tool in received[0]["tools"]] == [
        "bash",
        "read",
        "write",
        "edit",
    ]
    assert received[0]["num_retries"] == 0 and 0 < received[0]["timeout"] < 10


def test_retry_sleep_and_tools_share_deadline(monkeypatch, env):
    import litellm

    attempts = []

    def fail(**kwargs):
        attempts.append(kwargs)
        raise RuntimeError("temporary gateway failure")

    monkeypatch.setattr(litellm, "completion", fail)
    instance = LitellmModel(
        deadline=env.deadline,
        tools=env.tools,
        model_name="openai/local",
        cost_tracking="ignore_errors",
    )
    instance.deadline = env.deadline = Deadline(0.2, reserve=0.02)
    began = time.monotonic()
    with pytest.raises(BudgetExceeded):
        instance.query([{"role": "user", "content": "work"}])
    assert len(attempts) == 1 and attempts[0]["timeout"] <= 0.18
    assert time.monotonic() - began < 0.6
    with pytest.raises(BudgetExceeded):
        env.execute(action("write", path="too-late", content="should not exist"))
    assert not (env.root / "too-late").exists()


def test_prior_result_persisted_when_next_action_is_interrupted(
    monkeypatch, env, tmp_path
):
    instance = model(monkeypatch, response(), env)
    output = tmp_path / "trajectory.json"
    agent = DefaultAgent(
        instance,
        env,
        deadline=env.deadline,
        system_template="System",
        instance_template="{{task}}",
        output_path=output,
    )
    original = env.execute
    count = 0

    def execute(call):
        nonlocal count
        count += 1
        if count == 2:
            # The first observation is on disk before the second side effect begins.
            saved = json.loads(output.read_text())
            assert saved["messages"][-1]["extra"]["status"] == "written"
            raise RuntimeError("second interrupted")
        return original(call)

    monkeypatch.setattr(env, "execute", execute)
    calls = [
        action("write", path="first", content="saved"),
        action("write", path="second", content="lost"),
        action("write", path="third", content="not run"),
    ]
    message = {"role": "assistant", "content": None, "extra": {"actions": calls}}
    agent.add_messages(message)
    with pytest.raises(RuntimeError, match="second interrupted"):
        agent.execute_actions(message)
    saved = json.loads(output.read_text())
    assert [m["extra"]["status"] for m in saved["messages"][1:]] == [
        "written",
        "unknown",
        "not_executed",
    ]
    assert (tmp_path / "first").read_text() == "saved" and not (
        tmp_path / "second"
    ).exists()


def test_observer_failure_never_replays_model_or_tool(monkeypatch, env, tmp_path):
    import litellm

    count = 0

    def broken_observer(event, **fields):
        raise OSError("audit disk unavailable")

    def completion(**kwargs):
        nonlocal count
        count += 1
        return response("Done")

    monkeypatch.setattr(litellm, "completion", completion)
    instance = LitellmModel(
        deadline=env.deadline,
        tools=env.tools,
        model_name="openai/local",
        cost_tracking="ignore_errors",
        observer=broken_observer,
    )
    assert (
        instance.query([{"role": "user", "content": "work"}])["extra"]["finished"]
        is True
    )
    assert count == 1
    env.observer = broken_observer
    result = env.execute(action("write", path="source", content="once"))
    assert result["status"] == "written" and (tmp_path / "source").read_text() == "once"


@pytest.mark.parametrize("failure", ["exception", "interrupt"])
def test_run_always_cleans_managed_services(monkeypatch, env, tmp_path, failure):
    from minisweagent import package_dir

    helper = package_dir / "services.py"
    server_port = port()
    started = env.execute(
        action(
            "bash",
            command=shlex.join(
                [
                    sys.executable,
                    str(helper),
                    "start",
                    "web",
                    "--url",
                    f"http://127.0.0.1:{server_port}/",
                    "--timeout",
                    "5",
                    "--",
                    sys.executable,
                    "-m",
                    "http.server",
                    str(server_port),
                    "--bind",
                    "127.0.0.1",
                ]
            ),
        )
    )
    assert started["returncode"] == 0, started
    record = json.loads(started["output"])
    instance = model(monkeypatch, response(), env)

    def fail(*args, **kwargs):
        if failure == "interrupt":
            raise KeyboardInterrupt
        raise RuntimeError("model failed")

    monkeypatch.setattr(instance, "query", fail)
    output = tmp_path / "trajectory.json"
    agent = DefaultAgent(
        instance,
        env,
        deadline=env.deadline,
        system_template="System",
        instance_template="{{task}}",
        output_path=output,
    )
    if failure == "exception":
        with pytest.raises(RuntimeError, match="model failed"):
            agent.run("work")
    else:
        assert agent.run("work")["exit_status"] == "UserInterruption"
    assert not live(record)
    assert (
        json.loads(output.read_text())["info"]["service_cleanup"][0]["signalled"]
        is True
    )


def test_budget_exhaustion_marks_unstarted_calls(monkeypatch, env, tmp_path):
    instance = model(monkeypatch, response(), env)
    agent = DefaultAgent(
        instance,
        env,
        deadline=env.deadline,
        system_template="System",
        instance_template="{{task}}",
    )
    env.deadline = Deadline(0.01, reserve=0)
    time.sleep(0.02)
    message = {
        "role": "assistant",
        "content": None,
        "extra": {"actions": [action("write", path="a", content="b")]},
    }
    agent.add_messages(message)
    with pytest.raises(BudgetExceeded):
        agent.execute_actions(message)
    assert (
        agent.messages[-1]["extra"]["status"] == "not_executed"
        and not (tmp_path / "a").exists()
    )


def test_tool_protocol_rejects_unknown_arguments_before_execution(monkeypatch, env):
    instance = model(
        monkeypatch,
        response(
            finish="tool_calls",
            calls=[
                {
                    "id": "bad",
                    "type": "function",
                    "function": {
                        "name": "bash",
                        "arguments": json.dumps(
                            {"command": "touch x", "invented": True}
                        ),
                    },
                }
            ],
        ),
        env,
    )
    instance.tools = env.tools
    message = instance.query([{"role": "user", "content": "work"}])
    result = env.execute(message["extra"]["actions"][0])
    assert result["status"] == "failed"
    assert "invented" in result["exception_info"]
    assert not (env.root / "x").exists()


def test_service_helper_command_timeout_cleans_detached_child(env):
    from minisweagent import package_dir

    server_port = port()
    command = shlex.join(
        [
            sys.executable,
            str(package_dir / "services.py"),
            "start",
            "slow",
            "--url",
            f"http://127.0.0.1:{server_port}/",
            "--timeout",
            "10",
            "--",
            sys.executable,
            "-c",
            "import time; time.sleep(10)",
        ]
    )
    result = env.execute(action("bash", command=command, timeout=0.6))
    assert result["status"] == "timeout"
    record = json.loads((env.services_dir / "slow.json").read_text())
    assert not live(record)


def test_bash_cancellation_cleans_group(env, monkeypatch, tmp_path):
    import subprocess

    original = subprocess.Popen.wait
    interrupted = False

    def wait(process, *args, **kwargs):
        nonlocal interrupted
        if not interrupted:
            interrupted = True
            raise KeyboardInterrupt
        return original(process, *args, **kwargs)

    monkeypatch.setattr(subprocess.Popen, "wait", wait)
    with pytest.raises(KeyboardInterrupt):
        env.execute(action("bash", command="sleep 10"))
    # The second wait belongs to bounded reaping after the cancellation.
    assert interrupted


def test_partial_temp_write_does_not_replace_source(env, tmp_path, monkeypatch):
    from minisweagent.environments import files as local

    path = tmp_path / "source"
    path.write_text("original")
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    original_fdopen = local.os.fdopen

    class PartialWriter:
        def __init__(self, fd, mode):
            self.stream = original_fdopen(fd, mode)

        def __enter__(self):
            return self

        def __exit__(self, *args):
            self.stream.close()

        def write(self, content):
            self.stream.write(content[:2])
            self.stream.flush()
            raise OSError("disk full mid-write")

    monkeypatch.setattr(local.os, "fdopen", PartialWriter)
    result = env.execute(
        action("write", path="source", content="new content", expected_sha256=digest)
    )
    assert result["status"] == "failed" and path.read_text() == "original"
    assert [p.name for p in tmp_path.iterdir()] == ["source"]
