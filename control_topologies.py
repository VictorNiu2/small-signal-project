"""Does the MZC finding generalise to a 3rd-order topology?

Everything so far rests on MZC. The claim is general -- a validity condition
written over an inaccurate quantity is worse than useless -- so it needs a
topology with a different pole structure.

Hand-writing a textbook nested-Miller model would risk measuring my own
derivation error rather than the phenomenon, so both models here are built by
the engine:

  accurate         pole-ratio approximation (p_k = b_(k-1)/b_k) on the EXACT
                   coefficients. The best closed-form model available.
  parasitic-blind  the same approximation, on coefficients derived from the
                   netlist with the parasitic capacitors deleted. This is
                   exactly what the textbook two-stage model did by writing
                   w_p2 = G_2/C_L and ignoring C_prs1 -- done mechanically, so
                   nothing in it can be a transcription mistake.

Both are scored the same way as everything else: solve, then check the design
against the FULL exact transfer function.

    python control_topologies.py
"""

from __future__ import annotations

import math
import re
import sys
import tempfile
import warnings
from pathlib import Path

warnings.filterwarnings("ignore")

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import sympy as sp  # noqa: E402

from derive import raw_tf  # noqa: E402
from loop import exact_metrics, specs_met  # noqa: E402
from paths import netlist  # noqa: E402
from predicate import Predicate  # noqa: E402
from program import Spec, bounds_for, solve  # noqa: E402
from proposer import CONSTANTS  # noqa: E402
from quantities import derive_quantities  # noqa: E402

S = sp.Symbol("s")
DEG = 180 / sp.pi
TOPOLOGIES = ["MZC", "NMC", "NMCF"]


def strip_parasitics(path: Path) -> Path:
    """The same netlist with its Cprs_* elements removed."""
    keep = [ln for ln in path.read_text().splitlines()
            if not re.match(r"\s*Cprs", ln, re.I)]
    tmp = Path(tempfile.mkdtemp()) / path.name
    tmp.write_text("\n".join(keep) + "\n")
    return tmp


def build(num, den, svar, power_vars):
    """Pole-ratio metrics from a set of coefficients."""
    q = derive_quantities(num, den, svar)
    wg = q["w_GBW"]
    pm = sp.Integer(90)
    k = 2
    while f"w_p{k}" in q:                      # every non-dominant pole lags
        pm -= sp.atan(wg / q[f"w_p{k}"]) * DEG
        k += 1
    k = 1
    while f"w_z{k}" in q:                      # signed, so an RHP zero lags
        pm += sp.atan(wg / q[f"w_z{k}"]) * DEG
        k += 1
    return {
        "Gain_dB": 20 * sp.log(q["DC_gain"]) / sp.log(10),
        "GBW_Hz": wg / (2 * sp.pi),
        "PM_deg": pm,
        "Power_uW": 0.09 * sum(sp.Symbol(v) for v in power_vars) * 1e6,
    }, q


def model_accepts(m, spec, tol: float = 1e-4) -> bool:
    """Would this model declare its own design a success?

    The tolerance is not cosmetic. The optimizer drives to the boundary of
    whatever constrains it, so a spec-limited design comes back at PM = 45 minus
    a rounding error. Comparing strictly then rejects the model's own optimum
    and reports "no design found", which is what previously made the no-guard
    rows look like an unexplained numerical failure. They were this.
    """
    return (m["Gain_dB"] >= spec.gain_db_min * (1 - tol)
            and m["GBW_Hz"] >= spec.gbw_hz_min * (1 - tol)
            and m["PM_deg"] >= spec.pm_deg_min - tol * 90
            and m["PM_deg"] <= spec.pm_deg_max + tol * 90
            and m["Power_uW"] <= spec.power_uw_max * (1 + tol))


def score(name, label, metrics, w_p2, exact, variables, spec, n=12):
    guard = Predicate("guard", "|p_2| >= 2*GBW", w_p2,
                      derive_quantities(*EXACT_COEFFS[name])["w_GBW"], 2.0)
    guard.promoted, guard.enforced_margin = True, 2.0

    shipped = false_ok = 0
    errs = []
    for k in range(n):
        sr = solve(metrics, [guard], spec, dict(CONSTANTS), n_starts=5,
                   seed=1000 * k, variables=variables)
        if not sr.converged:
            continue
        ok = model_accepts(sr.metrics, spec)
        if not ok:
            continue
        ex = exact_metrics(exact, sr.params)
        shipped += 1
        errs.append(abs(sr.metrics["PM_deg"] - ex["PM_deg"]))
        if not specs_met(ex, spec)[0]:
            false_ok += 1

    if not shipped:
        # Distinguish "solver found nothing" from "solver converged but the
        # model's own metrics fell outside spec" -- these mean different things
        # and were previously collapsed into one unexplained line.
        sr = solve(metrics, [guard], spec, dict(CONSTANTS), n_starts=5,
                   seed=0, variables=variables)
        if not sr.converged:
            why = f"solver found no solution ({sr.n_success}/{sr.n_starts} starts)"
            if sr.messages:
                why += f"; {sr.messages[0][:70]}"
        else:
            why = ("solver converged but its own metrics miss spec: "
                   + ", ".join(f"{k}={v:.4g}" for k, v in sr.metrics.items()))
        print(f"    {label:<18} no self-accepted design -- {why}")
        return
    med = sorted(errs)[len(errs) // 2]
    print(f"    {label:<18} false-success {100*false_ok/shipped:3.0f}% "
          f"({false_ok}/{shipped})   PM err median {med:5.1f} deg")


EXACT_COEFFS = {}


def main() -> int:
    spec = Spec()
    for name in TOPOLOGIES:
        path = netlist(name)
        num, den, svar, _ = raw_tf(path)
        EXACT_COEFFS[name] = (num, den, svar)
        exact = sp.cancel(sp.together(num / den)).subs({svar: S})

        variables = sorted({x.name for x in exact.free_symbols} - {"s"})
        power_vars = [v for v in variables if v.startswith("G")]
        order = sp.Poly(sp.expand(den), svar).degree()
        print(f"\n{name}: order {order}, variables {', '.join(variables)}")

        try:
            bounds_for(variables)
        except ValueError as exc:
            print(f"    skipped: {exc}")
            continue

        acc, q = build(num, den, svar, power_vars)
        score(name, "accurate", acc, q["w_p2"], exact, variables, spec)

        bnum, bden, bsvar, _ = raw_tf(strip_parasitics(path))
        blind, bq = build(bnum, bden, bsvar, power_vars)
        # The guard is written over the BLIND model's own p_2, which is the
        # whole point: that is the quantity such a designer would constrain.
        score(name, "parasitic-blind", blind, bq["w_p2"], exact, variables, spec)

    print("\n  Scored against the FULL exact transfer function in every case.")
    print("  If 'accurate' stays near 0% and 'parasitic-blind' stays high on a")
    print("  3rd-order topology too, the MZC finding is not topology-specific.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
