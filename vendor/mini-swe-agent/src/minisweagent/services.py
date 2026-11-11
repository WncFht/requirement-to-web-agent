"""Managed self-test services. Stdlib-only; copied into generated projects as service.py.

Records belong to one run. PID start identity and group ownership are checked before signals.
This is process-group ownership, not containment of descendants that deliberately detach.
"""

import argparse
import json
import os
import re
import signal
import socket
import subprocess
import tempfile
import time
import urllib.request
from pathlib import Path
from urllib.parse import urlparse


def identity(pid):
    try:
        proc = Path(f"/proc/{pid}/stat")
        if proc.exists():
            fields = proc.read_text().rsplit(")", 1)[1].split()
            if fields[0] == "Z":
                return None
            return fields[19]
        result = subprocess.run(
            ["ps", "-p", str(pid), "-o", "lstart=", "-o", "stat="], capture_output=True, text=True, timeout=0.3
        )
        value = result.stdout.strip()
        return (
            value.rsplit(None, 1)[0]
            if result.returncode == 0 and value and not value.split()[-1].startswith("Z")
            else None
        )
    except (OSError, subprocess.TimeoutExpired):
        return None


def group_exists(pgid):
    try:
        os.killpg(pgid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True  # Existence is unknown; never report cleanup confirmed.


def terminate_group(pgid, grace=0.2):
    """Bounded TERM/KILL. False means group exit was not confirmed (e.g. zombies)."""
    try:
        os.killpg(pgid, signal.SIGTERM)
    except ProcessLookupError:
        return True
    except PermissionError:
        return False
    end = time.monotonic() + grace
    while time.monotonic() < end:
        if not group_exists(pgid):
            return True
        time.sleep(0.01)
    try:
        os.killpg(pgid, signal.SIGKILL)
    except ProcessLookupError:
        return True
    except PermissionError:
        return False
    end = time.monotonic() + grace
    while time.monotonic() < end:
        if not group_exists(pgid):
            return True
        time.sleep(0.01)
    return not group_exists(pgid)


def live(record):
    pid = record["pid"]
    try:
        return identity(pid) == record["identity"] and record["identity"] is not None and os.getpgid(pid) == pid
    except (ProcessLookupError, PermissionError):
        return False


def stop(record, grace=0.2):
    if not live(record):
        return {"status": "stale", "signalled": False, "cleanup_confirmed": None}
    confirmed = terminate_group(record["pid"], grace=grace)
    return {"status": "stopped" if confirmed else "stop_requested", "signalled": True, "cleanup_confirmed": confirmed}


def cleanup_services(directory, run_id, *, cleanup_end=None):
    results = []
    for path in sorted(Path(directory).glob("*.json")):
        try:
            record = json.loads(path.read_text())
            if record["run_id"] != run_id:
                continue
            if cleanup_end is not None and time.monotonic() >= cleanup_end:
                results.append({"name": path.stem, "status": "cleanup_budget_exhausted", "cleanup_confirmed": False})
                continue
            grace = min(0.2, max(0, (cleanup_end - time.monotonic()) / 2)) if cleanup_end else 0.2
            result = stop(record, grace=grace)
            record.update(result)
            save(path, record)
            results.append({"name": path.stem, **result})
        except (OSError, ValueError, KeyError) as exc:
            results.append({"name": path.stem, "status": "cleanup_error", "error": str(exc)})
    return results


def save(path, record):
    fd, temp = tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(fd, "w") as stream:
            json.dump(record, stream)
        os.replace(temp, path)
    finally:
        Path(temp).unlink(missing_ok=True)


def limit(requested):
    deadline = os.environ.get("MINISWE_DEADLINE")
    if deadline:
        requested = min(requested, float(deadline) - time.monotonic() - float(os.environ.get("MINISWE_RESERVE", "0")))
    if requested <= 0:
        raise TimeoutError("Run budget exhausted")
    return requested


def healthy(url, timeout=0.3):
    try:
        with urllib.request.urlopen(url, timeout=limit(timeout)) as response:
            return 200 <= response.status < 300
    except (OSError, TimeoutError):
        return False


def start(path, name, command, url, timeout, run_id):
    existing = json.loads(path.read_text()) if path.exists() else None
    if existing and live(existing):
        raise ValueError("Service name already running; stop it before restarting")
    parsed = urlparse(url)
    if parsed.scheme != "http" or parsed.hostname not in {"127.0.0.1", "localhost", "::1"}:
        raise ValueError("Readiness URL must be a local HTTP URL")
    try:
        with socket.create_connection((parsed.hostname, parsed.port or 80), timeout=limit(0.2)):
            raise ValueError("Readiness port already in use; choose a dedicated test port")
    except (TimeoutError, ConnectionRefusedError):
        pass
    end = time.monotonic() + limit(timeout)
    log = path.with_suffix(".log")
    process = None
    record = {"run_id": run_id, "name": name, "url": url, "log_path": str(log), "status": "starting"}
    try:
        with log.open("ab") as stream:
            process = subprocess.Popen(
                command,
                stdin=subprocess.DEVNULL,
                stdout=stream,
                stderr=subprocess.STDOUT,
                start_new_session=True,
                close_fds=True,
            )
        record.update(pid=process.pid, identity=identity(process.pid))
        if record["identity"] is None:
            raise RuntimeError("Service exited before registration; inspect its log")
        save(path, record)
        while time.monotonic() < end:
            limit(0.001)
            if process.poll() is not None:
                raise RuntimeError(f"Service exited with code {process.returncode}; inspect {log}")
            if healthy(url, min(0.3, max(0.001, end - time.monotonic()))) and live(record):
                record["status"] = "ready"
                save(path, record)
                return record
            time.sleep(min(0.05, max(0, end - time.monotonic())))
        raise TimeoutError(f"Readiness failed within {timeout}s; inspect {log}")
    except BaseException:
        if process is None:
            raise
        terminate_group(process.pid)
        try:
            process.wait(timeout=0.5)
        except subprocess.TimeoutExpired:
            pass
        record["status"] = "failed"
        try:
            save(path, record)
        except OSError:
            pass
        raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["start", "status", "stop"])
    parser.add_argument("name")
    parser.add_argument("--url")
    parser.add_argument("--timeout", type=float, default=30)
    # Options before '--' belong to the helper, everything after it is an exact argv.
    import sys

    raw = sys.argv[1:]
    split = raw.index("--") if "--" in raw else len(raw)
    args = parser.parse_args(raw[:split])

    def interrupted(signum, frame):
        raise KeyboardInterrupt("Service helper interrupted")

    signal.signal(signal.SIGTERM, interrupted)
    command = raw[split + 1 :]
    try:
        if not re.fullmatch(r"[A-Za-z0-9_-]+", args.name):
            raise ValueError("Use a simple service name with letters, digits, '_' or '-'")
        run_id = os.environ["MINISWE_RUN_ID"]
        directory = Path(os.environ["MINISWE_SERVICES_DIR"])
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / (args.name + ".json")
        if args.action == "start":
            if not command or not args.url or args.timeout <= 0:
                raise ValueError("start requires --url URL --timeout SECONDS -- executable arguments")
            result = start(path, args.name, command, args.url, args.timeout, run_id)
        else:
            record = json.loads(path.read_text())
            if record["run_id"] != run_id:
                raise ValueError("Service belongs to another run")
            if args.action == "stop":
                result = stop(record)
                record.update(result)
                save(path, record)
            else:
                running = live(record)
                result = {**record, "running": running, "healthy": healthy(record["url"]) if running else False}
        print(json.dumps(result))
        return 0
    except (OSError, ValueError, KeyError, RuntimeError, KeyboardInterrupt) as exc:
        print(json.dumps({"status": "failed", "error": str(exc)}))
        return 130 if isinstance(exc, KeyboardInterrupt) else 1


if __name__ == "__main__":
    raise SystemExit(main())
