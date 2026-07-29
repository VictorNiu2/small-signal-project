"""How sensitive is the step-3 accept/reject verdict to the tolerance?

The tolerance is the one free parameter in the loop that can flip a verdict, so
it deserves to be characterised rather than asserted. This measures the step-3
relative error for each recorded approximation set, across several sampling
seeds, and reports where the accept/reject boundary actually falls.

    python tolerance_sweep.py
"""

from __future__ import annotations

import statistics
import sys
import warnings
from pathlib import Path

warnings.filterwarnings("ignore")

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import sympy as sp  # noqa: E402

from derive import raw_tf  # noqa: E402
from paths import netlist  # noqa: E402
from predicate import Ledger  # noqa: E402
from program import BOUNDS  # noqa: E402
from proposer import CONSTANTS, parse_proposal  # noqa: E402
from verify_simp import verify_simplification  # noqa: E402

S = sp.Symbol("s")
TOLERANCES = [0.02, 0.05, 0.10, 0.20, 0.50]
SEEDS = [1, 2, 3, 4, 5]
N_POINTS = 120

FIXTURES = [
    ("whiteop_mzc_iter01.json", "White-Op's actual set (no p2/GBW guard)"),
    ("whiteop_mzc_patched.json", "same set + the hand-added |p2| >= 2*GBW guard"),
]


def main() -> int:
    num, den, s_raw, _ = raw_tf(netlist("MZC"))
    exact = sp.cancel(sp.together(num / den)).subs({s_raw: S})

    print(f"Step-3 verification error across {len(SEEDS)} sampling seeds, "
          f"{N_POINTS} points each\n")

    results = {}
    for fname, label in FIXTURES:
        prop = parse_proposal((HERE / "replay" / fname).read_text(encoding="utf-8"))
        led = Ledger()
        for p in prop.predicates:
            led.add(p, 0)

        errs = []
        for seed in SEEDS:
            vr = verify_simplification(
                exact, prop.substituted(), BOUNDS, list(led.preds.values()),
                dict(CONSTANTS), tolerance=0.10, n=N_POINTS, seed=seed,
            )
            errs.append(vr.max_rel_error)

        results[fname] = errs
        print(f"{label}")
        print(f"  max relative error per seed: "
              f"{', '.join(f'{e:.4g}' for e in errs)}")
        print(f"  median {statistics.median(errs):.4g}   "
              f"min {min(errs):.4g}   max {max(errs):.4g}\n")

    print("Verdict as a function of tolerance (A = accept, R = reject):\n")
    header = "  tolerance  " + "  ".join(f"{t:>6.2f}" for t in TOLERANCES)
    print(header)
    print("  " + "-" * (len(header) - 2))
    for fname, label in FIXTURES:
        errs = results[fname]
        cells = []
        for t in TOLERANCES:
            verdicts = {"A" if e <= t else "R" for e in errs}
            cells.append("A" if verdicts == {"A"} else "R" if verdicts == {"R"} else "?")
        short = "iter01 " if "iter01" in fname else "patched"
        print(f"  {short:<11}" + "  ".join(f"{c:>6}" for c in cells))

    print("  '?' means the verdict depends on the sampling seed.\n")

    lo = max(results["whiteop_mzc_patched.json"])   # must be accepted
    hi = min(results["whiteop_mzc_iter01.json"])    # must be rejected

    if lo >= hi:
        print(f"  NO tolerance separates these two sets across all seeds: the guarded "
              f"set reaches {lo:.4g} while the unguarded one dips to {hi:.4g}.")
        return 1

    print(f"  Seed-robust separation band: ({lo:.4g}, {hi:.4g}).")
    print(f"  Any tolerance in that range rejects White-Op's actual set on every")
    print(f"  seed and accepts the guarded one on every seed.")

    current = 0.10
    if lo < current < hi:
        print(f"\n  The loop's default of {current:g} sits inside the band.")
    else:
        rec = round((lo * hi) ** 0.5, 2)          # geometric midpoint
        side = "too tight" if current <= lo else "too loose"
        print(f"\n  WARNING: the loop's default of {current:g} is {side} -- it falls")
        print(f"  outside the band, so it does not reliably separate the two sets.")
        print(f"  A two-pole approximation carries ~10-20% error even where it is")
        print(f"  valid, so {current:g} rejects correctly-guarded sets.")
        print(f"  Recommended: {rec:g} (geometric midpoint of the band).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
