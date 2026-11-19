import json
import time
from types import SimpleNamespace

from scripts.acceptance import (
    Acceptance,
    collect_scenarios,
    plan_acceptance,
    validate_plan,
)


def example():
    return collect_scenarios({
        "description": {"text": "Parent constraints"},
        "children": [{
            "scenarios": [
                {"id": case, "steps": [{"id": "step", "Given": "Begin at Home", "When": "Click Save", "Then": "Saved appears"}]}
                for case in ("first", "second")
            ],
        }],
    })


def operations():
    return [
        {"step": "step", "phase": "Given", "source": "Begin at Home", "op": "goto", "value": "/"},
        {"step": "step", "phase": "When", "source": "Click Save", "op": "click",
         "target": {"role": "button", "name": "Save"}},
        {"step": "step", "phase": "Then", "source": "Saved appears", "op": "visible",
         "target": {"text": "Saved"}},
    ]


def test_plan_rejects_navigation_shortcut_and_missing_outcomes():
    scene = example()["first"]
    assert scene["requirements"] == ("Parent constraints",)
    assert validate_plan(scene, operations()) is None
    assert "Missing required source phases" in validate_plan(scene, operations()[:-1])
    shortcut = operations()
    shortcut[1] = {**shortcut[1], "op": "goto", "value": "/saved"}
    assert "Missing required source phases" in validate_plan(scene, shortcut)
    invalid_source = operations()
    invalid_source[-1]["source"] = "different expectation"
    assert "no verbatim source" in validate_plan(scene, invalid_source)


def test_report_retains_yaml_denominator_without_trusting_self_checks(tmp_path, monkeypatch):
    folder = tmp_path / ".arc_adapter"
    folder.mkdir()
    result = json.dumps({"first": operations()})
    model = SimpleNamespace(_query=lambda *args, **kwargs: SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=result))],
    ))
    monkeypatch.setenv("ARC_ACCEPTANCE_CASES", "1")
    deadline = time.monotonic() + 60
    plans = plan_acceptance(model, example(), folder, deadline)
    assert plans["first"]["planning"] == "planned"
    assert plans["second"]["planning"] == "not_selected"
    ledger = tmp_path / ".agent/checks.jsonl"
    ledger.parent.mkdir()
    ledger.write_text(json.dumps({"check_id": "self", "case_results": {"second": {"status": "passed"}}}) + "\n")
    check = Acceptance(tmp_path, plans, deadline)
    check.report({"first": {"status": "failed", "error": "mismatch"}})
    report = check.report()
    assert report["counts"] == {"passed": 0, "failed": 1, "blocked": 0, "not_run": 1}
    assert report["scenarios"]["second"]["status"] == "not_run"
    assert report["self_checks"]["second"] == {"status": "passed", "check_id": "self"}
