"""Compile public scenarios and record independent browser acceptance at submission."""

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
ACTIONS = {"goto", "click", "hover", "fill", "check", "select", "reload"}
ASSERTIONS = {"visible", "hidden", "count", "text", "contains", "value", "attribute"}
PLAN_PROMPT = """Translate public requirements into JSON for an independent Playwright runner.
Return one object keyed by scenario ID. Each value is an ordered array of operations, or
a string explaining why it cannot be expressed. No code, markdown, or invented requirements.
Every operation has step (the source step ID), phase (Given, When or Then), source
(a short verbatim quote from that phase), and op. Preserve the exact public journey.
Use Given for prerequisites, When for the requested actions and Then for outcomes.
The first operation must be goto with a relative path, normally "/" when the entry
requires navigation. For explicit reload and public navigation, execute those actions.
There must be at least one operation for each nonempty When and Then at each step.
Use public UI to establish prerequisites when required by the scenario. Do not replace
them with direct URLs to later states. For fixture data assume only the stated seed.

Actions: goto (value: relative path), reload, click, hover, fill (value: string),
check, select (value: string).
Assertions: visible, hidden, count (value: integer), text (value: exact string),
contains (value: string), value (value: string), attribute (attribute and value strings).
All operations except goto and reload need target, either {"role":"button","name":"Save"},
{"label":"Email"}, or {"text":"Saved"}. Omit name only when the source allows it.
A target may include scope, itself a target of the same shape, for public named groups,
dialogs or headings and records. Use exact matching. Preserve named scope, identity and
every explicit outcome. Do not substitute CSS, implementation attributes or first matches.
"""


def collect_scenarios(requirements):
    scenarios = {}

    def visit(requirement, descriptions=()):
        description = requirement.get("description", {})
        if isinstance(description, dict) and isinstance(description.get("text"), str):
            descriptions = (*descriptions, description["text"])
        for scene in requirement.get("scenarios") or []:
            case_id = scene.get("id") or f'{requirement.get("id", "scenario")}: {scene.get("name", "")}'
            if case_id in scenarios:
                raise ValueError(f"Duplicate scenario ID: {case_id}")
            steps = {}
            for index, step in enumerate(scene.get("steps") or [], 1):
                step_id = step.get("id") or str(index)
                if step_id in steps:
                    raise ValueError(f"Duplicate step ID in {case_id}: {step_id}")
                steps[step_id] = {
                    phase: step[phase] for phase in ("Given", "When", "Then")
                    if isinstance(step.get(phase), str) and step[phase].strip()
                }
            scenarios[case_id] = {"name": scene.get("name", ""), "requirements": descriptions, "steps": steps}
        for child in requirement.get("children") or []:
            visit(child, descriptions)

    visit(requirements)
    return scenarios


def valid_target(target):
    if not isinstance(target, dict):
        return False
    scope = target.get("scope")
    fields = set(target) - {"scope"}
    return (
        fields in ({"role"}, {"role", "name"}, {"label"}, {"text"})
        and all(isinstance(target[key], str) and target[key] for key in fields)
        and ("scope" not in target or valid_target(scope))
    )


def validate_plan(case, operations):
    steps = case["steps"]
    if not isinstance(operations, list) or not operations or not isinstance(operations[0], dict):
        return "Expected an ordered list of public browser operations"
    if operations[0].get("op") != "goto":
        return "Plan must start at a public page"
    seen = set()
    for operation in operations:
        if not isinstance(operation, dict):
            return "Invalid browser operation"
        step, phase, op, source = (operation.get(key) for key in ("step", "phase", "op", "source"))
        if not all(isinstance(field, str) for field in (step, phase, op, source)):
            return "Missing or invalid source reference"
        original = steps.get(step, {}).get(phase, "")
        if len(source.strip()) < 4 or " ".join(source.split()) not in " ".join(original.split()):
            return f"Operation has no verbatim source in {step} {phase}"
        if op not in ACTIONS | ASSERTIONS or (phase == "Then" and op not in ASSERTIONS):
            return f"Unsupported {phase} operation: {op}"
        value = operation.get("value")
        if op == "goto" and (
            not isinstance(value, str) or not value.startswith("/") or value.startswith("//")
            or "\\" in value or any(ord(char) < 32 for char in value)
        ):
            return "Navigation must use a local path"
        if op not in {"goto", "reload"} and not valid_target(operation.get("target")):
            return f"Invalid public locator for {op}"
        if op in {"fill", "select", "text", "contains", "value", "attribute"} and not isinstance(value, str):
            return f"Expected a text value for {op}"
        if op == "count" and (type(value) is not int or value < 0):
            return "Expected a nonnegative count"
        if op == "attribute" and (not isinstance(operation.get("attribute"), str) or not operation["attribute"]):
            return "Expected an attribute name"
        if phase != "When" or (op in ACTIONS and op != "goto"):
            seen.add((step, phase))
    required = {(step, phase) for step, parts in steps.items() for phase in ("When", "Then") if phase in parts}
    if not required or not required <= seen:
        return f"Missing required source phases: {sorted(required - seen)}"
    return None


def write_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def plan_acceptance(model, scenarios, folder, deadline):
    limit = max(0, int(os.environ.get("ARC_ACCEPTANCE_CASES", "12")))
    # Select across the input order instead of exhausting the budget on the first feature.
    ids = list(scenarios)
    count = min(limit, len(ids))
    selected = [ids[index * len(ids) // count] for index in range(count)]
    cases = {key: {"planning": "not_selected"} for key in scenarios}
    for key in selected:
        cases[key] = {"planning": "unplanned", "reason": "Planning budget exhausted"}
    for start in range(0, len(selected), 6):
        batch = selected[start:start + 6]
        remaining = deadline - time.monotonic()
        if remaining < 10:
            break
        try:
            model._sent_prefix_len = 0
            answer = model._query([
                {"role": "system", "content": PLAN_PROMPT},
                {"role": "user", "content": json.dumps({key: scenarios[key] for key in batch}, ensure_ascii=False)},
            ], tool_choice="none", timeout=min(remaining, 90))
            content = answer.choices[0].message.content or ""
            content = re.sub(r"^\s*```(?:json)?\s*|\s*```\s*$", "", content)
            draft = json.loads(content)
            if not isinstance(draft, dict):
                raise TypeError("Expected a JSON object")
        except Exception as error:  # noqa: BLE001 - optional model boundary
            for key in batch:
                cases[key] = {"planning": "unplanned", "reason": f"Planner response unavailable ({type(error).__name__})"}
            continue
        for key in batch:
            operations = draft.get(key)
            error = operations if isinstance(operations, str) and operations else validate_plan(scenarios[key], operations)
            if error:
                cases[key] = {"planning": "unplanned", "reason": error}
            else:
                cases[key] = {"planning": "planned", "operations": operations}
    write_json(folder / "acceptance-plan.json", cases)
    return cases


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

    def report(self, executed=None):
        results = {}
        for key, item in self.cases.items():
            results[key] = {"status": "not_run", **{k: v for k, v in item.items() if k != "operations"}}
        if executed is not None:
            self.results = executed
        for key, item in self.results.items():
            results[key].update(item)
        counts = {status: sum(item["status"] == status for item in results.values())
                  for status in ("passed", "failed", "blocked", "not_run")}
        self_checks = self.read_self_checks()
        report = {"counts": counts, "scenarios": results, "self_checks": self_checks, "attempts": self.attempts}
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
        planned = {key: item["operations"] for key, item in self.cases.items() if item["planning"] == "planned"}
        if not planned:
            return self.report()
        attempt = {"number": len(self.attempts) + 1}
        self.attempts.append(attempt)
        # The runner receives the frozen plan from memory, independently of the audit file.
        payload = json.dumps(planned, ensure_ascii=False)
        attempt["plan_sha256"] = hashlib.sha256(payload.encode()).hexdigest()
        def remaining():
            return min(self.deadline - time.monotonic(), 90)

        environment = {key: value for key, value in os.environ.items() if key != "OPENAI_API_KEY"}
        code, output = run_command(["npm", "run", "build"], self.cwd, remaining(), env=environment)
        log = self.folder / f"acceptance-{attempt['number']}.log"
        log.write_text(output, encoding="utf-8")
        attempt.update(log=log.name, build_exit_code=code)
        if code:
            error = "Acceptance build failed. Inspect " + log.name + "\n" + output[-1300:]
            return self.report({key: {"status": "blocked", "error": error} for key in planned})
        dist = hashlib.sha256()
        for component in ("backend", "frontend"):
            for asset in sorted((self.cwd / component / "dist").rglob("*")):
                if asset.is_file():
                    dist.update(asset.relative_to(self.cwd).as_posix().encode() + b"\0")
                    dist.update(hashlib.sha256(asset.read_bytes()).digest())
        attempt["dist_sha256"] = dist.hexdigest()
        command = [sys.executable, str(ROOT / "web_template/scripts/run_check.py")]
        for key in planned:
            command += ["--case", key]
        command += ["--", "node", str(ROOT / "scripts/browser_acceptance.cjs")]
        code, output = run_command(
            command, self.cwd, remaining(),
            env={**environment, "ARC_ACCEPTANCE_PLAN": payload},
        )
        with log.open("a", encoding="utf-8") as stream:
            stream.write(output)
        attempt["browser_exit_code"] = code
        documents = RECORD.findall(output)
        if not documents:
            return self.report({key: {"status": "blocked", "error": output[-1000:]} for key in planned})
        record = json.loads(documents[-1])
        attempt["check_id"] = record["check_id"]
        attempt["case_results"] = record["case_results"]
        return self.report(record["case_results"])

    def submission_feedback(self):
        if not self.cases or self.deadline - time.monotonic() < 10:
            return None
        report = self.verify()
        if len(self.attempts) != 1:
            return None
        failures = [f"{key}: {item.get('error', '')[:750]}" for key, item in report["scenarios"].items()
                    if item["status"] in {"failed", "blocked"}]
        if failures and self.deadline - time.monotonic() >= 10:
            return (
                "Independent acceptance found failures in the current build. Review "
                ".arc_adapter/acceptance.json and the acceptance log, fix the earliest shared cause, "
                "then submit again. The next submission retains any remaining failures.\n"
                + "\n".join(dict.fromkeys(failures[:5]))
            )
        return None
