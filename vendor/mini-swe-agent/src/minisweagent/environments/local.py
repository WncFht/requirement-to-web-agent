"""Serial local tools with bounded command lifetimes and atomic file mutations."""

import os
import platform
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from minisweagent.budget import Deadline, BudgetExceeded
from minisweagent.events import notify
from minisweagent.services import cleanup_services, terminate_group
from minisweagent.tools import Bash, Read, Write, Edit, Tool
from minisweagent.environments.files import FileTools
from minisweagent.utils.serialize import recursive_merge


class LocalEnvironmentConfig(BaseModel):
    cwd: str = ""
    env: dict[str, str] = {}
    timeout: float = Field(default=300, gt=0)
    output_limit: int = Field(default=20000, ge=1000)


class LocalEnvironment:
    def __init__(self, *, deadline: Deadline, config_class: type = LocalEnvironmentConfig, observer=None, **kwargs):
        self.config = config_class(**kwargs)
        self.observer = observer
        self.deadline = deadline
        self.root = Path(self.config.cwd or os.getcwd()).resolve()
        self.log_dir = self.root / ".agent" / "commands"
        self.services_dir = self.root / ".agent" / "services"
        self.run_id = os.urandom(16).hex()
        files = FileTools(self.root, deadline, self.config.output_limit)
        self.tools = {
            tool.parameters.__name__.lower(): tool
            for tool in (
                Tool(Bash, self._bash),
                Tool(Read, files.read),
                Tool(Write, files.write),
                Tool(Edit, files.edit),
            )
        }

    def execute(self, action: dict) -> dict[str, Any]:
        started = time.monotonic()
        try:
            self.deadline.limit(self.config.timeout)
        except BudgetExceeded as exc:
            exc.execution_status = "not_executed"
            raise
        name = action["name"]
        notify(self.observer, "tool_start", tool=name, tool_call_id=action["tool_call_id"])
        try:
            tool = self.tools[name]
            args = tool.parameters.model_validate(action["arguments"]).model_dump()
            output = tool.handler(**args)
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
                "MINISWE_WORK_END": str(self.deadline.work_end or ""),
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
                # A killed helper may not finish cleaning its separate service group.
                # Completed starts are ready; only abandoned pending starts belong here.
                service_cleanup = cleanup_services(
                    self.services_dir,
                    self.run_id,
                    statuses={"starting"},
                    cleanup_end=time.monotonic() + max(0.1, self.deadline.reserve),
                )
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
            "service_cleanup": service_cleanup,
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
