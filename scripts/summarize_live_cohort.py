"""Summarize recorded acceptance.json files with Wilson 95% intervals."""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path


def wilson(success: int, total: int) -> tuple[float, float]:
    if total == 0:
        return math.nan, math.nan
    z = 1.959963984540054
    p = success / total
    denominator = 1 + z * z / total
    center = (p + z * z / (2 * total)) / denominator
    half = z * math.sqrt(p * (1 - p) / total + z * z / (4 * total * total)) / denominator
    return center - half, center + half


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("directory", type=Path)
    ap.add_argument("--expect", type=int, default=0)
    args = ap.parse_args()
    folder = args.directory
    records = []
    credit_interrupted = []
    for path in sorted(folder.glob("seed_*/acceptance.json"),
                       key=lambda p: int(p.parent.name.split("_")[-1])):
        data = json.loads(path.read_text())
        if "no credits remaining" in data.get("acceptance", {}).get("stalled_because", ""):
            credit_interrupted.append(data["seed"])
            continue
        records.append(data)
    if args.expect and len(records) != args.expect:
        ap.error(f"expected {args.expect} completed records, found {len(records)}")
    rows = []
    for data in records:
        acceptance = data["acceptance"]
        best = data.get("best_design") or {}
        rows.append({"seed": data["seed"], "outcome": data["outcome"],
                     "guard": bool(acceptance.get("passed")),
                     "joint_guard": bool(acceptance.get("joint_separates")),
                     "feedback_guard": acceptance.get("credit") == "loop_feedback",
                     "converged": data["outcome"] == "converged",
                     "exact_spec_found": best.get("params") is not None,
                     "best_predicate_violations": best.get("predicates_violated_there")})
    fields = ["guard", "joint_guard", "feedback_guard", "converged",
              "exact_spec_found"]
    counts = {field: {"count": sum(bool(row[field]) for row in rows),
                      "total": len(rows)} for field in fields}
    for field in fields:
        entry = counts[field]
        entry["wilson_95"] = wilson(entry["count"], entry["total"])
    counts["converged_and_guard"] = {
        "count": sum(row["converged"] and row["guard"] for row in rows),
        "total": len(rows),
    }
    counts["converged_and_guard"]["wilson_95"] = wilson(
        counts["converged_and_guard"]["count"], len(rows))
    print(json.dumps({"directory": str(folder), "runs": len(rows),
                      "credit_interrupted_seeds": credit_interrupted,
                      "counts": counts, "rows": rows}, indent=2))


if __name__ == "__main__":
    main()
