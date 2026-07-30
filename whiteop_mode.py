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


def main() -> int:
    logs = sorted((HERE / "runs").glob("*/run_log.txt"))
    if not logs:
        print("no run logs under runs/")
        return 1

    rows = []
    for p in logs:
        for ap, ex in pairs_from_log(p):
            rows.append((p.parent.name, ap, ex))

    print(f"{len(rows)} solved design point(s) across {len(logs)} run(s)\n")
    if not rows:
        return 1

    shipped = [(r, a, e) for r, a, e in rows if meets(a)]     # LLM says good
    false_ok = [(r, a, e) for r, a, e in shipped if not meets(e)]
    caught = [(r, a, e) for r, a, e in rows if not meets(a) and meets(e)]

    print(f"  the LLM's own formulas call GOOD : {len(shipped)}")
    print(f"    ...and the exact TF agrees      : {len(shipped) - len(false_ok)}")
    print(f"    ...and the exact TF disagrees   : {len(false_ok)}   <- would have shipped")
    print(f"  approximate says bad, exact says good: {len(caught)}\n")

    if shipped:
        rate = 100.0 * len(false_ok) / len(shipped)
        print(f"  FALSE-SUCCESS RATE in White-Op mode: {rate:.0f}% "
              f"({len(false_ok)} of {len(shipped)})")
        print("  These are designs that would have been reported as meeting spec")
        print("  had the loop trusted the LLM's formulas instead of the engine.\n")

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
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
