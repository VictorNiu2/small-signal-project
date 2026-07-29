"""End-to-end demonstration on White-Op's own published MZC run.

The finding, in one line: White-Op's iteration-1 MZC design has a true phase
margin of about 6 degrees while its own analytic model reported 64 degrees, and
the condition that would have caught this **was stated in step 6 and then never
became an optimizer constraint**.

What this shows, in order:

1. The engine-derived exact transfer function reproduces White-Op's published
   one exactly, so nothing downstream can be blamed on the algebra.
2. At White-Op's **iteration-2** point the simplified model it optimised against
   agrees with the exact transfer function. Matching at one point proves little.
3. At its **iteration-1** point the same model is wildly wrong.
4. White-Op's stated conditions *do* flag that point - so the gap is enforcement,
   not statement. Cross-referencing the step-7 GEKKO model shows which stated
   conditions actually became constraints, and which did not.
5. Sweep: with the full condition set, essentially every divergence is explained.
6. Ablation: drop the unenforced condition and the sweep reports the divergences
   as ``unexplained``, which is how the missing-condition detector is validated.
7. Failure attribution at the iteration-1 point.

    python scripts/demo_mzc_attribution.py
"""

from __future__ import annotations

import sys
from pathlib import Path

import sympy as sp

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from wotrack import derive_transfer_function, parse_netlist  # noqa: E402
from wotrack.decisions import attribute_failure  # noqa: E402
from wotrack.verify import (  # noqa: E402
    compare_at_point,
    extract_metrics,
    log_uniform_sampler,
    sweep,
)
from wotrack.mzc_whiteop import (  # noqa: E402
    CM_LOWER_BOUND,
    ENFORCED_IN_GEKKO,
    ITERATION_01_PARAMS,
    ITERATION_02_PARAMS,
    C_L_VALUE,
    R_L_VALUE,
    derived_quantities,
    simplified_transfer_function,
    whiteop_decision_log,
)

EXAMPLES = ROOT / "external" / "whiteop_examples"
FIXED = {"C_L": C_L_VALUE, "R_L": R_L_VALUE}


def rule(title: str) -> None:
    print(f"\n{'=' * 78}\n{title}\n{'=' * 78}")


def show_point(label: str, exact, simplified, params) -> None:
    full = {**FIXED, **params}
    cmp = compare_at_point(exact, simplified, full)
    d = derived_quantities(full)
    print(f"\n{label}")
    print(f"  C_m = {params['C_m']:.4g} F,  Cprs_1 = {d['Cprs_1']:.4g} F"
          f"   (C_m / Cprs_1 = {params['C_m'] / d['Cprs_1']:.3g})")
    print(f"  exact      : gain {cmp.exact.gain_db:7.2f} dB   "
          f"GBW {cmp.exact.gbw_hz:12.4g} Hz   PM {cmp.exact.pm_deg:6.2f} deg")
    print(f"  simplified : gain {cmp.simplified.gain_db:7.2f} dB   "
          f"GBW {cmp.simplified.gbw_hz:12.4g} Hz   PM {cmp.simplified.pm_deg:6.2f} deg")
    print(f"  max relative error over the band: {cmp.max_rel_error:.3g}")


def main() -> int:
    nl = parse_netlist(EXAMPLES / "MZC.sp")
    tf = derive_transfer_function(nl)

    rule("1. Engine-derived exact transfer function")
    print(f"  order {tf.order}, {tf.n_zeros} zero(s), derived from {nl.source.name} by Lcapy/SymPy")
    print("  (tests/test_engine.py asserts H_engine - H_paper == 0 against the published <raw_hs>)")

    # Exact TF in design variables: Rprs_1 -> A_1/G_1, Cprs_1 -> G_2/omega_t, etc.
    exact = sp.cancel(tf.expr.subs(nl.substitutions()))
    simplified = simplified_transfer_function()

    rule("2. White-Op's iteration-2 point - the model looks fine here")
    show_point("iteration 2 (the design it shipped)", exact, simplified, ITERATION_02_PARAMS)

    rule("3. White-Op's iteration-1 point - the model is badly wrong here")
    show_point("iteration 1 (the design it rejected)", exact, simplified, ITERATION_01_PARAMS)
    print("\n  White-Op's own step-8 report for this point predicted GBW = 377.613116 MHz,")
    print("  which is G_1/(2*pi*C_m) evaluated where that formula no longer holds.")

    rule("4. Its stated conditions DO catch it - but were they enforced?")
    log = whiteop_decision_log()
    point = {**FIXED, **ITERATION_01_PARAMS}
    cond_point = {**point, **derived_quantities(point)}
    print(f"  {'id':10s} {'condition':24s} {'ratio':>11s}   {'status':9s} enforced in step-7 GEKKO model?")
    for d, res in log.check_all(cond_point):
        mark = "ok" if res.satisfied else "VIOLATED"
        enf = ENFORCED_IN_GEKKO.get(d.id)
        print(f"  {d.id:10s} {d.validity_condition:24s} {res.ratio:>11.4g}   {mark:9s} "
              f"{'yes: ' + enf if enf else 'NO'}")
    viol = log.violations(cond_point)
    print(f"\n  -> {len(viol)} of {len(log.approximations())} stated conditions flag this point,")
    print("     yet the design was still produced and shipped to simulation.")

    bound = CM_LOWER_BOUND(point)
    print(f"\n  The optimizer parked C_m exactly on its 'A2' lower bound:")
    print(f"    C_m = {point['C_m']:.4g} F,  G_1*C_L/(G_2*A_1) = {bound:.4g} F"
          f"   (ratio {point['C_m'] / bound:.4f})")
    print("  With |p_2| > 2*GBW left unenforced, nothing stopped it going there.")

    rule("5. Sweep: are White-Op's stated conditions a complete detector?")
    bounds = {
        "G_1": (1e-6, 1e-4),
        "G_2": (1e-5, 1e-3),
        "G_f": (1e-6, 1e-4),
        "C_m": (1e-14, 1e-11),
        "A_1": (40.0, 100.0),
        "A_2": (40.0, 100.0),
        "A_f": (40.0, 100.0),
    }
    points = log_uniform_sampler(bounds, n=400, seed=7)

    report = sweep(
        exact, simplified, points, log=log, tolerance=0.05,
        fixed=FIXED, design="MZC",
        extra_condition_values=derived_quantities,
    )
    print(report.summary())
    print("\n  Nearly every divergence is accounted for: as a *detector* the stated")
    print("  condition set is close to complete. It simply was not wired to anything.")

    rule("6. Ablation - remove the unenforced condition, and the detector fires")
    log_ablated = whiteop_decision_log(omit=["approx-05"])
    report2 = sweep(
        exact, simplified, points, log=log_ablated, tolerance=0.05,
        fixed=FIXED, design="MZC",
        extra_condition_values=derived_quantities,
    )
    print("  (dropping approx-05, 'p_2 > 2*omega_GBW')\n")
    print(report2.summary())
    print(f"\n  unexplained points: {len(report.unexplained)} -> {len(report2.unexplained)}")
    print("  This is the sweep working as designed: a validity condition that is")
    print("  absent from the log shows up as unexplained divergence in the sweep.")

    rule("7. Failure attribution at the iteration-1 point")
    att = attribute_failure(log, cond_point, specs_met=False, solver_converged=True)
    print(f"  cause  : {att.cause}")
    print(f"  detail : {att.detail}")
    print(f"  action : {att.action}")
    print("\n  Contrast: with an untrustworthy derivation this miss is unattributable -")
    print("  bad parameters, a bad approximation and a bad topology all look the same.")

    out = ROOT / "reports" / "mzc_decision_log.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    log.mark_violations(cond_point)
    log.save(ROOT / "reports" / "mzc_decision_log.json")
    out.write_text(log.to_markdown(), encoding="utf-8")
    print(f"\nwrote {out} and mzc_decision_log.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
