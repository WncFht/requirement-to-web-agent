"""Local evidence probes against frozen harness code; never submits or edits an app archive."""
import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path

BROWSER_PROBE = r'''
const {chromium}=require(process.argv[2]);
const {checkControls}=require(process.argv[3]);
(async()=>{let browser;const results=[];try{
 browser=await chromium.launch();const page=await browser.newPage();
 await page.setContent('<button>My Passengers</button>');
 const source={source:'synthetic-public-contract',quote:'"My Passengers"(role=link)',name:'My Passengers'};
 for(const roles of [['button'],['link']]){
  try{await checkControls(page,[{...source,roles}]);results.push({roles,passed:true});}
  catch(e){results.push({roles,passed:false,error:e.message});}
 }
 await page.setContent('<a href="/quick">My Passengers</a><nav aria-label="Information management"><a href="/passengers">My Passengers</a></nav>');
 for(const scope of [undefined,{role:'navigation',name:'Information management'}]){
  try{await checkControls(page,[{...source,roles:['link'],scope,navigation:true}]);results.push({scope:scope||null,passed:true});}
  catch(e){results.push({scope:scope||null,passed:false,error:e.message});}
 }
 console.log(JSON.stringify({scope:'Synthetic real Chromium probes; no official tests or score',results}));
}finally{await browser?.close();}})().catch(e=>{console.error(e);process.exitCode=1});
'''


def probe(source, playwright):
    scripts = source.resolve() / 'web_template/scripts'
    with tempfile.TemporaryDirectory(prefix='arc-evidence-probe-') as folder:
        work = Path(folder)
        (work / 'app.jsx').write_text('export default "working";')
        command = (
            "const {scenario}=require(process.argv[1]);"
            "(async()=>{await scenario('synthetic',async()=>{"
            "require('node:assert/strict').equal(1,1)});})()"
            ".catch(e=>{console.error(e);process.exitCode=1});"
        )
        subprocess.run([sys.executable, str(scripts / 'run_check.py'), '--case', 'synthetic',
                        '--', 'node', '-e', command, str(scripts / 'scenario.cjs')],
                       cwd=work, capture_output=True, text=True, check=True, timeout=10)
        coverage = work / '.agent/coverage.json'
        before = json.loads(coverage.read_text())
        (work / 'app.jsx').write_text('export default "broken after successful check";')
        after = json.loads(coverage.read_text())
        ledger = [json.loads(line) for line in (work / '.agent/checks.jsonl').read_text().splitlines()]
        freshness = {'scope': 'Synthetic source freshness probe; original harness unmodified',
                     'before': before, 'after_source_change': after,
                     'evidence_has_source_hash': any('sha' in k or 'fingerprint' in k for k in ledger[-1])}
        browser_script = work / 'contract-binding.cjs'
        browser_script.write_text(BROWSER_PROBE)
        run = subprocess.run(['node', str(browser_script), str(playwright.resolve()),
                              str(scripts / 'ui_contract.cjs')], capture_output=True,
                             text=True, check=True, timeout=20)
        return {'contract_binding': json.loads(run.stdout), 'evidence_freshness': freshness}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', required=True, type=Path)
    parser.add_argument('--playwright', required=True, type=Path)
    parser.add_argument('--out', required=True, type=Path)
    args = parser.parse_args()
    result = probe(args.source, args.playwright)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n')
    print(json.dumps({'source_change_keeps_pass': result['evidence_freshness']['before'] == result['evidence_freshness']['after_source_change'],
                      'contract_results': [x['passed'] for x in result['contract_binding']['results']]}))
