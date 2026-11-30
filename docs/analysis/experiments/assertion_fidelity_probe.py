"""Public wrong-password mutation: generic family check versus exact scenario."""
from pathlib import Path
import argparse, subprocess, os, tempfile, time, re, json, sys
ROOT = Path(__file__).resolve().parents[3]
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--app', type=Path, required=True, help='Unmodified built Ctrip run archive')
parser.add_argument('--node', required=True, help='Node 22+ executable')
parser.add_argument('--playwright', type=Path, required=True, help='Local Playwright module directory')
parser.add_argument('--output', type=Path, required=True)
args = parser.parse_args()
app = args.app.resolve()
node = args.node
original=(app/'server.mjs').read_text()
old="if (!user || user.password !== password) return res.status(401).json({ error: 'Incorrect account or password' });"
assert original.count(old)==1
exact=r'''
const { chromium } = require('/tmp/three-run-review/node_modules/playwright');
const assert = require('node:assert/strict');
const { scenario } = require('./scripts/scenario.cjs');
(async()=>{const browser=await chromium.launch({headless:true});try{
await scenario('SCN-REQ-1.3-06',async()=>{
 const context=await browser.newContext();const page=await context.newPage();page.setDefaultTimeout(1500);
 try {
 await page.goto(process.env.BASE_URL);
 await page.getByRole('link',{name:'Log in and Register',exact:true}).click();
 await page.getByRole('textbox',{name:'Account',exact:true}).fill('ctrip_user@example.com');
 await page.getByRole('textbox',{name:'Password',exact:true}).fill('WrongPassword123');
 await page.getByRole('checkbox',{name:'Agree to terms',exact:true}).check();
 await page.getByRole('button',{name:'Log in',exact:true}).click();
 await page.getByRole('alert').filter({hasText:'Incorrect account or password'}).waitFor();
 assert.equal(await page.getByRole('button',{name:'My account',exact:true}).count(),0);
 await page.getByRole('textbox',{name:'Account',exact:true}).waitFor();
 await page.reload();
 await page.getByRole('link',{name:'Log in and Register',exact:true}).waitFor();
 assert.equal(await page.getByRole('button',{name:'My account',exact:true}).count(),0);
 } finally {await context.close()}
});}finally{await browser.close()}})().catch(e=>{console.error(e);process.exitCode=1});
'''
exact = exact.replace("'/tmp/three-run-review/node_modules/playwright'", json.dumps(str(args.playwright.resolve())))
rows=[]
# Keep the source archive and original replay unchanged.
with tempfile.TemporaryDirectory(prefix='fidelity-') as folder:
 p=Path(folder)
 for f in ['server.mjs','package.json']:(p/f).write_bytes((app/f).read_bytes())
 for f in ['dist','public','node_modules','scripts']:(p/f).symlink_to((app/f).resolve(),target_is_directory=True)
 (p/'tests').mkdir();generic=(app/'tests/allcheck.cjs').read_text().replace("'/opt/arcbench/node_modules/playwright'", json.dumps(str(args.playwright.resolve())));(p/'tests/generic.cjs').write_text(generic);(p/'exact.cjs').write_text(exact)
 for variant in ['original','accept-wrong-password']:
  (p/'server.mjs').write_text(original if variant=='original' else original.replace(old,"if (!user) return res.status(401).json({ error: 'Incorrect account or password' });"))
  log=p/'server.log'
  with log.open('w') as stream:
   server=subprocess.Popen([node,'server.mjs'],cwd=p,env={**os.environ,'PORT':'0','DATABASE_URL':str(p/(variant+'.sqlite'))},stdout=stream,stderr=subprocess.STDOUT)
   try:
    for _ in range(100):
     m=re.search(r'Application listening at http://localhost:(\d+)',log.read_text())
     if m:break
     if server.poll() is not None:raise RuntimeError(log.read_text())
     time.sleep(.05)
    else:raise RuntimeError('readiness timeout')
    for kind,script in [('generic','tests/generic.cjs'),('exact','exact.cjs')]:
     started=time.monotonic();r=subprocess.run([sys.executable,str(ROOT/'web_template/scripts/run_check.py'),'--case','SCN-REQ-1.3-06','--',node,script],cwd=p,env={**os.environ,'BASE_URL':'http://127.0.0.1:'+m[1],'RUN_CASES':'SCN-REQ-1.3-06'},capture_output=True,text=True,timeout=25)
     record=json.loads(re.findall(r'<check_record>([^\n]+)</check_record>',r.stdout)[-1]);row={'variant':variant,'suite':kind,'seconds':round(time.monotonic()-started,3),'exit_code':r.returncode,'case':record['case_results']};rows.append(row)
     print(json.dumps(row),flush=True)
   finally:server.terminate();server.wait(timeout=5)
args.output.write_text(json.dumps(rows,ensure_ascii=False,indent=2)+'\n')
