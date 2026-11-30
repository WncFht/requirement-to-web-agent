// Re-run a frozen subset of the archived agent's self-tests on the same variants.
import { readFile, writeFile, cp, mkdir } from 'node:fs/promises';
import { join, resolve } from 'node:path';
import { execFile } from 'node:child_process';
import { promisify } from 'node:util';
const execute=promisify(execFile);
const [reportArg,sourceArg,outputArg]=process.argv.slice(2);
if(!outputArg) throw new Error('Usage: node compare_generated_self_checks.mjs PROBE_JSON ARCHIVED_APP OUTPUT_JSON');
const probe=JSON.parse(await readFile(resolve(reportArg),'utf8'));const source=resolve(sourceArg);
const ids=['SCN-REQ-1.1-01','SCN-REQ-3.5.1-01','SCN-REQ-6.5-01','SCN-REQ-6.5-03'];
const reports=[];
for(const variant of probe.results){
 const dir=join(probe.work,variant.variant);await cp(join(source,'tests'),join(dir,'tests'),{recursive:true});
 await mkdir(join(dir,'scripts'),{recursive:true});await cp(join(source,'scripts/scenario.cjs'),join(dir,'scripts/scenario.cjs'));
 const ledger=join(dir,'self-cases.jsonl');await writeFile(ledger,'');let code=0,log='';
 try {const result=await execute(process.execPath,['tests/check.cjs'],{cwd:dir,env:{...process.env,CHECK_CASES:ids.join(','),ARC_CHECK_RESULTS:ledger},timeout:65000,maxBuffer:1024*1024});log=result.stdout+result.stderr;}
 catch(e){code=e.code;log=(e.stdout||'')+(e.stderr||'');}
 await writeFile(join(dir,'self.log'),log);
 const events=(await readFile(ledger,'utf8')).trim().split('\n').filter(Boolean).map(JSON.parse);
 const cases=Object.fromEntries(ids.map(id=>[id,events.filter(e=>e.case===id).at(-1)?.status||'not_run']));
 const result={variant:variant.variant,code,cases};reports.push(result);console.log(JSON.stringify(result));
}
await writeFile(resolve(outputArg),JSON.stringify({ids,reports},null,2)+'\n');
