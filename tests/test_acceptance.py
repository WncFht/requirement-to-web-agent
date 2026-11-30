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


def make_acceptance(tmp_path, cases, records=(), seconds=60):
    (tmp_path / '.arc_adapter').mkdir()
    (tmp_path / '.agent').mkdir()
    (tmp_path / '.agent/checks.jsonl').write_text(
        ''.join(json.dumps(record) + '\n' for record in records), encoding='utf-8',
    )
    return Acceptance(tmp_path, cases, time.monotonic() + seconds)


def test_missing_self_coverage_is_reported_without_interrupting_submission(tmp_path):
    check = make_acceptance(tmp_path, {'passed': [], 'missing': [], 'failed': [], 'blocked': []}, [{
        'check_id': 'self', 'case_results': {
            'passed': {'status': 'passed'}, 'failed': {'status': 'failed'},
            'blocked': {'status': 'blocked'}, 'unrelated': {'status': 'passed'},
        },
    }])
    assert check.submission_feedback() is None
    assert check.feedback_given is False
    assert check.attempts == []  # Unsupported browser checks do not consume a build.
    assert check.submission_feedback() is None
    report = json.loads((tmp_path / '.arc_adapter/acceptance.json').read_text())
    assert report['self_check_counts'] == {'passed': 1, 'failed': 1, 'blocked': 1, 'not_run': 1}
    assert report['independent_coverage'] == {'total': 4, 'supported': 0, 'unsupported': 4}


def test_complete_self_checks_do_not_claim_independent_pass(tmp_path):
    check = make_acceptance(tmp_path, {'one': [], 'two': []}, [{
        'check_id': 'self', 'case_results': {'one': {'status': 'passed'}, 'two': {'status': 'passed'}},
    }])
    assert check.submission_feedback() is None
    report = check.report()
    assert report['self_check_counts']['passed'] == 2
    assert report['counts']['passed'] == 0
    assert report['independent_coverage']['unsupported'] == 2


def test_retry_and_independent_records_cannot_hide_missing_self_coverage(tmp_path):
    from scripts.acceptance import ROOT

    check = make_acceptance(tmp_path, {'one': []}, [
        {'check_id': 'old', 'case_results': {'one': {'status': 'passed'}}},
        {'check_id': 'retry', 'status': 'started', 'case_results': {'one': {'status': 'not_run'}}},
        {'check_id': 'independent', 'command': ['node', str(ROOT / 'scripts/browser_acceptance.cjs')],
         'case_results': {'one': {'status': 'passed'}}},
    ])
    assert check.submission_feedback() is None
    assert check.report()['self_checks']['one'] == {'status': 'not_run', 'check_id': 'retry'}


def test_report_refreshes_after_self_check_repair_without_a_coverage_gate(tmp_path):
    check = make_acceptance(tmp_path, {'one': []})
    assert check.submission_feedback() is None
    ledger = tmp_path / '.agent/checks.jsonl'
    ledger.write_text(json.dumps({'check_id': 'repair', 'case_results': {'one': {'status': 'passed'}}}) + '\n')
    assert check.submission_feedback() is None
    assert check.report()['self_check_counts']['passed'] == 1


def test_near_deadline_and_no_scenarios_do_not_interrupt_submission(tmp_path):
    check = make_acceptance(tmp_path, {'one': []}, seconds=5)
    assert check.submission_feedback() is None
    assert check.report()['self_check_counts']['not_run'] == 1
    check.cases = {}
    check.deadline = time.monotonic() + 60
    assert check.submission_feedback() is None


def test_browser_failure_feedback_still_runs_once_and_retains_final_results(tmp_path, monkeypatch):
    from scripts import acceptance

    def run_command(args, *unused, **kwargs):
        if args[:3] == ['npm', 'run', 'build']:
            return 0, 'build passed'
        record = {'check_id': 'independent', 'case_results': {
            'one': {'status': 'failed', 'error': 'public entry missing'},
        }}
        return 1, '<check_record>' + json.dumps(record) + '</check_record>'

    monkeypatch.setattr(acceptance, 'run_command', run_command)
    check = make_acceptance(tmp_path, {'one': [{'kind': 'visible', 'name': 'Login', 'role': 'link'}]}, [{
        'check_id': 'self', 'case_results': {'one': {'status': 'passed'}},
    }])
    assert 'public entry missing' in check.submission_feedback()
    assert check.submission_feedback() is None
    report = check.report()
    assert report['counts']['failed'] == 1
    assert report['independent_coverage'] == {'total': 1, 'supported': 1, 'unsupported': 0}
    assert len(report['attempts']) == 2


def test_independent_build_failure_still_interrupts_with_missing_self_checks(tmp_path, monkeypatch):
    from scripts import acceptance

    monkeypatch.setattr(acceptance, 'run_command', lambda *args, **kwargs: (1, 'syntax error'))
    check = make_acceptance(tmp_path, {'one': [{'kind': 'visible'}], 'unsupported': []})
    feedback = check.submission_feedback()
    assert 'syntax error' in feedback
    assert 'Independent submission checks' in feedback
    assert check.submission_feedback() is None
    assert check.report()['self_check_counts']['not_run'] == 2
