"""One source-grounded continuation opportunity for unexecuted public scenarios."""
import json
from pathlib import Path
import yaml


def source_cases(requirements):
    result = {}
    def visit(node, parents):
        context = [*parents, {k: node[k] for k in ('id', 'name', 'description') if k in node}]
        for case in node.get('scenarios') or []:
            if case.get('id'):
                result[case['id']] = (node.get('id'), yaml.safe_dump(
                    {'scenario': case, 'requirements': list(reversed(context))},
                    allow_unicode=True, sort_keys=False))
        for child in node.get('children') or []:
            visit(child, context)
    visit(requirements, [])
    return result


class UnrunFrontier:
    def __init__(self, cwd, requirements, budget):
        self.cwd, self.sources, self.budget = Path(cwd), source_cases(requirements), budget
        self.sent = False

    def feedback(self):
        work_left = self.budget.boundary() - self.budget.clock()
        if self.sent or self.budget.finishing or work_left < 180:
            return None
        latest = {}
        ledger = self.cwd / '.agent/checks.jsonl'
        if ledger.is_file():
            for line in ledger.read_text().splitlines():
                try:
                    row = json.loads(line)
                except ValueError:
                    continue
                if isinstance(row, dict):
                    latest.update(row.get('case_results', {}))
        missing = [key for key in self.sources if
                   not isinstance(latest.get(key), dict) or
                   latest[key].get('status') not in ('passed', 'failed', 'blocked')]
        if not missing:
            return None
        # Sample distinct original requirement groups across the unexecuted frontier.
        selected, groups = [], set()
        for index in (0, len(missing)//2, len(missing)-1):
            key = missing[index]
            group = self.sources[key][0]
            if group not in groups:
                selected.append(key); groups.add(group)
        self.sent = True
        text = (f'[Unexecuted public-source frontier: {len(missing)}/{len(self.sources)} scenarios '
                'have no completed execution evidence. This is not a failed verdict or pass-count gate.]\n'
                'The following original scenarios sample distinct missing areas. Choose a supported '
                'functional gap or missing journey check, preserve its GIVEN identity and public entry, '
                'write and execute assertions for its original WHEN/THEN, and repair evidenced mismatches '
                'while WORK budget remains. Recheck affected working behavior. Do not manufacture passes, '
                'change expectations from the app, or chase an ID quota. If no safe useful work fits, '
                'record the concrete limitation and submit again; this notice is returned only once.\n')
        text += '\n'.join(self.sources[key][1][:6500] for key in selected)
        folder = self.cwd / '.arc_adapter'; folder.mkdir(exist_ok=True)
        (folder / 'unrun-frontier.json').write_text(json.dumps({
            'missing_count': len(missing), 'source_count': len(self.sources),
            'selected': selected, 'work_seconds_remaining': work_left,
            'message': text}, ensure_ascii=False, indent=2))
        return text
