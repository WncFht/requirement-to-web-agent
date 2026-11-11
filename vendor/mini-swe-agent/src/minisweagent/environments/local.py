"""Serial local tools with bounded command lifetimes and atomic file mutations."""

import difflib
import hashlib
import os
import platform
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from minisweagent.budget import Deadline
from minisweagent.events import notify
from minisweagent.exceptions import TimeExceeded
from minisweagent.services import cleanup_services, terminate_group
from minisweagent.tools import validate_arguments
from minisweagent.utils.serialize import recursive_merge


class LocalEnvironmentConfig(BaseModel):
    cwd: str = ""
    env: dict[str, str] = {}
    timeout: float = Field(default=300, gt=0)
    output_limit: int = Field(default=20000, ge=1000)


class LocalEnvironment:
    def __init__(self, *, config_class: type = LocalEnvironmentConfig, observer=None, **kwargs):
        self.config = config_class(**kwargs)
        self.observer = observer
        self.deadline = Deadline()
        self.root = Path(self.config.cwd or os.getcwd()).resolve()
        self.log_dir = self.root / ".agent" / "commands"
        self.services_dir = self.root / ".agent" / "services"
        self.run_id = os.urandom(16).hex()

    def execute(self, action: dict) -> dict[str, Any]:
        started = time.monotonic()
        try:
            self.deadline.limit(self.config.timeout)
        except TimeExceeded as exc:
            exc.execution_status = "not_executed"
            raise
        name = action["name"]
        notify(self.observer, "tool_start", tool=name, tool_call_id=action["tool_call_id"])
        try:
            args = validate_arguments(name, action["arguments"])
            output = self._bash(**args) if name == "bash" else self._file(name, args)
        except (OSError, ValueError, UnicodeError) as exc:
            output = {
                "output": "",
                "returncode": None,
                "exception_info": str(exc),
                "status": "failed",
                "exception_type": type(exc).__name__,
            }
        output.setdefault("exception_info", "")
        output.update(
            duration_seconds=round(time.monotonic() - started, 3), remaining_seconds=self.deadline.remaining()
        )
        notify(self.observer, "tool_end", tool=name, tool_call_id=action["tool_call_id"], result=output)
        return output

    def _bash(self, command, timeout):
        timeout = self.deadline.limit(min(timeout, self.config.timeout))
        self.log_dir.mkdir(parents=True, exist_ok=True)
        fd, log = tempfile.mkstemp(prefix="bash-", suffix=".log", dir=self.log_dir)
        env = (
            os.environ
            | self.config.env
            | {
                "MINISWE_SERVICES_DIR": str(self.services_dir),
                "MINISWE_RUN_ID": self.run_id,
                "MINISWE_DEADLINE": str(self.deadline.end or ""),
                "MINISWE_RESERVE": str(self.deadline.reserve),
            }
        )
        reason = "exited"
        cleanup = None
        # A regular file decouples direct-child exit from descendants holding stdout open.
        # Read only the snapshot boundary below; descendants may otherwise still write.
        with os.fdopen(fd, "wb") as stream:
            process = subprocess.Popen(
                ["bash", "--noprofile", "--norc", "-o", "pipefail", "-c", command],
                cwd=self.root,
                env=env,
                stdin=subprocess.DEVNULL,
                stdout=stream,
                stderr=subprocess.STDOUT,
                start_new_session=True,
            )
            try:
                process.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                reason = "timeout"
            finally:
                # Foreground commands own their group, including children left after shell exit.
                # The service helper deliberately creates a separately registered session.
                cleanup = terminate_group(process.pid)
                try:
                    process.wait(timeout=0.5)
                except subprocess.TimeoutExpired:
                    cleanup = False
        size = Path(log).stat().st_size
        with open(log, "rb") as stream:
            limit = self.config.output_limit
            if size > limit:
                head = stream.read(limit // 2)
                stream.seek(max(0, size - limit // 2))
                data = head + b"\n[output truncated; full snapshot in log]\n" + stream.read(limit // 2)
            else:
                data = stream.read(size)
        return {
            "output": data.decode("utf-8", errors="replace"),
            "returncode": process.returncode,
            "status": reason,
            "exception_info": "Command timed out" if reason == "timeout" else "",
            "log_path": str(Path(log).relative_to(self.root)),
            "output_bytes": size,
            "output_truncated": size > self.config.output_limit,
            "output_complete": reason == "exited" and cleanup is True,
            "cleanup_confirmed": cleanup,
        }

    def _file(self, name, args):
        path = Path(args["path"])
        path = (path if path.is_absolute() else self.root / path).resolve()
        if name == "read":
            data = path.read_bytes()
            text = data.decode("utf-8")
            lines = text.splitlines(keepends=True)
            selected = lines[args["offset"] - 1 : args["offset"] - 1 + args["limit"]]
            output = "".join(f"{i}: {line}" for i, line in enumerate(selected, args["offset"]))
            if len(output) > self.config.output_limit:
                output = output[: self.config.output_limit] + "\n[truncated; use narrower line range]"
            return {
                "output": output,
                "returncode": 0,
                "status": "read",
                "sha256": hashlib.sha256(data).hexdigest(),
                "total_lines": len(lines),
            }
        original = path.read_bytes() if path.exists() else None
        digest = hashlib.sha256(original).hexdigest() if original is not None else None
        if args.get("expected_sha256") != digest:
            raise ValueError("Stale or missing SHA-256: read the current file before editing/overwriting")
        before = original.decode("utf-8") if original is not None else ""
        if name == "write":
            after = args["content"]
        else:
            spans = []
            for replacement in args["replacements"]:
                old = replacement["old"]
                start = before.find(old)
                if start < 0 or before.find(old, start + 1) >= 0:
                    raise ValueError("Each old text must match exactly once; reread and use a unique anchor")
                spans.append((start, start + len(old), replacement["new"]))
            spans.sort()
            if any(left[1] > right[0] for left, right in zip(spans, spans[1:])):
                raise ValueError("Replacement ranges overlap; no changes written")
            after = before
            for start, end, replacement in reversed(spans):
                after = after[:start] + replacement + after[end:]
        self.deadline.limit(0.001)
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, temp = tempfile.mkstemp(dir=path.parent)
        try:
            with os.fdopen(fd, "wb") as stream:
                stream.write(after.encode("utf-8"))
                stream.flush()
                os.fsync(stream.fileno())
            if original is not None:
                os.chmod(temp, path.stat().st_mode)
            # Recheck after preparation: do not knowingly replace a concurrently changed file.
            current = path.read_bytes() if path.exists() else None
            if current != original:
                raise ValueError("File changed while preparing mutation; reread before retrying")
            os.replace(temp, path)
        finally:
            Path(temp).unlink(missing_ok=True)
        diff = "".join(
            difflib.unified_diff(before.splitlines(True), after.splitlines(True), fromfile=str(path), tofile=str(path))
        )
        return {
            "output": diff[: self.config.output_limit],
            "returncode": 0,
            "status": "written",
            "output_truncated": len(diff) > self.config.output_limit,
            "sha256": hashlib.sha256(after.encode("utf-8")).hexdigest(),
        }

    def close(self):
        cleanup_end = time.monotonic() + max(0.1, self.deadline.reserve)
        return cleanup_services(self.services_dir, self.run_id, cleanup_end=cleanup_end)

    def get_template_vars(self, **kwargs):
        return recursive_merge(self.config.model_dump(), platform.uname()._asdict(), kwargs)

    def serialize(self):
        return {
            "info": {
                "config": {
                    "environment": self.config.model_dump(mode="json"),
                    "environment_type": f"{type(self).__module__}.{type(self).__name__}",
                }
            }
        }
