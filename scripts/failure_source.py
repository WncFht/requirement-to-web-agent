"""Attach public source context to newly recorded self-check failures."""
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


class FailureSourceFeedback:
    """Read ledger evidence after a command, without executing checks or setting status."""
    def execute(self, action, *args, **kwargs):
        result = super().execute(action, *args, **kwargs)
        seen = getattr(self, '_source_feedback_seen', set())
        self._source_feedback_seen = seen
        ledger = Path(self.config.cwd) / '.agent/checks.jsonl'
        if not ledger.is_file():
            return result
        candidate = None
        for line in ledger.read_text(encoding='utf-8').splitlines():
            try:
                record = json.loads(line)
            except ValueError:
                continue
            if not isinstance(record, dict):
                continue
            # The runner appends started and final snapshots with the same ID.
            # A started snapshot must not consume the final result's delivery.
            if record.get('status') == 'started':
                continue
            check_id = record.get('check_id')
            if not isinstance(check_id, str) or check_id in seen:
                continue
            seen.add(check_id)
            for case_id, case in record.get('case_results', {}).items():
                if (isinstance(case, dict) and case.get('status') in ('failed', 'blocked')
                        and case_id in self.failure_sources):
                    candidate = (check_id, case_id)
                    break
        if candidate:
            check_id, case_id = candidate
            source = self.failure_sources[case_id]
            excerpt = source[:8000]
            if len(source) > len(excerpt):
                excerpt += '\n[Source excerpt truncated; read the original YAML for the remaining context.]'
            result['output'] = result.get('output', '') + (
                f'\n[Public source for self-check {check_id}, case {case_id}; not an independent verdict]\n'
                + excerpt + '\nCompare the actual failure with these original GIVEN/WHEN/THEN and inherited '
                'constraints before editing implementation or expectations. Repair evidenced mismatches; '
                'self-check expectations may themselves be wrong. Original source: '
                '.arc_requirements/requirements.yaml. Other failed cases remain in the check ledger.\n')
        return result
