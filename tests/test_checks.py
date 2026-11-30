"""Check the boundary between a successful process and executed assertions."""

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
RUNNER = ROOT / 'web_template/scripts/run_check.py'
HELPER = ROOT / 'web_template/scripts/scenario.cjs'


def run_cases(tmp_path, cases, command):
    args = [sys.executable, str(RUNNER)]
    for case in cases:
        args += ['--case', case]
    result = subprocess.run([*args, '--', *command], cwd=tmp_path, capture_output=True, text=True, timeout=15)
    records = [json.loads(line) for line in (tmp_path / '.agent/checks.jsonl').read_text().splitlines()]
    coverage = json.loads((tmp_path / '.agent/coverage.json').read_text())
    return result, records[-1], coverage


def events_command(events):
    script = ('import os; from pathlib import Path; '
              f'Path(os.environ["ARC_CHECK_RESULTS"]).write_text({events!r})')
    return [sys.executable, '-c', script]


def test_case_selection_overrides_inherited_filter_for_existing_server(tmp_path, monkeypatch):
    monkeypatch.setenv('RUN_CASES', 'stale-case')
    script = '''
import json, os
from pathlib import Path
selected = os.environ['RUN_CASES'].split(',')
assert selected == ['a', 'b']
Path(os.environ['ARC_CHECK_RESULTS']).write_text(''.join(
    json.dumps({'case': case, 'status': status}) + '\\n'
    for case in selected for status in ['started', 'passed']))
'''
    result, record, coverage = run_cases(tmp_path, ['a', 'b'], [sys.executable, '-c', script])
    assert result.returncode == 0, result.stdout + result.stderr
    assert record['status'] == 'passed'
    assert set(coverage) == {'a', 'b'}


def test_command_only_check_clears_inherited_case_filter(tmp_path, monkeypatch):
    monkeypatch.setenv('RUN_CASES', 'stale-case')
    result = subprocess.run(
        [sys.executable, str(RUNNER), '--check', 'backend', '--', sys.executable, '-c',
         'import os; assert os.environ["RUN_CASES"] == ""'],
        cwd=tmp_path, capture_output=True, text=True, timeout=15,
    )
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.parametrize('events', [
    '',
    '{broken json}\n',
    '[]\n',
    '{"case":"a","status":"passed"}\n',
    '{"case":"a","status":"started"}\n{"case":"a","status":"failed"}\n',
    '{"case":"a","status":"started"}\n{"case":"a","status":"blocked"}\n',
    '{"case":"other","status":"started"}\n',
    '{"case":"a","status":"started"}\n' * 2,
    '{"case":"a","status":"started"}\n{"case":"a","status":"passed"}\n'
    '{"case":"a","status":"failed"}\n',
])
def test_successful_command_cannot_certify_missing_or_invalid_evidence(tmp_path, events):
    result, record, coverage = run_cases(tmp_path, ['a'], events_command(events))
    assert result.returncode == 1
    assert record['command_exit_code'] == 0
    assert record['status'] == 'failed'
    assert coverage['a']['status'] != 'passed'


def test_group_only_certifies_completed_cases_and_retry_invalidates_old_pass(tmp_path):
    events = '{"case":"a","status":"started"}\n{"case":"a","status":"passed"}\n'
    result, record, coverage = run_cases(tmp_path, ['a', 'b'], events_command(events))
    assert result.returncode == 1
    assert coverage['a']['status'] == 'passed'
    assert coverage['b']['status'] == 'not_run'
    previous_id = record['check_id']
    result, record, coverage = run_cases(tmp_path, ['a'], events_command(''))
    assert result.returncode == 1
    assert coverage['a']['status'] == 'not_run'
    assert coverage['a']['check_id'] != previous_id


@pytest.mark.skipif(not shutil.which('node'), reason='Node required for browser scenario helper')
def test_helper_records_assertion_failure_blocked_setup_and_independent_success(tmp_path):
    script = """
const { scenario } = require(process.argv[1]);
const assert = require('node:assert/strict');
(async () => {
  await scenario('failed', async () => { await Promise.resolve(); assert.equal(1, 2); });
  await scenario('blocked', async () => { require('node:fs').writeFileSync('unexpected-assertions', 'ran'); },
    async () => { throw new Error('setup unavailable'); });
  await scenario('passed', async () => { await Promise.resolve(); assert.equal(1, 1); });
})().catch(error => { console.error(error); process.exitCode = 1; });
"""
    result, record, coverage = run_cases(tmp_path, ['failed', 'blocked', 'passed'],
                                         [shutil.which('node'), '-e', script, str(HELPER)])
    assert result.returncode == 1
    assert {case: value['status'] for case, value in coverage.items()} == {
        'failed': 'failed', 'blocked': 'blocked', 'passed': 'passed',
    }
    assert 'setup unavailable' in coverage['blocked']['error']
    assert not (tmp_path / 'unexpected-assertions').exists()
    assert record['command_exit_code'] == 1


@pytest.mark.skipif(not shutil.which('node'), reason='Node required for browser scenario helper')
def test_helper_success_records_awaited_cases(tmp_path):
    script = """
const { scenario } = require(process.argv[1]);
(async () => {
  let ready = false;
  await scenario('a', async () => { if (!ready) throw new Error('setup not awaited'); },
    async () => { await new Promise(resolve => setTimeout(resolve, 10)); ready = true; });
})().catch(error => { console.error(error); process.exitCode = 1; });
"""
    result, record, coverage = run_cases(tmp_path, ['a'], [shutil.which('node'), '-e', script, str(HELPER)])
    assert result.returncode == 0
    assert record['status'] == coverage['a']['status'] == 'passed'


@pytest.mark.skipif(not shutil.which('node'), reason='Node required for scenario helper')
@pytest.mark.parametrize("failure", ["error.name = 'TimeoutError';", "error.matcherResult = {timeout: 6000};"])
def test_timeout_returns_for_repair_without_repeating_or_certifying_later_cases(tmp_path, failure):
    script = """
const { scenario } = require(process.argv[1]);
const fs = require('node:fs');
(async () => {
  try {
    await scenario('timeout', async () => {
      const error = new Error('public entry unavailable');
      INJECT_FAILURE
      throw error;
    });
    await scenario('later', async () => { fs.writeFileSync('unexpected-later', 'ran'); });
  } finally { fs.writeFileSync('cleanup', 'ran'); }
})().catch(error => { console.error(error); process.exitCode = 1; });
"""
    script = script.replace("INJECT_FAILURE", failure)
    result, record, coverage = run_cases(tmp_path, ['timeout', 'later'],
                                         [shutil.which('node'), '-e', script, str(HELPER)])
    assert result.returncode == 1
    assert coverage['timeout']['status'] == 'failed'
    assert coverage['later']['status'] == 'not_run'
    assert not (tmp_path / 'unexpected-later').exists()
    assert (tmp_path / 'cleanup').read_text() == 'ran'
    assert record['command_exit_code'] == 1


@pytest.mark.skipif(not shutil.which('node'), reason='Node required for scenario helper')
def test_shared_setup_blocks_only_dependents_and_retries_in_new_process(tmp_path):
    script = """
const { scenario, prerequisite } = require(process.argv[1]);
const assert = require('node:assert/strict');
const fs = require('node:fs');
let attempts = 0, ready = 0, assertions = 0;
(async () => {
  for (const id of ['first', 'dependent']) {
    await scenario(id, async () => {
      await prerequisite('orders/account-a', async () => {
        attempts++;
        if (!fs.existsSync('repaired')) throw new Error('orders entry unavailable');
      });
      assertions++;
    });
  }
  await scenario('business-failure', async () => {
    await prerequisite('profile/account-a', async () => { ready++; });
    assert.equal(1, 2);
  });
  await scenario('independent', async () => {
    await prerequisite('profile/account-a', async () => { ready++; });
  });
  assert.equal(ready, 2); // Never cache success across separate sessions.
  const repaired = fs.existsSync('repaired');
  assert.equal(attempts, repaired ? 2 : 1);
  assert.equal(assertions, repaired ? 2 : 0);
})().catch(error => { console.error(error); process.exitCode = 1; });
"""
    cases = ['first', 'dependent', 'business-failure', 'independent']
    for repaired in (False, True):
        if repaired:
            (tmp_path / 'repaired').touch()
        result, record, coverage = run_cases(tmp_path, cases,
                                            [shutil.which('node'), '-e', script, str(HELPER)])
        assert result.returncode == 1
        assert {k: v['status'] for k, v in coverage.items()} == {
            'first': 'passed' if repaired else 'blocked',
            'dependent': 'passed' if repaired else 'blocked',
            'business-failure': 'failed', 'independent': 'passed',
        }
        if not repaired:
            assert 'orders entry unavailable' in coverage['dependent']['error']
        assert not record.get('event_errors')


@pytest.mark.skipif(not shutil.which('node'), reason='Node required for disposable app')
def test_fresh_app_repeats_case_without_business_state_or_live_database(tmp_path, monkeypatch):
    import urllib.error
    import urllib.request

    # A real HTTP server persists a counter through the same DATABASE_URL contract.
    (tmp_path / 'server.mjs').write_text('''
import http from 'node:http';
import fs from 'node:fs';
const db = process.env.DATABASE_URL;
const server = http.createServer((req, res) => {
  const count = fs.existsSync(db) ? Number(fs.readFileSync(db, 'utf8')) + 1 : 1;
  fs.writeFileSync(db, String(count));
  res.end(String(count));
});
server.listen(Number(process.env.PORT), () =>
  console.log(`Application listening at http://localhost:${server.address().port}`));
''')
    live = tmp_path / 'live.sqlite'
    live.write_text('41')
    monkeypatch.setenv('DATABASE_URL', str(live))
    script = '''
import json, os, urllib.request
from pathlib import Path
assert os.environ['RUN_CASES'] == 'a'
assert urllib.request.urlopen(os.environ['BASE_URL']).read() == b'1'
Path('used-db').write_text(os.environ['DATABASE_URL'])
Path(os.environ['ARC_CHECK_RESULTS']).write_text(
    json.dumps({'case':'a','status':'started'})+'\\n'+json.dumps({'case':'a','status':'passed'})+'\\n')
'''
    for fail in (False, False, True):
        command = [sys.executable, '-c', script + ('\nraise RuntimeError("probe failure")' if fail else '')]
        args = [sys.executable, str(RUNNER), '--fresh-app', '--case', 'a', '--', *command]
        result = subprocess.run(args, cwd=tmp_path, capture_output=True, text=True, timeout=15)
        assert result.returncode == (1 if fail else 0), result.stdout + result.stderr
        record = json.loads((tmp_path / '.agent/checks.jsonl').read_text().splitlines()[-1])
        assert record['isolation']['database'] == 'disposable'
        assert live.read_text() == '41'
        assert not Path((tmp_path / 'used-db').read_text()).exists()
        with pytest.raises(urllib.error.URLError):
            urllib.request.urlopen(record['isolation']['base_url'], timeout=1)


@pytest.mark.skipif(not shutil.which('node'), reason='Node required for disposable app')
def test_fresh_app_startup_failure_leaves_case_unexecuted(tmp_path):
    (tmp_path / 'server.mjs').write_text('throw new Error("bad initialization");')
    result, record, coverage = run_fresh_case(tmp_path, ['a'])
    assert result.returncode != 0
    assert coverage['a']['status'] == 'not_run'
    assert 'bad initialization' in Path(record['server_log']).read_text()


def run_fresh_case(tmp_path, cases):
    args = [sys.executable, str(RUNNER), '--fresh-app']
    for case in cases:
        args += ['--case', case]
    result = subprocess.run([*args, '--', sys.executable, '-c', 'raise AssertionError("must not run")'],
                            cwd=tmp_path, capture_output=True, text=True, timeout=15)
    if len(cases) != 1:
        return result, None, None
    return (result, json.loads((tmp_path / '.agent/checks.jsonl').read_text().splitlines()[-1]),
            json.loads((tmp_path / '.agent/coverage.json').read_text()))


def test_fresh_app_rejects_shared_case_groups(tmp_path):
    result, _, _ = run_fresh_case(tmp_path, ['a', 'b'])
    assert result.returncode == 2
    assert 'requires exactly one --case' in result.stderr
    assert not (tmp_path / '.agent').exists()


@pytest.mark.skipif(not shutil.which('node'), reason='Node required for scenario helper')
@pytest.mark.parametrize('failure', ["error.name = 'TimeoutError';", "error.matcherResult = {timeout: 5000};"])
def test_catching_timeout_outside_scenario_cannot_execute_later_cases(tmp_path, failure):
    script = """
const { scenario } = require(process.argv[1]);
const fs = require('node:fs');
(async () => {
  try {
    for (const id of ['first', 'later']) {
      try { await scenario(id, async () => {
        fs.appendFileSync('attempts', id + '\\n');
        const error = new Error('browser wait exhausted');
        INJECT_FAILURE
        throw error;
      }); } catch (error) { /* Generated wrappers sometimes swallow this. */ }
    }
  } finally { fs.writeFileSync('cleanup', 'ran'); }
})().catch(error => { console.error(error); process.exitCode = 1; });
""".replace('INJECT_FAILURE', failure)
    result, record, coverage = run_cases(tmp_path, ['first', 'later'],
                                        [shutil.which('node'), '-e', script, str(HELPER)])
    assert result.returncode == 1
    assert coverage['first']['status'] == 'failed'
    assert coverage['later']['status'] == 'not_run'
    assert (tmp_path / 'attempts').read_text() == 'first\n'
    assert (tmp_path / 'cleanup').read_text() == 'ran'
