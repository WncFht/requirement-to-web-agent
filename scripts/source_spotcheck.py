"""Extract original scenario context with inherited public requirements."""
import json
from pathlib import Path

import yaml


def scenario_sources(requirements):
    sources = {}

    def visit(node, parents):
        context = [*parents, {key: node[key] for key in ('id', 'name', 'description') if key in node}]
        for scene in node.get('scenarios') or []:
            if scene.get('id'):
                sources[scene['id']] = yaml.safe_dump(
                    {'scenario': scene, 'requirements': list(reversed(context))}, allow_unicode=True, sort_keys=False)
        for child in node.get('children') or []:
            visit(child, context)

    visit(requirements, [])
    return sources


class SourceSpotcheck:
    """Bounded source reminders sample completed evidence, including false-pass risk."""
    def execute(self, action, *args, **kwargs):
        result = super().execute(action, *args, **kwargs)
        if getattr(self, '_spotchecks', 0) >= 6 or self.budget.finishing:
            return result
        seen = getattr(self, '_source_seen', set())
        self._source_seen = seen
        ledger = Path(self.config.cwd) / '.agent/checks.jsonl'
        if not ledger.is_file():
            return result
        candidates = []
        for line in ledger.read_text().splitlines():
            try:
                record = json.loads(line)
            except ValueError:
                continue
            if not isinstance(record, dict) or record.get('status') == 'started':
                continue
            for case_id, case in record.get('case_results', {}).items():
                if (case_id not in seen and case_id in self.failure_sources and
                        isinstance(case, dict) and case.get('status') in ('passed', 'failed', 'blocked')):
                    candidates.append((case_id, case['status']))
        if not candidates:
            return result
        # Distinct cases across commands; include successful assertions, not just errors.
        case_id, status = candidates[-1]
        seen.add(case_id)
        self._spotchecks = getattr(self, '_spotchecks', 0) + 1
        result['output'] = result.get('output', '') + (
            f'\n[Public-source spot check {self._spotchecks}/6: {case_id}, self-status {status}; '
            'not an independent verdict]\n' + self.failure_sources[case_id][:8000] +
            '\nCompare this original GIVEN/WHEN/THEN and inherited requirements with both the actual '
            'implementation and executed test assertions. A passed self-test may encode the wrong '
            'expectation. Inspect evidence before changing code or tests. Preserve exact source roles, '
            'identity, negative outcome and persistence boundary; do not broaden acceptance. '
            'Report a concrete mismatch and fix it, or briefly identify the supporting assertion.\n')
        return result
