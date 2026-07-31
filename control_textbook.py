"""Control: is the false-success rate about LLMs, or about optimizers?

The live runs show 76% of designs the LLM's own formulas call good actually
missing spec, with zero errors in the safe direction. Before claiming that says
anything about LLM-derived algebra, it has to be checked against a model no LLM
touched -- because the mechanism identified (the optimizer maximises FoM subject
to the approximate model, so it hunts where that model is most wrong) has
nothing to do with who wrote the model.

So: the standard textbook two-stage Miller model, hand-written here from the
usual results, driven by the same optimizer, scored the same way. And because
the replay fixtures hint that enforcement is what matters -- the *patched*
fixture, whose validity guard was enforced, produced 0% false successes -- each
model is run twice, with and without its validity condition as a constraint.

    python control_textbook.py
"""

from __future__ import annotations

import math
import sys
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
from program import Spec, solve  # noqa: E402
from proposer import CONSTANTS  # noqa: E402
from quantities import derive_quantities  # noqa: E402

S = sp.Symbol("s")
G_1, G_2, G_f, A_1, A_2, A_f, C_m = sp.symbols("G_1 G_2 G_f A_1 A_2 A_f C_m")
C_L, R_L, omega_t = sp.symbols("C_L R_L omega_t")
DEG = 180 / sp.pi

C_prs1 = G_2 / omega_t
w_gbw = G_1 / C_m
POWER = 0.09 * (G_1 + G_2 + G_f) * 1e6

# --- Model A: the plain textbook two-stage Miller amplifier -----------------
# A_v = (gm1 ro1)(gm2 ro2); dominant pole from Miller; non-dominant pole gm2/C_L;
# RHP zero gm2/C_m. This is what a competent designer writes from memory, and it
# ignores C_prs1 and the feedforward path entirely.
A_w_p2 = G_2 / C_L
A_w_z = G_2 / C_m
TEXTBOOK = {
    "Gain_dB": 20 * sp.log(A_1 * A_2) / sp.log(10),
    "GBW_Hz": w_gbw / (2 * sp.pi),
    "PM_deg": 90 - sp.atan(w_gbw / A_w_p2) * DEG - sp.atan(w_gbw / A_w_z) * DEG,
    "Power_uW": POWER,
}

# --- Model B: the careful hand derivation for MZC ---------------------------
# Keeps C_prs1 in the non-dominant pole and accounts for the feedforward zero.
B_w_p2 = G_2 * C_m / (C_L * (C_m + C_prs1))
B_w_z = (G_1 * G_2) / (G_f * C_prs1 + C_m * (G_f - G_1))
CAREFUL = {
    "Gain_dB": 20 * sp.log(A_1 * A_2) / sp.log(10),
    "GBW_Hz": w_gbw / (2 * sp.pi),
    "PM_deg": 90 - sp.atan(w_gbw / B_w_p2) * DEG + sp.atan(w_gbw / B_w_z) * DEG,
    "Power_uW": POWER,
}

def pole_ratio_model(num, den, svar):
    """Model C: the best-case closed-form model, built by the engine itself.

    No hand derivation at all. Take the EXACT coefficients and apply the one
    approximation every textbook makes -- widely separated poles, so
    p_k = b_(k-1)/b_k -- then read the metrics off those. Nothing here can be a
    transcription mistake of mine, and it is strictly more accurate than any
    model written from memory, since the coefficients are exact.

    If the optimizer still exploits this one, the claim is not about sloppy
    derivation at any level. It is about the approximation itself being a
    surface the optimizer can push against.
    """
    q = derive_quantities(num, den, svar,
                          extra={"C_prs1": G_2 / omega_t})
    w1, w2 = q["w_p1"], q["w_p2"]
    wg, wz = q["w_GBW"], q["w_z1"]
    # atan of a signed zero handles LHP (lead) and RHP (lag) without a branch.
    metrics = {
        "Gain_dB": 20 * sp.log(q["DC_gain"]) / sp.log(10),
        "GBW_Hz": wg / (2 * sp.pi),
        "PM_deg": 90 - sp.atan(wg / w2) * DEG + sp.atan(wg / wz) * DEG,
        "Power_uW": POWER,
    }
    return metrics, w2


MODELS = [
    ("textbook two-stage Miller", TEXTBOOK, A_w_p2),
    ("careful hand derivation", CAREFUL, B_w_p2),
]


def run(name: str, metrics, w_p2, guard: bool, exact, spec: Spec, n: int = 14):
    """Solve n times and score each design the way whiteop_mode.py does."""
    preds = []
    if guard:
        g = Predicate("guard", "|p_2| >= 2*GBW", w_p2, w_gbw, 2.0)
        g.promoted, g.enforced_margin = True, 2.0
        preds = [g]

    shipped = false_ok = 0
    pm_errs = []
    for k in range(n):
        sr = solve(metrics, preds, spec, dict(CONSTANTS), n_starts=6, seed=1000 * k)
        if not sr.converged:
            continue
        ex = exact_metrics(exact, sr.params)
        approx_ok = (sr.metrics["Gain_dB"] >= spec.gain_db_min
                     and sr.metrics["GBW_Hz"] >= spec.gbw_hz_min
                     and spec.pm_deg_min <= sr.metrics["PM_deg"] <= spec.pm_deg_max
                     and sr.metrics["Power_uW"] <= spec.power_uw_max)
        if not approx_ok:
            continue
        shipped += 1
        pm_errs.append(abs(sr.metrics["PM_deg"] - ex["PM_deg"]))
        if not specs_met(ex, spec)[0]:
            false_ok += 1

    tag = "guard ENFORCED " if guard else "no guard       "
    if shipped == 0:
        print(f"  {name:<28} {tag} no design the model itself calls good")
        return
    med = sorted(pm_errs)[len(pm_errs) // 2]
    print(f"  {name:<28} {tag} false-success {100*false_ok/shipped:3.0f}% "
          f"({false_ok}/{shipped})   PM err median {med:5.1f} deg")


def main() -> int:
    num, den, s_raw, _ = raw_tf(netlist("MZC"))
    exact = sp.cancel(sp.together(num / den)).subs({s_raw: S})
    spec = Spec()

    print("Same optimizer, same specs, same scoring as whiteop_mode.py.")
    print("For reference, live LLM runs scored 76% false-success (26/34),")
    print("or 78% (7/9) counting one independent point per run.\n")

    models = list(MODELS)
    pr_metrics, pr_w_p2 = pole_ratio_model(num, den, s_raw)
    models.append(("engine pole-ratio (best case)", pr_metrics, pr_w_p2))

    for name, metrics, w_p2 in models:
        for guard in (False, True):
            run(name, metrics, w_p2, guard, exact, spec)
    print("\n  A high rate WITHOUT the guard and a low rate WITH it means the")
    print("  finding is about enforcing validity conditions, not about who")
    print("  derived the model.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
