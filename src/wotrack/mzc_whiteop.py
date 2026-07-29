"""White-Op's own MZC approximation model, transcribed from its released logs.

Everything here is White-Op's, not ours: the simplified pole/zero model of
steps 5-6 and the "Additional Constraints" A/B/C it stated along the way. It is
reproduced faithfully so the sweep is testing *their* reasoning rather than a
strawman.

Sources, all under ``white_op/experiments/MZC_design_example/iteration_01/``:

* ``..._step04_..._clean.md`` - substitution rules and the ``<real_hs>`` block
* ``..._step05_..._clean.md`` - Constraints A1, A3, B1
* ``..._step06_..._clean.md`` - Constraints C1, C3 and the ``<cooked_formula>``
  expressions for GBW, |p_2| and PM
"""

from __future__ import annotations

from typing import Dict, Iterable, Optional

import sympy as sp

from .decisions import DecisionLog, DecisionType

__all__ = [
    "SYMBOLS",
    "simplified_transfer_function",
    "whiteop_decision_log",
    "derived_quantities",
    "ITERATION_01_PARAMS",
    "ITERATION_02_PARAMS",
    "OMEGA_T",
    "C_L_VALUE",
    "R_L_VALUE",
    "ENFORCED_IN_GEKKO",
    "CM_LOWER_BOUND",
]

# Which stated conditions actually became constraints in the step-7 GEKKO model.
# Read off ``iteration_01/python_codes/..._code1.py`` lines 170-208: the model
# constrains Gain, GBW, Power, PM, plus "A2", "B1" and "C1". There is no
# constraint on |p_2| versus the unity-gain frequency.
ENFORCED_IN_GEKKO = {
    "approx-01": "A_1 in [40, 80] by variable bounds",
    "approx-03": "term_LHS >= term_RHS  (discriminant, 'B1')",
    "approx-04": "Gf_uS >= 1.1 * G1_uS  ('C1')",
}

s = sp.Symbol("s")

G_1, G_2, G_f = sp.symbols("G_1 G_2 G_f", positive=True)
A_1, A_2, A_f = sp.symbols("A_1 A_2 A_f", positive=True)
C_m = sp.Symbol("C_m", positive=True)
C_L, R_L, Cprs_1 = sp.symbols("C_L R_L Cprs_1", positive=True)

SYMBOLS = dict(
    G_1=G_1, G_2=G_2, G_f=G_f, A_1=A_1, A_2=A_2, A_f=A_f,
    C_m=C_m, C_L=C_L, R_L=R_L, Cprs_1=Cprs_1,
)

# From the netlist: C_L 10p, R_L 10Meg, Cprs_1 = G_2/6.28*5n.
C_L_VALUE = 1e-11
R_L_VALUE = 1e7
OMEGA_T = 6.28 / 5e-9  # rad/s; Cprs = G_next / omega_t

# The solved design points White-Op published.
ITERATION_01_PARAMS: Dict[str, float] = {
    "G_1": 2.372613e-05, "G_2": 2.965766e-04, "G_f": 2.609874e-05,
    "A_1": 80.0, "A_2": 40.0, "A_f": 40.0, "C_m": 1.000000e-14,
}
ITERATION_02_PARAMS: Dict[str, float] = {
    "G_1": 1e-05, "G_2": 1.433054e-04, "G_f": 1.022324e-05,
    "A_1": 60.694897, "A_2": 40.346546, "A_f": 78.758472, "C_m": 1.501661e-12,
}


def derived_quantities(params: Dict[str, float]) -> Dict[str, float]:
    """Quantities the tracked conditions refer to but that are not free variables.

    Computed from *White-Op's own* simplified expressions, because the whole
    question is whether those expressions describe the design point they were
    used to pick.
    """
    g1, g2, gf = params["G_1"], params["G_2"], params["G_f"]
    a1, cm = params["A_1"], params["C_m"]
    cprs1 = g2 / OMEGA_T
    cl = params.get("C_L", C_L_VALUE)

    w_gbw = g1 / cm                                  # step 6: omega_GBW = G_1/C_m
    w_p2 = g2 * cm / (cl * (cm + cprs1))             # step 6: |p_2|
    gbw_hz = w_gbw / (2 * sp.pi.evalf())

    # Step-4 <real_hs> coefficients, needed by Constraint B1 (b_1^2 >> 4 b_0 b_2).
    a2v, afv = params["A_2"], params["A_f"]
    rl = params.get("R_L", R_L_VALUE)
    g_out = g2 / a2v + gf / afv + 1 / rl
    a_0 = g1 * g2 + g1 * gf / a1
    a_1v = gf * cprs1 + cm * (gf - g1)
    b_0 = (g1 / a1) * g_out
    b_1 = g2 * cm + g_out * (cprs1 + cm) + (g1 / a1) * (cl + cm)
    b_2 = cprs1 * (cl + cm) + cl * cm

    w_z1 = abs(a_0 / a_1v) if a_1v != 0 else float("inf")

    return {
        "Cprs_1": cprs1,
        "C_L": cl,
        "R_L": rl,
        "omega_GBW": w_gbw,
        "GBW": float(gbw_hz),
        "p_2": w_p2,
        "z_1": w_z1,
        "a_0": a_0,
        "a_1": a_1v,
        "b_0": b_0,
        "b_1": b_1,
        "b_2": b_2,
    }


def simplified_transfer_function() -> sp.Expr:
    """White-Op's simplified MZC model as a transfer function.

    Reconstructed from the step-6 ``<cooked_formula>`` pole/zero positions, which
    is exactly the model its optimizer was handed::

        H(s) = A_dc * (1 + s/z_1) / ((1 + s/|p_1|) * (1 + s/|p_2|))
    """
    cprs1 = G_2 / OMEGA_T

    # Step 4 <real_hs> coefficients, in design variables.
    a_0 = G_1 * G_2 + G_1 * G_f / A_1
    a_1 = G_f * cprs1 + C_m * (G_f - G_1)
    b_0 = (G_1 / A_1) * (G_2 / A_2 + G_f / A_f + 1 / R_L)
    b_1 = (
        G_2 * C_m
        + (G_2 / A_2 + G_f / A_f + 1 / R_L) * (cprs1 + C_m)
        + (G_1 / A_1) * (C_L + C_m)
    )

    A_dc = a_0 / b_0
    w_p1 = b_0 / b_1                       # dominant pole (Constraint B1)
    w_p2 = G_2 * C_m / (C_L * (C_m + cprs1))
    z_1 = a_0 / a_1                        # LHP under Constraint C1 (G_f > 1.1 G_1)

    return A_dc * (1 + s / z_1) / ((1 + s / w_p1) * (1 + s / w_p2))


def CM_LOWER_BOUND(params: Dict[str, float]) -> float:
    """The step-7 'A2' constraint bound: ``C_m >= G_1*C_L/(G_2*A_1)``.

    White-Op's optimizer parked exactly on this bound in iteration 1, which is
    what drove ``C_m`` down to where the compensation model stopped being valid.
    """
    return params["G_1"] * params.get("C_L", C_L_VALUE) / (params["G_2"] * params["A_1"])


def whiteop_decision_log(omit: Optional[Iterable[str]] = None) -> DecisionLog:
    """The decision log White-Op *would* have produced, had it kept one.

    Every entry quotes a constraint White-Op actually stated in its released
    logs; nothing here is invented. *omit* drops decisions by id, which is how
    the sweep detector is validated by ablation: remove a condition that is
    known to matter and confirm the sweep reports the resulting divergences as
    unexplained.
    """
    omit = set(omit or ())
    log = DecisionLog(design="MZC")

    log.add(
        DecisionType.TOPOLOGY,
        choice="MZC (Miller Zero Compensation), two gain stages plus a feedforward gm",
        reasoning=(
            "Two-stage Miller topology reaches 60 dB with the smallest compensation "
            "capacitor and lowest power; the feedforward G_f places an LHP zero that "
            "buys phase margin instead of spending current to push p_2 out."
        ),
        step=1,
    )

    log.add(
        DecisionType.APPROXIMATION,
        choice="drop G_1*G_f/A_1 against G_1*G_2 in a_0",
        reasoning="step 5 Constraint A1: with A_1 >= 40 the second term is under 2.5% of the first",
        validity_condition="A_1 >> 1",
        step=5,
    )
    log.add(
        DecisionType.APPROXIMATION,
        choice="drop C_prs1 against C_L in b_2",
        reasoning="step 5 Constraint A3: C_L is 10 pF by spec against a parasitic in the fF range",
        validity_condition="C_L >> Cprs_1",
        step=5,
    )
    log.add(
        DecisionType.APPROXIMATION,
        choice="factor D(s) as two widely separated real poles, p_1 = b_0/b_1, p_2 = b_1/b_2",
        reasoning=(
            "step 5 Constraint B1: Miller compensation makes G_2*C_m dominate b_1, so "
            "b_1^2 >> 4*b_0*b_2 and the roots are real and well separated"
        ),
        validity_condition="b_1**2 >> 4*b_0*b_2",
        step=5,
    )
    log.add(
        DecisionType.APPROXIMATION,
        choice="treat the numerator zero as an LHP zero providing phase lead",
        reasoning="step 6 Constraint C1: G_f > 1.1*G_1 guarantees a_1 > 0 and hence an LHP zero",
        validity_condition="G_f > 1.1*G_1",
        step=6,
        margin=1.0,
    )
    log.add(
        DecisionType.APPROXIMATION,
        choice="single-pole GBW: GBW = G_1/(2*pi*C_m)",
        reasoning=(
            "step 6 Constraint C3: with a dominant pole the gain rolls off at 20 dB/dec "
            "from p_1, so unity gain sits at G_1/C_m"
        ),
        validity_condition="p_2 > 2*omega_GBW",
        step=6,
        margin=1.0,
    )

    for bad_id in omit:
        log.decisions = [d for d in log.decisions if d.id != bad_id]

    return log
