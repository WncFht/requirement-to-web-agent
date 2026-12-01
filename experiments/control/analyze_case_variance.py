"""Summarize aligned historical Playwright replays; never changes or runs an agent."""
import argparse
import itertools
import json
import math
import re
from collections import Counter
from pathlib import Path


def cost_adjusted_score(passed, total, cost, *, floor=0.1, reference=0.4,
                        lower=0.01, upper=100, alpha=0.1, beta=0.2):
    """ARC-Bench documented defaults; verify competition overrides separately."""
    if passed < 0 or total < 0 or passed > total:
        raise ValueError("Invalid test counts")
    if not passed or not total:
        return 0.0
    ratio = upper if cost is None or not math.isfinite(cost) or cost < 0 else min(
        upper, max(lower, max(cost, floor) / (reference * passed)))
    return 100 * passed / total * ratio ** (-alpha if ratio <= 1 else -beta)


def failure_symptom(error):
    # Classify observed first failure, not the underlying business defect.
    if re.search(r"getByRole\(['\"](?:link|button)['\"],\s*\{\s*name:\s*['\"](?:Log in|Register)['\"]", error):
        return "account_entry_locator"
    if "strict mode violation" in error:
        return "ambiguous_locator"
    if "getByRole('heading'" in error or 'getByRole("heading"' in error:
        return "heading_locator"
    if "waiting on the predicate" in error:
        return "predicate_assertion"
    if "toHaveText" in error or "toEqual" in error or "toBe(" in error:
        return "value_assertion"
    if "Timeout" in error or "timed out" in error:
        return "other_wait"
    return "other_failure"


def read_cases(path):
    report = json.loads(Path(path).read_text())
    cases = {}

    def visit(suite):
        for spec in suite.get("specs", []):
            key = spec["title"]
            if key in cases:
                raise ValueError(f"Duplicate title requires explicit disambiguation: {key}")
            tests = spec.get("tests", [])
            if len(tests) != 1:
                raise ValueError(f"Expected one project per case: {key}")
            test = tests[0]
            errors = [e.get("message", "") for r in test.get("results", [])
                      for e in r.get("errors", [])]
            error = errors[0] if errors else ""
            cases[key] = {"status": test["status"], "symptom": (
                None if test["status"] == "expected" else failure_symptom(error)),
                "first_error": error, "file": suite.get("file")}
        for child in suite.get("suites", []):
            visit(child)

    for suite in report["suites"]:
        visit(suite)
    return cases


def summarize(samples):
    labels = list(samples)
    keys = set(samples[labels[0]])
    if any(set(cases) != keys for cases in samples.values()):
        raise ValueError("Different case sets must be analyzed separately")
    rows = []
    modules = {}
    for title in sorted(keys):
        match = re.match(r"REQ-(\d+)\.", title)
        module = f"REQ-{match[1]}" if match else "unmapped"
        observations = {label: samples[label][title] for label in labels}
        passed = {label: case["status"] == "expected" for label, case in observations.items()}
        stability = "always_pass" if all(passed.values()) else (
            "always_nonpass" if not any(passed.values()) else "variable")
        rows.append(dict(title=title, module=module, stability=stability, observations=observations))
        group = modules.setdefault(module, {"total": 0, "passed": Counter(), "stability": Counter()})
        group["total"] += 1
        group["stability"][stability] += 1
        for label, ok in passed.items():
            group["passed"][label] += int(ok)
    pairs = {}
    for a, b in itertools.combinations(labels, 2):
        outcomes = Counter()
        for title in keys:
            x = samples[a][title]["status"] == "expected"
            y = samples[b][title]["status"] == "expected"
            outcomes["both_pass" if x and y else "both_nonpass" if not x and not y
                     else "gain" if y else "loss"] += 1
        pairs[f"{a}->{b}"] = dict(outcomes)
    return dict(scope="Local fixed historical diagnostic replays; not official per-case results",
                causal_status="Observed failure symptoms and paired outcomes; no intervention performed",
                sample_reports=labels, cases_total=len(keys), modules=modules,
                stability=dict(Counter(row["stability"] for row in rows)),
                failure_symptoms={label: dict(Counter(c["symptom"] for c in cases.values()
                                                         if c["status"] != "expected"))
                                  for label, cases in samples.items()},
                pairs=pairs, cases=rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sample", action="append", required=True, metavar="LABEL=REPORT")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    paths = dict(x.split("=", 1) for x in args.sample)
    if len(paths) != len(args.sample) or len(paths) < 2:
        parser.error("Use at least two distinct sample labels")
    result = summarize({label: read_cases(path) for label, path in paths.items()})
    result["sample_reports"] = paths
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps({k: v for k, v in result.items() if k not in ["cases", "sample_reports"]},
                     ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
