"""How often would this design have been shipped on the LLM's own numbers?

The loop judges specs against the engine-derived exact transfer function. That,
not step 3, is what stops a bad design being reported as good -- step 3 only
saves the optimizer from wasting its time on an invalid model.

So the experiment that tests the division-of-labour claim is to ask what would
have happened *without* that check: at every design the optimizer produced,
compare the verdict from the LLM's own metric formulas ("White-Op mode") against
the verdict from the exact transfer function. A design the approximate formulas
call good and the exact one calls bad is precisely White-Op's published failure,
where a 6-degree phase margin was reported as 64.

No new API calls: every run log already records both sets of metrics at every
solved point.

    python whiteop_mode.py
"""

from __future__ import annotations

import argparse
import math
import re
import sys
from pathlib import Path
from typing import Dict, List, Optional, Tuple

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from program import Spec  # noqa: E402

SPEC = Spec()

_APPROX = "metrics from the LLM's approximate formulas:"
_EXACT = "metrics from the exact transfer function:"
_ROW = re.compile(r"^\s*(Gain_dB|GBW_Hz|PM_deg|Power_uW)\s*=\s*([-\deE+.naif]+)\s*$")


def _block(lines: List[str], i: int) -> Tuple[Dict[str, float], int]:
    out: Dict[str, float] = {}
    j = i + 1
    while j < len(lines):
        m = _ROW.match(lines[j])
        if not m:
            break
        try:
            out[m.group(1)] = float(m.group(2))
        except ValueError:
            pass
        j += 1
    return out, j


def pairs_from_log(path: Path) -> List[Tuple[Dict[str, float], Dict[str, float]]]:
    """Every (approximate, exact) metric pair recorded in one run log."""
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    out, pending = [], None
    i = 0
    while i < len(lines):
        line = lines[i].strip()
        if line == _APPROX:
            pending, i = _block(lines, i)
            continue
        if line == _EXACT:
            ex, i = _block(lines, i)
            if pending and len(pending) == 4 and len(ex) == 4:
                out.append((pending, ex))
            pending = None
            continue
        i += 1
    return out


def meets(m: Dict[str, float], spec: Spec = SPEC) -> bool:
    return (m["Gain_dB"] >= spec.gain_db_min
            and m["GBW_Hz"] >= spec.gbw_hz_min
            and spec.pm_deg_min <= m["PM_deg"] <= spec.pm_deg_max
            and m["Power_uW"] <= spec.power_uw_max)


def _is_live(run_dir: Path) -> Optional[bool]:
    """True if the run used a real LLM, False for a replay fixture."""
    j = run_dir / "acceptance.json"
    if not j.is_file():
        return None
    import json
    try:
        return str(json.loads(j.read_text())["proposer"]).startswith("openai")
    except Exception:
        return None


def first_self_declared_success(rows):
    """One observation per run: the design White-Op mode would actually ship.

    Points within a run are correlated -- the same approximation set, re-solved --
    so pooling all of them overstates the sample. White-Op mode stops at the
    first design its own formulas call good, so that point, once per run, is the
    independent unit: would this run have shipped something wrong?
    """
    per_run: Dict[str, Tuple[Dict[str, float], Dict[str, float]]] = {}
    for run, ap, ex in rows:
        if run in per_run:
            continue
        if meets(ap):
            per_run[run] = (ap, ex)
    return [(r, a, e) for r, (a, e) in per_run.items()]


def report(rows, label: str) -> None:
    print(f"=== {label}: {len(rows)} solved design point(s) ===")
    if not rows:
        print("  (none)\n")
        return

    shipped = [(r, a, e) for r, a, e in rows if meets(a)]
    false_ok = [(r, a, e) for r, a, e in shipped if not meets(e)]
    caught = [(r, a, e) for r, a, e in rows if not meets(a) and meets(e)]

    print(f"  LLM's own formulas call GOOD  : {len(shipped)}")
    print(f"    exact TF agrees             : {len(shipped) - len(false_ok)}")
    print(f"    exact TF disagrees          : {len(false_ok)}")
    print(f"  approximate bad, exact good   : {len(caught)}")
    if shipped:
        print(f"  FALSE-SUCCESS RATE            : "
              f"{100.0*len(false_ok)/len(shipped):.0f}%  "
              f"({len(false_ok)}/{len(shipped)})")
    errs = sorted(abs(a["PM_deg"] - e["PM_deg"]) for _, a, e in rows)
    q = lambda v, f: v[min(len(v) - 1, int(f * len(v)))]
    print(f"  PM error (deg): median {q(errs,0.5):.2f}  max {errs[-1]:.2f}\n")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--runs-dir", type=Path, default=HERE / "runs",
                    help="directory containing run subdirectories with run_log.txt and acceptance.json")
    ap.add_argument("--expect-live-runs", type=int, default=None)
    ap.add_argument("--expect-replay-runs", type=int, default=None)
    args = ap.parse_args()
    logs = sorted(args.runs_dir.glob("*/run_log.txt"))
    if not logs:
        print(f"no run logs under {args.runs_dir}/")
        return 1

    rows, live_rows, replay_rows = [], [], []
    n_live = n_replay = 0
    for p in logs:
        live = _is_live(p.parent)
        got = [(p.parent.name, a, e) for a, e in pairs_from_log(p)]
        rows += got
        if live is True:
            live_rows += got
            n_live += 1
        elif live is False:
            replay_rows += got
            n_replay += 1

    print(f"{len(rows)} solved design point(s) across {len(logs)} run(s)")
    print(f"  live LLM runs: {n_live}   replay-fixture runs: {n_replay}\n")
    complete = (args.expect_live_runs is None or n_live == args.expect_live_runs)
    complete &= (args.expect_replay_runs is None or n_replay == args.expect_replay_runs)
    if not complete:
        print("run archive is incomplete for the requested baseline: expected "
              f"{args.expect_live_runs} live and {args.expect_replay_runs} replay runs")

    # The headline number should stand on live runs alone.
    report(live_rows, "LIVE LLM RUNS ONLY (all points, correlated within a run)")
    report(replay_rows, "replay-fixture runs")
    report(rows, "all runs combined")

    # One independent observation per run.
    per_run = first_self_declared_success(live_rows)
    bad = [t for t in per_run if not meets(t[2])]
    print("=== LIVE, ONE POINT PER RUN (independent) ===")
    print(f"  runs that reached a self-declared success: {len(per_run)}")
    if per_run:
        print(f"  ...of which the exact TF says MISS       : {len(bad)}")
        print(f"  FALSE-SUCCESS RATE                       : "
              f"{100.0*len(bad)/len(per_run):.0f}%  ({len(bad)}/{len(per_run)})")
        # Wilson 95% interval, so a small n is not read as precision.
        n, p = len(per_run), len(bad) / len(per_run)
        z = 1.96
        d = 1 + z * z / n
        c = (p + z * z / (2 * n)) / d
        h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
        print(f"  95% interval (Wilson)                    : "
              f"{100*max(0,c-h):.0f}% - {100*min(1,c+h):.0f}%")
    print()

    if not rows:
        return 1

    shipped = [(r, a, e) for r, a, e in rows if meets(a)]     # LLM says good
    false_ok = [(r, a, e) for r, a, e in shipped if not meets(e)]

    if false_ok:
        worst = max(false_ok, key=lambda t: abs(t[1]["PM_deg"] - t[2]["PM_deg"]))
        r, a, e = worst
        print("  worst case:")
        print(f"    run {r}")
        for k in ("Gain_dB", "GBW_Hz", "PM_deg", "Power_uW"):
            print(f"    {k:9s} claimed {a[k]:>14.6g}   actual {e[k]:>14.6g}")
        print(f"\n    For comparison, White-Op's published MZC iteration 1 claimed")
        print(f"    PM 64.42 deg and GBW 377.6 MHz; the exact values are 6.14 deg")
        print(f"    and 8.51 MHz.")

    errs = sorted(abs(a["PM_deg"] - e["PM_deg"]) for _, a, e in rows)
    gbw = sorted(abs(a["GBW_Hz"] - e["GBW_Hz"]) / max(e["GBW_Hz"], 1e-30)
                 for _, a, e in rows)
    q = lambda v, f: v[min(len(v) - 1, int(f * len(v)))]
    print(f"\n  approximate-vs-exact error over all {len(rows)} points:")
    print(f"    PM  (deg): median {q(errs,0.5):.2f}   p90 {q(errs,0.9):.2f}   max {errs[-1]:.2f}")
    print(f"    GBW (rel): median {q(gbw,0.5):.3f}   p90 {q(gbw,0.9):.3f}   max {gbw[-1]:.3f}")
    return 0 if complete else 1


if __name__ == "__main__":
    raise SystemExit(main())
