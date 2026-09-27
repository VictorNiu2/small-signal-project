"""Cross-check every saved exact-spec live design with independent ngspice AC."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from crosscheck_ngspice import compare

ROOT = Path(__file__).resolve().parents[1]


def audit(folder: Path) -> dict:
    rows = []
    for path in sorted(folder.glob("seed_*/acceptance.json"),
                       key=lambda p: int(p.parent.name.split("_")[-1])):
        record = json.loads(path.read_text())
        params = (record.get("best_design") or {}).get("params")
        if params is None:
            continue
        result = compare(params)
        gbw_relative_error = result["sim_unity_hz"] / result["symbolic_unity_hz"] - 1
        pm_error_deg = result["sim_pm_deg"] - result["symbolic_pm_deg"]
        gain_error_db = result["sim_gain_db"] - result["symbolic_gain_db"]
        passed = (result["max_complex_response_relative_error"] < 1e-7
                  and abs(gbw_relative_error) < 0.002
                  and abs(pm_error_deg) < 0.15
                  and abs(gain_error_db) < 0.02)
        rows.append({"seed": record["seed"], "passed": passed, **result,
                     "unity_relative_error": gbw_relative_error,
                     "pm_error_deg": pm_error_deg,
                     "gain_error_db": gain_error_db})
    return {"source": str(folder.relative_to(ROOT) if folder.is_relative_to(ROOT)
                          else folder),
            "designs": len(rows), "passed": sum(row["passed"] for row in rows),
            "rows": rows}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("directory", type=Path)
    ap.add_argument("--expect", type=int, default=0)
    ap.add_argument("--out", type=Path)
    args = ap.parse_args()
    result = audit(args.directory.resolve())
    output = json.dumps(result, indent=2) + "\n"
    if args.out:
        args.out.write_text(output)
    else:
        print(output, end="")
    if args.expect and result["designs"] != args.expect:
        print(f"expected {args.expect} designs, found {result['designs']}", file=sys.stderr)
        return 1
    return 0 if result["passed"] == result["designs"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
