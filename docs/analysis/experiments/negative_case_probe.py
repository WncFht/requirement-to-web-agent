"""Compare minimal requirement-preserving self-check repairs against known mutations.

Only public requirements and archived generated self-checks are used. No official
executable tests are loaded. Run under Node 22 through PATH.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time
from zipfile import ZipFile

CASES = [
    ('SCN-REQ-5.3-02', 'SCN-REQ-5.3-01', 'Traveler list', 'travelers',
     "await h.openTravelers(page, 'ctrip_traveler_create@example.com'); await expect(page.getByRole('listitem', { name: 'Record Wang Wu 53', exact: true })).toBeVisible(); const before = await page.getByRole('region', { name: 'Traveler list' }).getByRole('listitem').count();",
     "h.openTravelers(page, 'ctrip_traveler_create@example.com')",
     "await expect(page.getByRole('region', { name: 'Add traveler' })).toContainText('Enter a full name'); await expect(page.getByRole('region', { name: 'Traveler list' }).getByRole('listitem')).toHaveCount(before);"),
    ('SCN-REQ-5.9-03', 'SCN-REQ-5.9-01', 'Invoice title list', 'invoices',
     "await h.openInvoices(page, 'ctrip_invoice_create@example.com'); await expect(page.getByRole('listitem', { name: 'Record Shanghai Create Technology Co., Ltd.', exact: true })).toBeVisible(); const before = await page.getByRole('region', { name: 'Invoice title list' }).getByRole('listitem').count();",
     "h.openInvoices(page, 'ctrip_invoice_create@example.com')",
     "await expect(page.getByRole('region', { name: 'Add invoice title' })).toBeVisible(); await expect(page.getByRole('region', { name: 'Invoice title list' }).getByRole('listitem')).toHaveCount(before); await expect(page.getByRole('listitem', { name: 'Record Missing tax ID title', exact: true })).toHaveCount(0);"),
]
GUARDS = [
    ("if (!form.name.trim()) return setFormAlert('Enter a full name');", 'travelers', '!form.name.trim()', 'Enter a full name'),
    ("if (!form.name.trim() || !form.taxpayer_id.trim()) return setFormAlert('Enter invoice title and taxpayer ID');", 'invoices', '!form.name.trim() || !form.taxpayer_id.trim()', 'Enter invoice title and taxpayer ID'),
]
LOADED = """
  const loadedList = async (page, open, type, name) => {
    const response = page.waitForResponse(r => new URL(r.url()).pathname === '/api/records/' + type
      && r.request().method() === 'GET');
    await open();
    const result = await response;
    expect(result.ok()).toBe(true);
    const { records } = await result.json();
    await expect(page.getByRole('region', { name, exact: true }).getByRole('listitem')).toHaveCount(records.length);
    return records.length;
  };
"""


def replace_once(source, old, new):
    if source.count(old) != 1:
        raise ValueError('Unexpected archived source; refusing approximate replacement: ' + old[:100])
    return source.replace(old, new)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--dependencies', type=Path, required=True)
    parser.add_argument('--playwright', type=Path, required=True)
    parser.add_argument('--runner', type=Path, required=True)
    args = parser.parse_args()
    work = args.output.resolve()
    work.mkdir(parents=True, exist_ok=False)
    with ZipFile(args.archive) as archive:
        for item in archive.infolist():
            path = Path(item.filename)
            if item.is_dir() or not path.parts or path.parts[0] != 'template':
                continue
            relative = Path(*path.parts[1:])
            if '..' in relative.parts or not relative.parts:
                continue
            if relative.parts[0] not in {'src', 'tests', 'scripts', 'public'} and str(relative) not in {
                'server.mjs', 'app.jsx', 'style.css', 'package.json',
            }:
                continue
            target = work / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(archive.read(item))
    (work / 'node_modules').symlink_to(args.dependencies.resolve(), target_is_directory=True)
    lib = work / 'tests/lib.cjs'
    lib.write_text(lib.read_text().replace('/opt/arcbench/node_modules/playwright/test', str(args.playwright.resolve() / 'test'))
                   .replace('/opt/arcbench/node_modules/playwright', str(args.playwright.resolve())))
    # Bound diagnostic failures; both arms use the same assertion timeout.
    lib.write_text(lib.read_text().replace("const { expect } = require(", "const { expect: rawExpect } = require(")
                   .replace('const BASE =', 'const expect = rawExpect.configure({ timeout: 1800 });\nconst BASE ='))
    checks = work / 'tests/scenarios/req5.cjs'
    original_checks = checks.read_text()
    fixed = replace_once(original_checks, '  const { expect } = h;', '  const { expect } = h;' + LOADED)
    for case, preceding, region, kind, before, open_call, then in CASES:
        fixed = replace_once(fixed, before, f"const before = await loadedList(page, () => {open_call}, '{kind}', '{region}');")
        fixed = replace_once(fixed, then, then + f" await loadedList(page, () => page.reload(), '{kind}', '{region}'); await expect(page.getByRole('region', {{ name: '{region}' }}).getByRole('listitem')).toHaveCount(before);")
    count_only = fixed
    for case, preceding, region, kind, before, open_call, then in CASES:
        count_only = replace_once(count_only, f" await loadedList(page, () => page.reload(), '{kind}', '{region}'); await expect(page.getByRole('region', {{ name: '{region}' }}).getByRole('listitem')).toHaveCount(before);", '')
    (work / 'tests/ordered.cjs').write_text("""
const h = require('./lib.cjs');
const r = require('./scenarios/req5.cjs')(h);
const preceding = %s;
const selected = process.env.RUN_CASES;
h.run({ [selected]: async page => { const previous = await global.__browser.newPage(); try { await r[preceding[selected]](previous); } finally { await previous.close(); } await r[selected](page); } })
  .catch(e => { console.error(e); process.exitCode = 1; });
""" % json.dumps({c[0]: c[1] for c in CASES}))
    profile = work / 'src/Profile.jsx'
    original_profile = profile.read_text()
    server = work / 'server.mjs'
    original_server = server.read_text()
    variants = [
        ('original-ordered', False, 'normal', 'tests/ordered.cjs'),
        ('original-alone', False, 'normal', 'tests/check.cjs'),
        ('fixed-alone', True, 'normal', 'tests/check.cjs'),
        ('original-hidden-write', False, 'hidden-write', 'tests/ordered.cjs'),
        ('count-only-hidden-write', True, 'hidden-write', 'tests/check.cjs'),
        ('fixed-hidden-write', True, 'hidden-write', 'tests/check.cjs'),
        ('fixed-no-validation', True, 'no-validation', 'tests/check.cjs'),
        ('fixed-presentation-only', True, 'presentation-only', 'tests/check.cjs'),
        ('fixed-delayed-read', True, 'delayed-read', 'tests/check.cjs'),
    ]
    rows = []
    for name, repaired, mutation, command in variants:
        checks.write_text(count_only if name == 'count-only-hidden-write' else fixed if repaired else original_checks)
        text = original_profile
        if mutation in {'hidden-write', 'no-validation'}:
            for guard, kind, condition, message in GUARDS:
                replacement = '' if mutation == 'no-validation' else (
                    f"if ({condition}) {{ await api('/api/records/{kind}', {{ method: 'POST', body: form }}); return setFormAlert('{message}'); }}")
                text = replace_once(text, guard, replacement)
        if mutation == 'presentation-only':
            text = text.replace('className="record-row"', 'className="probe-row"')
        profile.write_text(text)
        server_text = original_server
        if mutation == 'delayed-read':
            server_text = replace_once(server_text, "res.json({ records: getRecords(user.id, req.params.type) });",
                                       "setTimeout(() => res.json({ records: getRecords(user.id, req.params.type) }), 650);")
        server.write_text(server_text)
        subprocess.run(['npm', 'run', 'build'], cwd=work, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for case, *_ in CASES:
            started = time.monotonic()
            result = subprocess.run([sys.executable, str(args.runner.resolve()), '--fresh-app', '--case', case,
                                     '--', 'node', command], cwd=work, capture_output=True, text=True, timeout=45)
            record = json.loads((work / '.agent/checks.jsonl').read_text().splitlines()[-1])
            row = {'variant': name, 'case': case, 'exit_code': result.returncode,
                   'seconds': round(time.monotonic() - started, 3), 'result': record['case_results'][case]}
            rows.append(row)
            print(name, case, row['result']['status'], row['seconds'], flush=True)
            (work / 'report.json').write_text(json.dumps({'rows': rows, 'archive_sha256': hashlib.sha256(args.archive.read_bytes()).hexdigest()}, ensure_ascii=False, indent=2) + '\n')
    # Preserve the exact minimal test repair for review, restore the correct application.
    checks.write_text(fixed)
    profile.write_text(original_profile)
    server.write_text(original_server)


if __name__ == '__main__':
    main()
