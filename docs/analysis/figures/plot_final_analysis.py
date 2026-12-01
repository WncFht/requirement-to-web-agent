"""Frozen-source outcomes; no causal gains inferred from independent generations.

Semantic ledger: each small teal dot is one valid formal result; a diamond and
horizontal span represent mean +/- sample SD, not a confidence interval. Ctrip
includes two verified prior runs; all other tasks use the new batch. Sheet
failure is a separate zero-score triangle. Heatmap cells are counts from fixed
historical replays, never official per-case results. Geometry ledger: task rows
have equal pitch, rate axes start at zero; heatmap equal cells encode modules,
with color normalized by the module's scenario count. All source hashes saved.
"""
import hashlib
import json
import os
import sys
from pathlib import Path

skill = Path(os.environ.get('FIGURE_VIZ_ROOT', Path.home()/'.agents/skills/figure-viz'))
sys.path.insert(0, str(skill/'assets/mpl'))
import fvstyle as fv
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np

root = Path(__file__).resolve().parents[3]
out = Path(__file__).resolve().parent
sources = ['variance-final-summary.json', 'variance-case-analysis.json', 'variance-results.json']
data = {name: json.loads((root/'experiments/control'/name).read_text()) for name in sources}
summary = data[sources[0]]
tasks = list(summary['tasks'])
labels = {'ctrip':'携程', '12306':'12306', 'bookstack':'Bookstack', 'keep':'Keep',
          'prestashop':'PrestaShop', 'stackoverflow':'Stack Overflow', 'github':'GitHub*', 'sheet':'Sheet'}
fv.apply_rc('paper')
plt.rcParams.update({'font.size':11, 'axes.labelsize':11, 'xtick.labelsize':10, 'ytick.labelsize':11})
teal, coral = fv.HUES['vteal'], fv.HUES['vcoral']
ink, gray, mist = (fv.NEUTRALS[k] for k in ['vink','baseline','vmist'])
problems = {}


def save(fig, name, **audit_args):
    fig.canvas.draw()
    issues = fv.audit(fig, print_slot=12, **audit_args)
    problems[name] = issues
    print(name, issues)
    for ext in ['png','svg','pdf']:
        fig.savefig(out/f'2026-12-01-{name}.{ext}', dpi=170, facecolor=fv.NEUTRALS['paper'])
    svg = out/f'2026-12-01-{name}.svg'
    svg.write_text('\n'.join(line.rstrip() for line in svg.read_text().splitlines())+'\n')
    plt.close(fig)


fig, (rate, score) = plt.subplots(1, 2, figsize=(12,6), sharey=True)
fig.subplots_adjust(left=.16,right=.97,top=.82,bottom=.18,wspace=.24)
for i,key in enumerate(tasks):
    t = summary['tasks'][key]
    values = np.array(t['passed'])/t['execution_total']*100
    jitter = np.linspace(-.13,.13,len(values))
    rate.scatter(values, i+jitter, s=36,color=teal,zorder=3)
    s = t['score']
    score.errorbar(s['mean'],i,xerr=s['sample_standard_deviation'],fmt='D',
                   color=teal,capsize=4,markersize=6,zorder=3)
rate.set_yticks(range(8), [f"{labels[k]}  n={len(summary['tasks'][k]['passed'])}" for k in tasks])
rate.set_ylim(7.6,-.6)
rate.set_xlim(0,105);score.set_xlim(-3,145);score.set_xticks([0,25,50,75,100,125])
rate.set_xlabel('正式通过率（%）；每点一次生成');score.set_xlabel('成本调整分 S：均值 ± 样本标准差')
rate.set_title('(a) 同源码的生成质量',loc='left',pad=14)
score.set_title('(b) 质量与平台计分费用共同决定',loc='left',pad=14)
for ax in [rate,score]:
    ax.spines[['top','right','left']].set_visible(False)
    ax.grid(axis='x',color=mist,linewidth=.7);ax.tick_params(axis='y',length=0)
score.scatter([0],[7.28],marker='v',color=coral,s=55)
fig.text(.04,.95,'冻结 c78ab2a：方差取决于任务；成功样本接近也会有生成失败',fontsize=16,color=ink)
fig.text(.04,.89,'携程含此前两次同源码样本；其他为新批次。S 的横线是样本标准差，不是置信区间。',color=gray,fontsize=11)
fig.text(.04,.07,'Sheet 三角形：另一次生成超时，S=0。GitHub*：第三次费用未完整结算，S 统计为暂定值。',color=gray,fontsize=10)
# Each task row repeats one semantic series; matplotlib emits many artists per errorbar.
save(fig,'正式复测分布',scoped_ignore=[('missing-axis-label', score),
    ('legend-coverage', rate), ('legend-coverage', score), ('palette-overflow', score)])

case = data['variance-case-analysis.json']
run_ids = ['e077c276ce78','1acf1de0c2de','ddd34ccb7cf8','7fea1493eaaf']
mods = list(case['modules'])
counts = np.array([[case['modules'][m]['passed'][r] for m in mods] for r in run_ids])
totals = np.array([case['modules'][m]['total'] for m in mods])
fig,ax = plt.subplots(figsize=(12,4.8))
fig.subplots_adjust(left=.15,right=.91,top=.75,bottom=.24)
img=ax.imshow(counts/totals,cmap=fv.ramp_cmap('seq'),vmin=0,vmax=1,aspect='auto')
for i in range(4):
    for j in range(len(mods)):
        ax.text(j,i,f'{counts[i,j]}/{totals[j]}',ha='center',va='center',color=ink,fontsize=11)
ax.set_xticks(range(len(mods)),mods)
ax.set_yticks(range(4),['初次 94','复现 107','新样本 63','新样本 49'])
ax.set_xlabel('公开需求模块；各模块用例数不同');ax.set_ylabel('同源码独立生成')
cbar=fig.colorbar(img,ax=ax,fraction=.025,pad=.03)
cbar.set_label('诊断通过比例');cbar.set_ticks([0,.5,1],labels=['0%','50%','100%'])
fig.text(.04,.94,'携程：总数波动包含模块间交换，以及共享入口造成的成批阻断',fontsize=15,color=ink)
fig.text(.04,.85,'固定历史重放：31 项始终通过、27 项始终未通过、94 项发生切换。',fontsize=11,color=gray)
fig.text(.04,.09,'仅为本地历史诊断。四次总数与正式相同，不证明官方逐项结果相同；颜色仅表示模块内比例。',fontsize=10,color=gray)
save(fig,'携程模块变化')

records=[r for r in data['variance-results.json']['records'] if r.get('upstream_scoring') and r.get('classification')!='infrastructure_failure']
# Plot only records with a valid formal business result; retain failure separately in report.
records=[r for r in records if r.get('passed') is not None and r.get('total') and r['status']=='PASSED']
fig,ax=plt.subplots(figsize=(11,7))
fig.subplots_adjust(left=.12,right=.95,top=.82,bottom=.28)
markers = ['o','s','^','D','v','P','X','h']
for key, marker in zip(tasks, markers):
    rs=[r for r in records if r['task']==key]
    xs=[r['platform_cny'] for r in rs];ys=[100*r['passed']/r['total'] for r in rs]
    ax.scatter(xs,ys,color=teal,s=65,marker=marker,label=labels[key])
ax.set(xlim=(0,2.4),ylim=(0,108),xlabel='平台计分费用 C（CNY）',ylabel='正式通过率（%）')
ax.spines[['top','right']].set_visible(False);ax.grid(color=mist,linewidth=.6)
fig.legend(*ax.get_legend_handles_labels(),loc='lower center',bbox_to_anchor=(.53,.105),ncol=4,frameon=False)
fig.text(.05,.95,'相近费用下，质量差异仍然很大',fontsize=16,color=ink)
fig.text(.05,.88,'每点为新批次的一个有效正式运行；不同任务的点不能证明代码改动的因果收益。',fontsize=10,color=gray)
fig.text(.05,.05,'21 个有效样本；失败另列。平台费用用于 S，实际匹配扣费用于预算。GitHub* 第三次费用暂定。',fontsize=10,color=gray)
save(fig,'质量与费用')

(out/'2026-12-01-最终分析图数据.json').write_text(json.dumps({
    'source_sha256':{n:hashlib.sha256((root/'experiments/control'/n).read_bytes()).hexdigest() for n in sources},
    'formal_summary':summary,'ctrip_module_counts':counts.tolist(),'ctrip_module_totals':totals.tolist(),
    'ctrip_run_ids':run_ids,'cost_plot_run_ids':[r['run_id'] for r in records]
},ensure_ascii=False,indent=2)+'\n')
(out/'2026-12-01-最终分析图审计.txt').write_text(str(problems)+'\n')
