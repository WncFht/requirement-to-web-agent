import json
import time

from scripts.acceptance import Acceptance, collect_checks


def test_checks_use_explicit_entry_and_dialog_controls():
    source = {
        "children": [
            {
                "description": {"text": (
                    'Opening the application displays "Sidebar"(role=navigation) with "Home"(role=button). '
                    'Users can click "Add record"(role=button).'
                )},
                "scenarios": [{"id": "entry", "steps": [{
                    "When": 'Open the application entry and inspect "Sidebar"(role=navigation).',
                    "Then": "Sidebar is visible and Home reports current=true.",
                }]}],
            },
            {
                "description": {"text": (
                    'Clicking "Add record"(role=button) opens "Record editor"(role=dialog), '
                    'where users enter "Record text"(role=textbox).'
                )},
                "scenarios": [
                    {"id": "dialog", "steps": [{
                        "When": 'Click "Add record"(role=button); in "Record editor"(role=dialog), fill Record text.',
                        "Then": "The record saves.",
                    }]},
                    {"id": "unsupported", "steps": [{"When": "Add a record.", "Then": "The record saves."}]},
                ],
            },
        ]
    }
    checks = collect_checks(source)
    assert checks["entry"][-1] == {
        "kind": "current", "name": "Home", "role": "button", "navigation": "Sidebar", "value": "true",
    }
    assert checks["dialog"] == [{
        "kind": "dialog", "trigger": "Add record", "trigger_role": "button",
        "name": "Record editor", "fields": [("Record text", "textbox")],
    }]
    assert checks["unsupported"] == []


def test_report_retains_yaml_denominator_without_trusting_self_checks(tmp_path):
    folder = tmp_path / ".arc_adapter"
    folder.mkdir()
    ledger = tmp_path / ".agent/checks.jsonl"
    ledger.parent.mkdir()
    ledger.write_text(json.dumps({"check_id": "self", "case_results": {"second": {"status": "passed"}}}) + "\n")
    checks = {"first": [{"kind": "visible"}], "second": []}
    check = Acceptance(tmp_path, checks, time.monotonic() + 60)
    check.report({"first": {"status": "failed", "error": "mismatch"}})
    report = check.report()
    assert report["counts"] == {"passed": 0, "failed": 1, "blocked": 0, "not_run": 1}
    assert report["scenarios"]["second"]["status"] == "not_run"
    assert report["self_checks"]["second"] == {"status": "passed", "check_id": "self"}
