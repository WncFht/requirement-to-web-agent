"""Render observed data, never illustrative values.

Ledger: each row is one archived run; input is cumulative billed prompt usage,
not unique source length; each context point is one HTTP attempt. Output reasoning
is a subset of output. Prices use a common off-peak public tariff for comparison.
Colors: teal=mini6, orange=max in pass chart; component charts have own legends.
One physical axis unit is one token-million, USD, percent, or minute as labeled.
Requires matplotlib; fvstyle is loaded from --style-dir or the local skill path.
"""

import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
parser = argparse.ArgumentParser()
parser.add_argument(
    "--style-dir",
    type=Path,
    default=Path.home() / ".agents/skills/figure-viz/assets/mpl",
)
args = parser.parse_args()
sys.path.insert(0, str(args.style_dir))
import matplotlib

matplotlib.use("Agg")
import fvstyle as fv
import matplotlib.pyplot as plt
import numpy as np

fv.apply_rc("paper")
plt.rcParams.update({"font.size": 11, "axes.labelsize": 11, "legend.fontsize": 10})
C = fv.HUES
N = fv.NEUTRALS
runs = json.loads((HERE / "data/runs.json").read_text())
order = ["d81d5ea6b161", "f08fa8bc9e5e", "99b4dd42f27b", "24aa07847977", "b8430744eb4d"]
runs = sorted(runs, key=lambda r: order.index(r["run_id"]))
labels = ["12306 low", "12306 max", "BookStack low", "Ctrip low", "Keep low"]
y = np.arange(5)
audit = {}


def canvas(width=8, height=4):
    fig, ax = plt.subplots(figsize=(width, height))
    fig.subplots_adjust(left=0.23, right=0.94, bottom=0.20, top=0.93)
    ax.spines[["top", "right"]].set_visible(False)
    return fig, ax


def finish(fig, name, caption):
    fig.text(0.5, 0.035, caption, ha="center", fontsize=9, color=N["baseline"])
    fig.canvas.draw()
    # Separate axes in the token chart deliberately measure different quantities.
    audit[name] = fv.audit(
        fig,
        scoped_ignore=[("missing-axis-label", 1)]
        if name == "02-token-composition"
        else [],
    )
    fig.savefig(HERE / "figures" / f"{name}.png", dpi=180)
    fig.savefig(HERE / "figures" / f"{name}.svg")
    plt.close(fig)


fig, ax = canvas()
ax.barh(
    y,
    [100 * r["pass_rate"] for r in runs],
    color=[C["vorange"] if r["effort"] == "max" else C["vteal"] for r in runs],
    height=0.58,
)
ax.set_yticks(y, labels)
ax.invert_yaxis()
ax.set_xlim(0, 125)
ax.set_xticks([0, 25, 50, 75, 100])
ax.set_xlabel("Scenario pass rate (%)")
for i, r in enumerate(runs):
    ax.text(
        100 * r["pass_rate"] + 1.4,
        i,
        f"{r['passed']}/{r['total']}  {100 * r['pass_rate']:.1f}%",
        va="center",
        fontsize=10,
    )
finish(
    fig,
    "01-pass-rate",
    "Five archived runs; one max run; scenario counts differ across benchmarks.",
)

fig, axs = plt.subplots(1, 2, figsize=(9, 4.3))
fig.subplots_adjust(left=0.19, right=0.98, bottom=0.23, top=0.88, wspace=0.42)
for ax in axs:
    ax.spines[["top", "right"]].set_visible(False)
    ax.set_yticks(y, labels if ax is axs[0] else [])
    ax.invert_yaxis()
axs[0].barh(
    y, [r["cached_tokens"] / 1e6 for r in runs], color=C["vteal"], label="Cached"
)
axs[0].barh(
    y,
    [r["uncached_tokens"] / 1e6 for r in runs],
    left=[r["cached_tokens"] / 1e6 for r in runs],
    color=C["vorange"],
    label="Uncached",
)
axs[0].set_xlabel("Cumulative input (M tokens)")
axs[0].legend(loc="lower right", frameon=False)
axs[1].barh(
    y,
    [r["nonreasoning_output_tokens"] / 1e3 for r in runs],
    color=C["vviolet"],
    label="Other output",
)
axs[1].barh(
    y,
    [r["reasoning_tokens"] / 1e3 for r in runs],
    left=[r["nonreasoning_output_tokens"] / 1e3 for r in runs],
    color=C["vcoral"],
    label="Reasoning",
)
axs[1].set_xlabel("Output (K tokens)")
axs[1].legend(loc="lower right", frameon=False)
finish(
    fig,
    "02-token-composition",
    "Reasoning is included in output; accumulated prompt usage repeats history.",
)

fig, ax = canvas(width=8, height=4.5)
fig.subplots_adjust(left=0.12, right=0.98, bottom=0.19, top=0.95)
import csv

calls = list(csv.DictReader((HERE / "data/http_calls.csv").open()))
bench_colors = {
    "12306": C["vteal"],
    "bookstack": C["vviolet"],
    "ctrip": C["vcoral"],
    "keep": C["vorange"],
}
for r, label in zip(runs, labels):
    rows = [c for c in calls if c["run_id"] == r["run_id"]]
    ax.plot(
        [int(c["request"]) for c in rows],
        [int(c["input_tokens"]) / 1000 for c in rows],
        label=label,
        color=bench_colors[r["bench"]],
        ls="--" if r["effort"] == "max" else "-",
        lw=2,
    )
ax.set_xlim(0, 85)
ax.set_ylim(0, 360)
ax.set_xlabel("HTTP attempt")
ax.set_ylabel("Input per attempt (K tokens)")
ax.legend(frameon=False, ncol=2, loc="upper left")
finish(
    fig,
    "03-context-growth",
    "Four colors identify benchmarks; dashed teal identifies the 12306 max run.",
)

fig, ax = canvas()
left = np.zeros(5)
for field, rate, label, color in [
    ("cached_tokens", 0.003, "Cached input", C["vteal"]),
    ("uncached_tokens", 0.15, "Uncached input", C["vorange"]),
    ("output_tokens", 0.6, "Output", C["vcoral"]),
]:
    vals = np.array([r[field] * rate / 1e6 for r in runs])
    ax.barh(y, vals, left=left, color=color, label=label, height=0.58)
    left += vals
ax.set_yticks(y, labels)
ax.invert_yaxis()
ax.set_xlim(0, 0.27)
ax.set_xlabel("Estimated USD at the same off-peak tariff")
for i, v in enumerate(left):
    ax.text(v + 0.004, i, f"${v:.3f}", va="center", fontsize=10)
ax.legend(loc="lower right", frameon=False)
finish(
    fig,
    "04-comparable-cost",
    "DeepSeek public tariff retrieved 2026-11-10; gateway invoices are unavailable.",
)

fig, ax = canvas()
ax.barh(
    y,
    [r["llm_seconds"] / 60 for r in runs],
    color=C["vteal"],
    label="Model request time",
    height=0.58,
)
ax.barh(
    y,
    [r["bash_seconds"] / 60 for r in runs],
    left=[r["llm_seconds"] / 60 for r in runs],
    color=C["vorange"],
    label="Bash time",
    height=0.58,
)
ax.set_yticks(y, labels)
ax.invert_yaxis()
ax.set_xlim(0, 45)
ax.set_xlabel("Logged duration (minutes)")
ax.legend(loc="lower right", frameon=False)
finish(
    fig,
    "05-time-composition",
    "Model and bash durations exclude small orchestration gaps; no API failures observed.",
)
counts = json.loads((HERE / "data/failure_counts.json").read_text())
fig, ax = canvas(width=8, height=4.6)
fig.subplots_adjust(bottom=.30)
left = np.zeros(5)
for key, label, color in [
    ('entry-or-semantics', 'Entry / UI semantics', C['vteal']),
    ('text-extraction', 'Test text extraction', C['vorange']),
    ('data-or-timing', 'Data / timing', C['vviolet']),
    ('business-or-unresolved', 'Business / unresolved', C['vcoral']),
]:
    vals = np.array([counts[r['run_id']].get(key,0) for r in runs])
    ax.barh(y, vals, left=left, color=color, label=label, height=.58)
    left += vals
ax.set_yticks(y, labels)
ax.invert_yaxis()
ax.set_xlim(0,70)
ax.set_xlabel('Failed scenarios grouped by first failure')
ax.legend(loc='upper center',bbox_to_anchor=(.5,-.19),ncol=2,frameon=False)
finish(fig,'06-first-failure','Failure class describes where execution stops; it does not assign responsibility.')
(HERE / "data/figure-audit.json").write_text(
    json.dumps(audit, indent=2, ensure_ascii=False) + "\n"
)
print(json.dumps(audit, indent=2, ensure_ascii=False))
