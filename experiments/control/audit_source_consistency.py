"""Recheck archived public-source arithmetic and generated-test action fidelity offline."""
import json,hashlib,re
from pathlib import Path
root=Path.cwd();base=root/'results/c78ab2a-variance-20261201/runs/7ce5e6a7292f/artifact'
yaml=(base/'.arc_requirements/requirements.yaml').read_text();test=(base/'tests/check.cjs').read_text()
def scene(id):
 start=yaml.index('- id: '+id+'\n');end=yaml.find('\n      - id: SCN-',start+1)
 return yaml[start:end if end!=-1 else None]
def testscene(id):
 start=test.index("if (should('"+id+"'))");end=test.find("\n  if (should('",start+1)
 return test[start:end if end!=-1 else None]
rows=[('East',1200),('North',800),('East',600),('East',600),('South',1000)]
sums={}
for k,v in rows:sums[k]=sums.get(k,0)+v
assert sums=={'East':2400,'North':800,'South':1000} and sum(sums.values())==4200
copy=testscene('SCN-REQ-3-2-1-01')
assert "waitText(cell(page, 'E2'), '3')" in copy
v=testscene('SCN-REQ-5-2-1-02')
assert "type('120')" in v and "type('100')" in v and "type('101')" not in v
out={'scope':'Public-source consistency and generated-test fidelity audit; no official per-case result or paid run',
'run_id':'7ce5e6a7292f','requirement_sha256':hashlib.sha256(yaml.encode()).hexdigest(),
'generated_test_sha256':hashlib.sha256(test.encode()).hexdigest(),
'pivot_conflict':{'scenario':'SCN-REQ-5-3-1-01','source_excerpt':scene('SCN-REQ-5-3-1-01'),
'input_rows':rows,'arithmetic_sum':sums,'arithmetic_total':4200,'literal_then':{'East':1800,'North':1500,'South':1000,'Grand Total':4300},
'generated_test_excerpt':testscene('SCN-REQ-5-3-1-01'),'trajectory_expectation_edit_message':212,
'conclusion':'Given and SUM description contradict literal Then; generated expectation agrees with arithmetic. Must report source conflict, not silently certify full fidelity.'},
'copy_expectation_correction':{'scenario':'SCN-REQ-3-2-1-01','source_excerpt':scene('SCN-REQ-3-2-1-01'),
'generated_test_excerpt':copy,'arithmetic':{'D1':1,'absolute_B1':2,'E2':3},
'conclusion':'Changing expected E2 from 5 to 3 is justified by source inputs and relative-reference semantics. Final test still omits source-required G1 and refresh checks.'},
'validation_omission':{'scenario':'SCN-REQ-5-2-1-02','source_excerpt':scene('SCN-REQ-5-2-1-02'),
'generated_test_excerpt':v,'required_invalid_values':[120,101],'tested_invalid_values':[120],
'conclusion':'Generated test omits explicit near-boundary invalid input 101; executing the scenario ID does not certify every required action.'}}
Path('experiments/control/source-consistency-audit.json').write_text(json.dumps(out,ensure_ascii=False,indent=2)+'\n')
print('Confirmed pivot source conflict and missing 101 boundary action')
