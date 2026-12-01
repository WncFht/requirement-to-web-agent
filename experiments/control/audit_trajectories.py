"""Read every archived trajectory message and test source; audit evidence boundaries."""
import argparse
import hashlib
import json
import re
from pathlib import Path


def digest(data):
    return hashlib.sha256(data).hexdigest()


def content_text(value):
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        return '\n'.join(x.get('text', '') for x in value if isinstance(x, dict))
    return json.dumps(value, ensure_ascii=False)


def scan(root, out):
    out.mkdir(parents=True, exist_ok=True)
    groups = {}
    for path in sorted(root.rglob('trajectory.json')):
        raw = path.read_bytes()
        groups.setdefault(digest(raw), []).append(path)
    records = []
    for sha, paths in groups.items():
        # Prefer complete paid-run artifacts; keep older layouts separately identified.
        path = min(paths, key=lambda p: (0 if '/artifact/.arc_adapter/' in str(p) else 1, len(str(p))))
        data = json.loads(path.read_text())
        messages = data.get('messages', []) if isinstance(data, dict) else data
        if not isinstance(messages, list):
            raise ValueError(f'Invalid message sequence: {path}')
        artifact = path.parent.parent if path.parent.name == '.arc_adapter' else path.parent
        runfile = artifact.parent / 'run.json'
        run = json.loads(runfile.read_text()) if runfile.exists() else {}
        returns = {m.get('tool_call_id'): content_text(m.get('content', ''))
                   for m in messages if m.get('role') == 'tool'}
        actions = []
        for i, m in enumerate(messages):
            # Parse every content/reasoning field, including commands and complete returns.
            content_text(m.get('content', ''))
            content_text(m.get('reasoning_content', ''))
            calls = m.get('tool_calls') or []
            if calls:
                for call in calls:
                    arguments = call['function']['arguments']
                    args = json.loads(arguments) if isinstance(arguments, str) else arguments
                    actions.append({'message': i, 'tool_call_id': call.get('id'),
                                    'command': args.get('command', str(args)),
                                    'result': returns.get(call.get('id'), '')})
            elif m.get('extra', {}).get('actions'):
                for action in m['extra']['actions']:
                    actions.append({'message': i, 'command': action.get('command', str(action)),
                                    'result': returns.get(action.get('tool_call_id'), '')})
        files = []
        tests = artifact / 'tests'
        if tests.exists():
            for f in sorted(tests.rglob('*')):
                if f.is_file():
                    raw = f.read_bytes()
                    files.append({'file': str(f.relative_to(artifact)), 'bytes': len(raw),
                                  'sha256': digest(raw)})
        read_files = []
        for filename in ['app.jsx', 'server.mjs', 'style.css', 'formula.js',
                         '.arc_requirements/requirements.yaml', '.arc_adapter/acceptance.json',
                         '.agent/checks.jsonl', '.agent/ui-contracts.json']:
            f = artifact / filename
            if f.is_file():
                raw = f.read_bytes()
                read_files.append({'file': filename, 'bytes': len(raw), 'sha256': digest(raw)})
        summaryfile = artifact / '.arc_adapter/run_summary.json'
        summary = json.loads(summaryfile.read_text()) if summaryfile.exists() else {}
        checks = {}
        ledger = artifact / '.agent/checks.jsonl'
        if ledger.exists():
            for line in ledger.read_text().splitlines():
                check = json.loads(line)
                checks[check.get('check_id', 'legacy-line-' + str(len(checks)))] = check
        timeout_actions = []
        for action in actions:
            found = re.search(r'<exception>Command timed out after ([\d.]+) seconds', action['result'])
            if found:
                timeout_actions.append({'message': action['message'], 'seconds': float(found[1]),
                                        'registered_check': 'scripts/run_check.py' in action['command']})
        test_text = '\n'.join((tests / f['file'].removeprefix('tests/')).read_text(errors='replace')
                              for f in files if f['file'].endswith(('.cjs', '.mjs', '.js', '.ts')))
        implementations = [a['message'] for a in actions if
            re.search(r'(?:cat\s*>\s*|writeFileSync\([\'\"])(?:app.jsx|server.mjs)', a['command'])]
        test_writes = [a['message'] for a in actions if
            re.search(r'cat\s*>\s*tests/|Path\([\'\"]tests/[^\n]+\n.*?\.write_text', a['command'], re.S)]
        rec = {'trajectory': str(path), 'trajectory_sha256': sha, 'duplicate_paths': list(map(str, paths)),
               'run_id': run.get('id'), 'task': run.get('requirement_id'),
               'formal_passed': run.get('passed_count'), 'formal_failed': run.get('failed_count'),
               'message_count': len(messages), 'tool_actions': len(actions),
               'tool_returns': len(returns), 'missing_tool_return_count': sum(not a['result'] for a in actions),
               'test_files': files, 'read_artifact_files': read_files,
               'first_implementation_message': min(implementations, default=None),
               'first_test_write_message': min(test_writes, default=None),
               'helper_call_lines': [line.strip() for line in test_text.splitlines()
                                     if re.search(r'\b(?:await\s+)?checkControls\s*\(', line)],
               'independent_coverage': summary.get('independent_coverage'),
               'self_check_counts': summary.get('self_check_counts'),
               'generation_seconds': summary.get('run_seconds'),
               'unfinished_check_count': sum(not x.get('finished_at') for x in checks.values()),
               'outer_timeout_actions': timeout_actions,
               'outer_timeout_seconds': sum(x['seconds'] for x in timeout_actions)}
        records.append(rec)
        # Full command and return corpus is local, not committed: no prefix truncation.
        (out / f'{sha}.json').write_text(json.dumps(actions, ensure_ascii=False, indent=2))
    return {'scope': 'All local trajectory files deduplicated by byte hash; diagnostic/old layouts not pooled with paid frozen samples',
            'trajectory_paths': sum(map(len, groups.values())), 'unique_trajectories': len(groups),
            'total_messages': sum(x['message_count'] for x in records),
            'total_tool_actions': sum(x['tool_actions'] for x in records),
            'records': records}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=Path('results'))
    parser.add_argument('--out', type=Path, default=Path('results/_analysis/full-trajectory-audit-20261201'))
    args = parser.parse_args()
    audit = scan(args.root, args.out)
    (args.out / 'manifest.json').write_text(json.dumps(audit, ensure_ascii=False, indent=2))
    print(json.dumps({k: v for k, v in audit.items() if k != 'records'}))
