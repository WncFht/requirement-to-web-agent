"""Check explicit UI contracts from the public requirements in a browser."""

import hashlib
import json
import os
import re
import signal
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RECORD = re.compile(r"<check_record>([^\n]*)</check_record>")
CONTROL = r'"([^"{}]+)"\s*\(role=([a-z]+)\)'
ENTRY_STEP = re.compile(r"^Open (?:/\s|the application entry\b)", re.I)
ENTRY_DESCRIPTION = re.compile(r"^Opening the application\b[^.]+\.", re.I)
OPEN_DIALOG = re.compile(r"^Clicking " + CONTROL + r" opens " + CONTROL + r", where users enter ([^.]+)\.", re.I)


def collect_checks(requirements):
    """Compile direct entry and dialog checks. Each case keeps its public scenario ID."""
    cases = {}
    entry_controls = set()
    dialog_candidates = []

    def visit(requirement):
        description = requirement.get("description", {})
        text = description.get("text", "") if isinstance(description, dict) else ""
        paragraph = " ".join(text.split("\n\n", 1)[0].split()) if isinstance(text, str) else ""
        controls = re.findall(CONTROL, paragraph)
        for scene in requirement.get("scenarios") or []:
            case_id = scene.get("id") or f'{requirement.get("id", "scenario")}: {scene.get("name", "")}'
            if case_id in cases:
                raise ValueError(f"Duplicate scenario ID: {case_id}")
            rules = cases[case_id] = []
            steps = scene.get("steps") or []
            if not steps:
                continue
            step = steps[0]
            when = " ".join((step.get("When") or "").split())
            then = " ".join((step.get("Then") or "").split())
            if ENTRY_STEP.match(when) and (entry := ENTRY_DESCRIPTION.match(paragraph)):
                entry_controls.update(controls)
                # Explicit name and role followed by a visibility assertion in the entry scenario.
                if re.search(r"\b(?:visible|displays)\b", then, re.I):
                    for name, role in re.findall(CONTROL, entry.group()):
                        if re.search(r"(?<!\w)" + re.escape(name) + r"(?!\w)", then):
                            rules.append({"kind": "visible", "name": name, "role": role})
                navigation = {name for name, role in re.findall(CONTROL, when) if role == "navigation"}
                if len(navigation) == 1:
                    for name, role in dict.fromkeys(controls):
                        current = re.search(r"(?<!\w)" + re.escape(name) + r" reports current=(true|false)\b", then)
                        if current:
                            rules.append({"kind": "current", "name": name, "role": role,
                                          "navigation": next(iter(navigation)), "value": current[1]})
            dialog = OPEN_DIALOG.match(paragraph)
            if dialog and when.startswith(f'Click "{dialog.group(1)}"') and f'"{dialog.group(3)}"' in when:
                dialog_candidates.append((case_id, dialog.groups()))
        for child in requirement.get("children") or []:
            visit(child)

    visit(requirements)
    for case_id, (trigger, trigger_role, dialog, dialog_role, fields) in dialog_candidates:
        fields = re.findall(CONTROL, fields)
        if (trigger, trigger_role) in entry_controls and dialog_role == "dialog" and fields:
            cases[case_id].append({"kind": "dialog", "trigger": trigger, "trigger_role": trigger_role,
                                   "name": dialog, "fields": fields})
    return cases


def write_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def run_command(args, cwd, timeout, **kwargs):
    with subprocess.Popen(
        args, cwd=cwd, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        start_new_session=True, **kwargs,
    ) as process:
        try:
            output, _ = process.communicate(timeout=max(0.1, timeout))
        except subprocess.TimeoutExpired:
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            output, _ = process.communicate()
            return 124, output + "\nAcceptance command timed out."
        return process.returncode, output


class Acceptance:
    def __init__(self, cwd, cases, deadline):
        self.cwd = cwd
        self.cases = cases
        self.deadline = deadline
        self.folder = cwd / ".arc_adapter"
        self.attempts = []
        self.results = {}
        self.feedback_given = False

    def report(self, executed=None):
        results = {}
        for key, item in self.cases.items():
            results[key] = {"status": "not_run", "checks": [rule["kind"] for rule in item]}
        if executed is not None:
            self.results = executed
        for key, item in self.results.items():
            results[key].update(item)
        counts = {status: sum(item["status"] == status for item in results.values())
                  for status in ("passed", "failed", "blocked", "not_run")}
        self_checks = self.read_self_checks()
        self_counts = {status: sum(item["status"] == status for item in self_checks.values())
                       for status in ("passed", "failed", "blocked", "not_run")}
        supported = sum(bool(rules) for rules in self.cases.values())
        report = {"counts": counts, "scenarios": results, "self_checks": self_checks,
                  "self_check_counts": self_counts,
                  "independent_coverage": {"total": len(self.cases), "supported": supported,
                                           "unsupported": len(self.cases) - supported},
                  "attempts": self.attempts}
        write_json(self.folder / "acceptance.json", report)
        return report

    def read_self_checks(self):
        records = {key: {"status": "not_run"} for key in self.cases}
        ledger = self.cwd / ".agent/checks.jsonl"
        if ledger.is_file():
            for line in ledger.read_text(encoding="utf-8").splitlines():
                try:
                    check = json.loads(line)
                except ValueError:
                    continue
                if str(ROOT / "scripts/browser_acceptance.cjs") in check.get("command", []):
                    continue
                for key, item in check.get("case_results", {}).items():
                    if key in records:
                        records[key] = {**item, "check_id": check["check_id"]}
        return records

    def verify(self):
        checks = {key: rules for key, rules in self.cases.items() if rules}
        if not checks:
            return self.report()
        attempt = {"number": len(self.attempts) + 1}
        self.attempts.append(attempt)
        # Run the same checks against both builds.
        payload = json.dumps(checks, ensure_ascii=False)
        attempt["checks_sha256"] = hashlib.sha256(payload.encode()).hexdigest()
        def remaining():
            return min(self.deadline - time.monotonic(), 90)

        environment = {key: value for key, value in os.environ.items() if key != "OPENAI_API_KEY"}
        code, output = run_command(["npm", "run", "build"], self.cwd, remaining(), env=environment)
        log = self.folder / f"acceptance-{attempt['number']}.log"
        log.write_text(output, encoding="utf-8")
        attempt.update(log=log.name, build_exit_code=code)
        if code:
            error = "Acceptance build failed. Inspect " + log.name + "\n" + output[-1300:]
            return self.report({key: {"status": "blocked", "error": error} for key in checks})
        dist = hashlib.sha256()
        for component in ("backend", "frontend"):
            for asset in sorted((self.cwd / component / "dist").rglob("*")):
                if asset.is_file():
                    dist.update(asset.relative_to(self.cwd).as_posix().encode() + b"\0")
                    dist.update(hashlib.sha256(asset.read_bytes()).digest())
        attempt["dist_sha256"] = dist.hexdigest()
        command = [sys.executable, str(ROOT / "web_template/scripts/run_check.py")]
        for key in checks:
            command += ["--case", key]
        command += ["--", "node", str(ROOT / "scripts/browser_acceptance.cjs")]
        code, output = run_command(
            command, self.cwd, remaining(),
            env={**environment, "ARC_BROWSER_CHECKS": payload},
        )
        with log.open("a", encoding="utf-8") as stream:
            stream.write(output)
        attempt["browser_exit_code"] = code
        documents = RECORD.findall(output)
        if not documents:
            return self.report({key: {"status": "blocked", "error": output[-1000:]} for key in checks})
        record = json.loads(documents[-1])
        attempt["check_id"] = record["check_id"]
        executed = record["case_results"]
        if code:
            for item in executed.values():
                if item["status"] == "not_run":
                    item.update(status="blocked", error=f"Browser checks did not complete. Inspect {log.name}.")
        attempt["case_results"] = executed
        return self.report(executed)

    def submission_feedback(self):
        if not self.cases or self.deadline - time.monotonic() < 10:
            return None
        report = self.verify()
        if self.feedback_given:
            return None
        build_failed = bool(self.attempts and self.attempts[-1]["build_exit_code"] != 0)
        failures = [f"{key}: {item.get('error', '')[:750]}" for key, item in report["scenarios"].items()
                    if item["status"] == "failed" or (build_failed and item["status"] == "blocked")]
        incomplete = [(key, item["status"]) for key, item in report["self_checks"].items()
                      if item["status"] != "passed"]
        if incomplete:
            failures.insert(0,
                f"Self-check coverage: {report['self_check_counts']['passed']}/{len(self.cases)} "
                "required scenarios passed. Execute missing/blocked cases and repair failures; "
                "record actual assertions through scripts/run_check.py --case ID -- COMMAND. "
                "Do not mark cases passed without executing them. Examples: "
                + ", ".join(f"{key} ({status})" for key, status in incomplete[:5])
            )
        if failures and self.deadline - time.monotonic() >= 10:
            self.feedback_given = True
            return (
                "Submission checks found incomplete self-check coverage or browser failures. Review "
                ".arc_adapter/acceptance.json and the referenced check logs, repair the earliest shared cause, "
                "then submit again. This feedback is returned once; the next submission retains "
                "any remaining gaps. Self-check passes do not establish independent acceptance.\n"
                + "\n".join(dict.fromkeys(failures[:5]))
            )
        return None
