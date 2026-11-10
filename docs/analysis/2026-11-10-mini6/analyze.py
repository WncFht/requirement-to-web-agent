"""Recompute all observed run metrics; no provider calls and no changes to run sources.

Counts: one row per HTTP attempt, assistant turn, or submitted bash action.
Command categories are nonexclusive lexical indicators, not measured human intent.
Prices are counterfactual DeepSeek public-list estimates, not ARC gateway invoices.
"""

from __future__ import annotations

import csv
import hashlib
import json
import re
from collections import Counter
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
ANSI = re.compile(r"\x1b\[[0-9;]*m")
def text_content(message):
    content = message.get("content", "")
    return (
        "\n".join(v.get("text", "") for v in content)
        if isinstance(content, list)
        else str(content or "")
    )


def is_peak(value):
    # No run falls on a Chinese holiday; Sunday is entirely off-peak.
    date = datetime.fromisoformat(value)
    return date.weekday() < 5 and (1 <= date.hour < 4 or 6 <= date.hour < 10)


def write_csv(path, rows):
    if not rows:
        return
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def metrics():
    runs = []
    http_rows = []
    step_rows = []
    action_rows = []
    for tag in ["mini6", "mini6-max"]:
        for manifest in sorted((ROOT / "results" / tag).rglob("metadata.json")):
            meta = json.loads(manifest.read_text())
            site = manifest.parent / "template"
            details = site / ".arc_adapter"
            trajectory = json.loads((details / "trajectory.json").read_text())
            calls = [
                json.loads(l)
                for l in (details / "calls.jsonl").read_text().splitlines()
            ]
            summary = json.loads((details / "run_summary.json").read_text())
            key = meta["run_id"]
            assistants = [m for m in trajectory["messages"] if m["role"] == "assistant"]
            tools = [m for m in trajectory["messages"] if m["role"] == "tool"]
            inp = out = cache = reason = llmtime = price = 0
            for number, c in enumerate(calls, 1):
                u = c.get("usage") or {}
                i = u.get("prompt_tokens", 0)
                o = u.get("completion_tokens", 0)
                h = u.get("prompt_tokens_details", {}).get("cached_tokens", 0)
                r = u.get("completion_tokens_details", {}).get("reasoning_tokens", 0)
                peak = is_peak(c["time"])
                factor = 2 if peak else 1
                cost = factor * (h * 0.003 + (i - h) * 0.15 + o * 0.6) / 1e6
                inp += i
                out += o
                cache += h
                reason += r
                price += cost
                llmtime += c.get("duration_seconds", 0)
                http_rows.append(
                    dict(
                        run_id=key,
                        bench=meta["bench"],
                        effort=meta["reasoning_effort"],
                        request=number,
                        time=c["time"],
                        input_tokens=i,
                        cached_tokens=h,
                        uncached_tokens=i - h,
                        output_tokens=o,
                        reasoning_tokens=r,
                        seconds=c.get("duration_seconds", 0),
                        finish_reason=c.get("finish_reason"),
                        public_price_usd=cost,
                        public_peak=peak,
                    )
                )
            codes = []
            outputchars = 0
            for m in tools:
                text = text_content(m)
                outputchars += len(text)
                match = re.search(r"<returncode>(-?\d+)</returncode>", text)
                if match:
                    codes.append(int(match[1]))
            actions = 0
            categories = Counter()
            scriptstats = Counter()
            toolmap = {m.get("tool_call_id"): m for m in tools}
            for step, m in enumerate(assistants, 1):
                acts = m.get("extra", {}).get("actions", [])
                u = m.get("extra", {}).get("response", {}).get("usage", {})
                step_rows.append(
                    dict(
                        run_id=key,
                        step=step,
                        actions=len(acts),
                        reasoning_chars=len(m.get("reasoning_content") or ""),
                        command_chars=sum(len(a["command"]) for a in acts),
                        input_tokens=u.get("prompt_tokens", 0),
                        output_tokens=u.get("completion_tokens", 0),
                    )
                )
                for a in acts:
                    actions += 1
                    cmd = a["command"]
                    labels = []
                    rules = {
                        "build": r"npm run build|\btsc\b",
                        "install": r"npm install|pip install",
                        "browser": r"playwright|chromium|/tmp/[^ ]*(?:test|smoke|flow|check|regression|cancel)[^ ]*\.(?:py|mjs|js)",
                        "process": r"nohup|\bkill\b|\bps -|\bsleep\b|/tmp/srv",
                        "source_write": r"cat (?:>>?|[^\n]*>)|write_text|write_bytes|open\([^\n]*[\"\x27]w",
                        "submit": r"^echo COMPLETE_TASK_AND_SUBMIT_FINAL_OUTPUT$",
                    }
                    for label, pattern in rules.items():
                        if re.search(pattern, cmd):
                            labels.append(label)
                            categories[label] += 1
                    if not labels:
                        labels = ["inspect_or_other"]
                        categories["inspect_or_other"] += 1
                    # Count authored browser-script heredocs; invocations alone are excluded.
                    authored = (
                        "<<" in cmd
                        and ("playwright" in cmd or "chromium.launch" in cmd)
                        and ("cat >" in cmd or "cat >>" in cmd)
                    )
                    if authored:
                        scriptstats["authored_browser_scripts"] += 1
                        scriptstats["assert_tokens"] += len(
                            re.findall(r"\bassert\s|\bexpect\s*\(", cmd)
                        )
                        scriptstats["fixed_wait_calls"] += len(
                            re.findall(
                                r"wait_for_timeout\s*\(|waitForTimeout\s*\(", cmd
                            )
                        )
                    result = toolmap.get(a.get("tool_call_id"))
                    txt = text_content(result) if result else ""
                    match = re.search(r"<returncode>(-?\d+)</returncode>", txt)
                    action_rows.append(
                        dict(
                            run_id=key,
                            step=step,
                                tool_call_id=a.get("tool_call_id"),
                            categories=";".join(labels),
                            command_chars=len(cmd),
                            observed_returncode=int(match[1]) if match else None,
                            authored_browser_script=authored,
                        )
                    )
            stdout = (site / ".arc/stdout.log").read_text()
            events = []
            for line in stdout.splitlines():
                marker = line.find("{")
                if marker >= 0:
                    try:
                        events.append(json.loads(line[marker:]))
                    except json.JSONDecodeError:
                        pass
            bashends = [e for e in events if e.get("event") == "bash_end"]
            business = meta["test_result"]
            config = trajectory["info"]["config"]
            userhash = hashlib.sha256(
                json.dumps(trajectory["messages"][:2], sort_keys=True).encode()
            ).hexdigest()
            assert inp == summary["input_tokens"] and out == summary["output_tokens"]
            run = dict(
                run_id=key,
                tag=tag,
                bench=meta["bench"],
                effort=meta["reasoning_effort"],
                directory=str(manifest.parent.relative_to(ROOT)),
                started_at=meta["started_at"],
                passed=business["passed"],
                failed=business["failed"],
                total=business["passed"] + business["failed"],
                pass_rate=business["passed"]
                / (business["passed"] + business["failed"]),
                run_seconds=summary["run_seconds"],
                http_attempts=len(calls),
                assistant_turns=len(assistants),
                tool_actions=actions,
                tool_observations=len(tools),
                nonzero_tool_observations=sum(c != 0 for c in codes),
                format_error_messages=sum(
                    "Tool call error:" in text_content(m)
                    for m in trajectory["messages"]
                    if m["role"] == "user"
                ),
                input_tokens=inp,
                cached_tokens=cache,
                uncached_tokens=inp - cache,
                cache_rate=cache / inp,
                output_tokens=out,
                reasoning_tokens=reason,
                reasoning_share=reason / out,
                nonreasoning_output_tokens=out - reason,
                first_input_tokens=calls[0]["usage"]["prompt_tokens"],
                last_input_tokens=calls[-1]["usage"]["prompt_tokens"],
                max_input_tokens=max(
                    c.get("usage", {}).get("prompt_tokens", 0) for c in calls
                ),
                llm_seconds=llmtime,
                bash_seconds=sum(e["seconds"] for e in bashends),
                tool_output_chars=outputchars,
                tool_error_rate=sum(c != 0 for c in codes) / len(codes),
                public_price_usd=price,
                public_offpeak_usd=(cache * 0.003 + (inp - cache) * 0.15 + out * 0.6)
                / 1e6,
                public_peak_usd=(cache * 0.006 + (inp - cache) * 0.3 + out * 1.2) / 1e6,
                public_no_cache_usd=sum(
                    (2 if is_peak(c["time"]) else 1)
                    * (
                        (
                            c["usage"]["prompt_tokens"] * 0.15
                            + c["usage"]["completion_tokens"] * 0.6
                        )
                        / 1e6
                    )
                    for c in calls
                ),
                command_indicators=dict(categories),
                browser_script_indicators=dict(scriptstats),
                initial_messages_sha256=userhash,
                requirements_sha256=meta["requirements_sha256"],
                step_limit=config["agent"]["step_limit"],
                time_limit=config["agent"]["wall_time_limit_seconds"],
            )
            runs.append(run)
    (HERE / "data/runs.json").write_text(
        json.dumps(runs, indent=2, ensure_ascii=False) + "\n"
    )
    write_csv(
        HERE / "data/runs.csv",
        [{k: v for k, v in r.items() if not isinstance(v, dict)} for r in runs],
    )
    write_csv(HERE / "data/http_calls.csv", http_rows)
    write_csv(HERE / "data/agent_steps.csv", step_rows)
    write_csv(HERE / "data/tool_actions.csv", action_rows)
    return runs


if __name__ == "__main__":
    for r in metrics():
        print(
            r["bench"],
            r["effort"],
            f"{r['passed']}/{r['total']}",
            "in/out/cache/reason",
            r["input_tokens"],
            r["output_tokens"],
            round(r["cache_rate"] * 100, 2),
            r["reasoning_tokens"],
            "steps/actions",
            r["assistant_turns"],
            r["tool_actions"],
            "price",
            round(r["public_price_usd"], 4),
        )
