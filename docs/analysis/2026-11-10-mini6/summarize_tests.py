"""Aggregate preserved case evidence. Categories describe first failure, not blame.

Input case_results.json is a normalized snapshot of Playwright JSON reporters.
Each case counts once. A blocked case says nothing about downstream completeness.
"""

import json
from collections import Counter, defaultdict

from analyze import HERE, write_csv


def category(row):
    if row["status"] == "passed":
        return "passed"
    e = row["error"]
    key = row["run_id"]
    title = row["title"]
    if "Train result needs one distinct train identity" in e:
        return "text-extraction"
    if key == "d81d5ea6b161":
        if "name: 'Add new passengers', exact: true })" in e and "dialog" in e:
            return "data-or-timing"
        if any(
            s in e
            for s in [
                "Quick Guide",
                "Top destinations",
                "Personal center menu",
                "Train Information:",
                "name: 'Edit'",
                "columnheader",
                "name: 'Login'",
                "heading', { name: 'How to book",
            ]
        ):
            return "entry-or-semantics"
        return "business-or-unresolved"
    if key == "f08fa8bc9e5e":
        if title.startswith("REQ-2.1.3: Reject duplicate"):
            return "data-or-timing"
        if "completed historical" in title:
            return "text-extraction"
        if "Toggle transfer Travel time" in title:
            return "business-or-unresolved"
        return "entry-or-semantics"
    if key == "24aa07847977":
        return (
            "text-extraction"
            if "toBeGreaterThan" in e and not title.startswith("REQ-9.3:")
            else "entry-or-semantics"
        )
    return "entry-or-semantics"


def summarize():
    cases = json.loads((HERE / "data/case_results.json").read_text())
    groups = defaultdict(list)
    majors = defaultdict(list)
    counts = defaultdict(Counter)
    for row in cases:
        row["first_failure_class"] = category(row)
        groups[row["run_id"], row["requirement"]].append(row)
        majors[row["run_id"], row["requirement"].split(".")[0]].append(row)
        counts[row["run_id"]][category(row)] += 1
    requirements = []
    for (run_id, req), rows in groups.items():
        passed = sum(r["status"] == "passed" for r in rows)
        requirements.append(
            dict(
                run_id=run_id,
                requirement=req,
                passed=passed,
                total=len(rows),
                classification="all-pass"
                if passed == len(rows)
                else "all-fail"
                if passed == 0
                else "partial",
            )
        )
    write_csv(HERE / "data/requirement_nodes.csv", requirements)
    write_csv(
        HERE / "data/major_domains.csv",
        [
            dict(
                run_id=key[0],
                domain=key[1],
                passed=sum(r["status"] == "passed" for r in rows),
                total=len(rows),
            )
            for key, rows in majors.items()
        ],
    )
    (HERE / "data/failure_counts.json").write_text(
        json.dumps(counts, indent=2, ensure_ascii=False) + "\n"
    )
    (HERE / "data/case_results.json").write_text(
        json.dumps(cases, indent=2, ensure_ascii=False) + "\n"
    )
    write_csv(
        HERE / "data/case_results.csv",
        [{k: v for k, v in r.items() if k != "error"} for r in cases],
    )
    for run in counts:
        print(
            run,
            dict(counts[run]),
            dict(
                Counter(r["classification"] for r in requirements if r["run_id"] == run)
            ),
        )


if __name__ == "__main__":
    summarize()
