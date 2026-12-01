"""Formal Ctrip samples from mini6; no lines implying a monotonic or causal trend.

Semantic ledger: one row is one completed official Ctrip run, score in [0,152],
right panel generation time in minutes. Teal denotes selected byte-identical
source samples (two), gray other code variants. Row order is experiment order,
not parentage; see the accompanying report's Mermaid branch DAG for ancestry.
Geometry ledger: equal row pitch, shared y ordering, zero-origin x axes.
Requires the figure-viz skill for palette and actual figure audit.
"""
import json
import os
from pathlib import Path
import sys

skill = Path(os.environ.get('FIGURE_VIZ_ROOT', Path.home()/'.agents/skills/figure-viz'))
sys.path.insert(0,str(skill/'assets/mpl'))
import fvstyle as fv
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

folder=Path(__file__).resolve().parent
rows=json.loads((folder/'2026-12-01-mini6演进数据.json').read_text())['rows']
fv.apply_rc('paper')
plt.rcParams.update({'font.size':10,'axes.labelsize':11,'xtick.labelsize':10,'ytick.labelsize':10})
fig,(score,time)=plt.subplots(1,2,figsize=(12,11.5),sharey=True,gridspec_kw={'width_ratios':[2,1]})
fig.subplots_adjust(left=.39,right=.98,top=.91,bottom=.09,wspace=.2)
selected={'c78ab2a','ee2b5d0'}
y=list(range(len(rows)))
colors=[fv.HUES['vteal'] if r['commit'] in selected else fv.HUES['vgray'] for r in rows]
for ax,values,maximum,label in [(score,[r['passed'] for r in rows],165,'Official passed tests / 152'),(time,[r['generation_seconds']/60 for r in rows],68,'Generation time (minutes)')]:
 ax.scatter(values,y,c=colors,s=48,zorder=3)
 for i,(r,x) in enumerate(zip(rows,values)):
  ax.text(x+2,i,str(r['passed']) if ax is score else f'{x:.1f}',ha='left',va='center',fontsize=9,color=fv.NEUTRALS['vink'])
 ax.set_xlim(0,maximum);ax.set_xlabel(label);ax.set_ylim(len(rows)-.3,-.9)
 ax.spines[['top','right','left']].set_visible(False);ax.grid(axis='x',color=fv.NEUTRALS['vmist'],linewidth=.5)
 ax.tick_params(axis='y',length=0)
score.set_yticks(y,[f"{i+1:02d}  {r['commit']}  {r['label']}" for i,r in enumerate(rows)])
time.tick_params(labelleft=False)
score.set_xticks([0,30,60,90,120,152]);time.set_xticks([0,20,40,60])
fig.text(.045,.97,'Mini6 to current candidate: official Ctrip outcomes',ha='left',va='top',fontsize=16,color=fv.NEUTRALS['vink'])
fig.text(.045,.935,'Teal = the same selected source. Most variants have one sample; scores do not establish causal gains.',ha='left',va='top',fontsize=10,color=fv.NEUTRALS['baseline'])
fig.text(.5,.025,'22 completed formal samples | 152 tests each | Retests, modified diagnostic copies and unfinished runs excluded',ha='center',fontsize=9,color=fv.NEUTRALS['baseline'])
fig.canvas.draw()
# Both panels share categorical row labels on the left; this is a 12-inch report figure.
problems=fv.audit(fig, scoped_ignore=[('missing-axis-label', time)], print_slot=12)
(folder/'2026-12-01-mini6演进图审计.txt').write_text(str(problems)+'\n')
print('AUDIT',problems)
for suffix in ['png','svg','pdf']:
 fig.savefig(folder/f'2026-12-01-mini6演进.{suffix}',dpi=170,facecolor=fv.NEUTRALS['paper'])

# Normalize matplotlib's SVG path formatting for repository whitespace checks.
svg=folder/'2026-12-01-mini6演进.svg'
svg.write_text('\n'.join(line.rstrip() for line in svg.read_text().splitlines())+'\n')
