"""Replay archived Ctrip self-checks with an explicit shared GIVEN prerequisite.

No evaluator tests are used. Broken menu and repaired menu are local copies.
Both arms use the same 1500ms action timeout; business assertions are preserved.
"""
from pathlib import Path
from zipfile import ZipFile
import argparse,json,os,subprocess,sys,time


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('archive',type=Path);p.add_argument('output',type=Path)
    p.add_argument('--dependencies',type=Path,required=True)
    p.add_argument('--playwright',type=Path,required=True)
    args=p.parse_args();work=args.output.resolve();work.mkdir(parents=True,exist_ok=False)
    root=Path(__file__).resolve().parents[3]
    with ZipFile(args.archive) as z:
        for n in z.namelist():
            rel=Path(n)
            if not rel.parts or rel.parts[0]!='template' or n.endswith('/'):continue
            rel=Path(*rel.parts[1:])
            if not rel.parts or '..' in rel.parts:continue
            if rel.parts[0] not in ['public','tests'] and str(rel) not in ['server.mjs','app.jsx','style.css','package.json']:continue
            target=work/rel;target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(z.read(n))
    (work/'node_modules').symlink_to(args.dependencies.resolve(),target_is_directory=True)
    (work/'scripts').mkdir(exist_ok=True)
    (work/'scripts/scenario.cjs').write_bytes((root/'web_template/scripts/scenario.cjs').read_bytes())
    checks=work/'tests/check.cjs';text=checks.read_text().replace('/opt/arcbench/node_modules/playwright',str(args.playwright.resolve()))
    text=text.replace('const { scenario }','const { scenario, prerequisite }')
    text=text.replace('const page = await context.newPage();','const page = await context.newPage(); page.setDefaultTimeout(1500);')
    # Count actual shared entry executions in each arm; business assertions remain untouched.
    old="await login(page, email); await openFlightsMenu(page); await page.getByRole('button', { name: 'More services', exact: true }).click(); await page.getByRole('button', { name: 'Reimbursement vouchers', exact: true }).click();"
    assert text.count(old)==1
    navigation="require('node:fs').appendFileSync('attempts.jsonl', JSON.stringify({case: process.env.RUN_CASES})+'\\n'); await openFlightsMenu(page); await page.getByRole('button', { name: 'More services', exact: true }).click(); await page.getByRole('button', { name: 'Reimbursement vouchers', exact: true }).click();"
    plain=text.replace(old,'await login(page, email); '+navigation)
    gated=text.replace(old,"await login(page, email); await prerequisite('public-voucher-menu', async () => { "+navigation+" });")
    app=work/'app.jsx';fixed=app.read_text()
    broken=fixed.replace('<div className="menu-wrap">','<div className="menu-wrap" onMouseLeave={() => setFlightsOpen(false)}>',1)
    old="<button type=\"button\" className=\"dropdown-item\" onClick={() => setServicesOpen(true)}>More services</button>"
    assert broken.count(old)==1
    broken=broken.replace(old,old.replace('setServicesOpen(true)','setServicesOpen(v => !v)'),1)
    cases=['SCN-REQ-8.2-01','SCN-REQ-8.3-01','SCN-REQ-8.3-02','SCN-REQ-8.3-03','SCN-REQ-8.4-01','SCN-REQ-2.1-01']
    rows=[]
    for variant,source,script in [('broken-plain',broken,plain),('broken-gated',broken,gated),('fixed-gated',fixed,gated)]:
        app.write_text(source);checks.write_text(script);(work/'attempts.jsonl').write_text('')
        subprocess.run(['npm','run','build'],cwd=work,check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        # One external app for this group: the public menu is identical across owner identities.
        log=(work/f'{variant}-server.log').open('w')
        import tempfile,re
        with tempfile.TemporaryDirectory() as db:
            server=subprocess.Popen(['node','server.mjs'],cwd=work,env={**os.environ,'PORT':'0','DATABASE_URL':str(Path(db)/'state.sqlite')},stdout=log,stderr=subprocess.STDOUT)
            try:
                deadline=time.monotonic()+10
                while True:
                    match=re.search(r'Application listening at http://localhost:(\d+)',(work/f'{variant}-server.log').read_text())
                    if match:break
                    if time.monotonic()>deadline:raise RuntimeError('server failed')
                    time.sleep(.05)
                cmd=[sys.executable,str(root/'web_template/scripts/run_check.py')]
                for case in cases:cmd+=['--case',case]
                cmd+=['--','node','tests/check.cjs'];start=time.monotonic()
                result=subprocess.run(cmd,cwd=work,env={**os.environ,'BASE_URL':'http://127.0.0.1:'+match[1],'RUN_CASES':','.join(cases)},capture_output=True,text=True,timeout=90)
                (work/f'{variant}.log').write_text(result.stdout+result.stderr)
                record=json.loads((work/'.agent/checks.jsonl').read_text().splitlines()[-1]);row={'variant':variant,'seconds':round(time.monotonic()-start,3),'exit_code':result.returncode,'entry_attempts':len((work/'attempts.jsonl').read_text().splitlines()),'results':record['case_results']};rows.append(row);print(json.dumps(row,ensure_ascii=False),flush=True)
            finally:server.terminate();server.wait(timeout=10);log.close()
    (work/'report.json').write_text(json.dumps(rows,ensure_ascii=False,indent=2)+'\n')


if __name__=='__main__':main()
