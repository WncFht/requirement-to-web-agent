import json
import time

from scripts.acceptance import Acceptance


def acceptance(tmp_path, seconds=400, cases=None):
    (tmp_path / '.arc_adapter').mkdir()
    return Acceptance(tmp_path, {'entry': []} if cases is None else cases,
                      time.monotonic() + seconds, review_on_submit=True)


def test_unsupported_checks_still_receive_one_review_without_fabricated_pass(tmp_path):
    check = acceptance(tmp_path)
    assert 'source-based fidelity review' in check.submission_feedback()
    request = json.loads((tmp_path / '.arc_adapter/source-review-request.json').read_text())
    assert request['requested'] is True
    assert check.submission_feedback() is None
    report = check.report()
    assert report['counts']['not_run'] == 1
    assert report['independent_coverage']['supported'] == 0


def test_review_does_not_suppress_existing_build_failure_feedback(tmp_path, monkeypatch):
    from scripts import acceptance as module
    monkeypatch.setattr(module, 'run_command', lambda *args, **kwargs: (1, 'syntax failure'))
    check = acceptance(tmp_path, cases={'entry': [{'kind': 'visible'}]})
    assert 'source-based fidelity review' in check.submission_feedback()
    assert 'syntax failure' in check.submission_feedback()
    assert check.submission_feedback() is None


def test_review_respects_remaining_budget_and_empty_task(tmp_path):
    check = acceptance(tmp_path, seconds=179)
    assert check.submission_feedback() is None
    assert not check.source_review_requested
    assert not (tmp_path / '.arc_adapter/source-review-request.json').exists()
    check.deadline = time.monotonic() + 400
    check.cases = {}
    assert check.submission_feedback() is None
    assert not check.source_review_requested


def test_finalize_skips_review_without_claiming_it_was_requested(tmp_path):
    check = acceptance(tmp_path)
    assert check.submission_feedback(allow_review=False) is None
    assert not check.source_review_requested
    assert not (tmp_path / '.arc_adapter/source-review-request.json').exists()
