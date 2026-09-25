"""Named quantities the engine derives, for predicates to be written over.

Why this exists
---------------
The design splits algebra (engine) from judgment (LLM). Predicates broke that
split: their text is judgment, but their *expression* was algebra the model wrote
by hand -- and in the first live run it wrote `b_2` with coefficients orders of
magnitude out, so the predicate did not implement the condition its own text
described. Nothing in the loop caught it, because predicates are checked for
satisfaction, never for fidelity to their claim.

So the LLM no longer writes that algebra. It references these names, and the
engine substitutes its own derived expressions. Choosing *which* quantities to
relate, and with what margin, is still entirely the model's judgment -- it can
still pick the wrong condition, which is exactly what the acceptance test is
there to measure. It simply can no longer write a predicate that means something
other than what it says.

Metric formulas are deliberately left free-form. Those carry the model's
approximation choices, and step 3 already verifies them against the exact
transfer function, so an error there is caught. Predicates had no such check.
"""

from __future__ import annotations

from typing import Dict, List, Tuple

import sympy as sp

__all__ = ["derive_quantities", "catalog_description"]


def derive_quantities(
    num: sp.Expr, den: sp.Expr, svar: sp.Symbol,
    extra: Dict[str, sp.Expr] | None = None,
) -> Dict[str, sp.Expr]:
    """Build the catalog of named quantities from an exact transfer function.

    Pole and zero entries are the standard *widely separated* estimates,
    successive coefficient ratios. They are estimates, not exact roots, and the
    prompt says so -- a model relying on them still needs a separation condition,
    which is the judgment under test.
    """
    N = sp.Poly(sp.expand(num), svar)
    D = sp.Poly(sp.expand(den), svar)
    a = {N.degree() - i: sp.expand(c) for i, c in enumerate(N.all_coeffs())}
    b = {D.degree() - i: sp.expand(c) for i, c in enumerate(D.all_coeffs())}

    q: Dict[str, sp.Expr] = {}
    for k, v in a.items():
        q[f"a_{k}"] = v
    for k, v in b.items():
        q[f"b_{k}"] = v

    q["DC_gain"] = a[0] / b[0]

    # Pole magnitudes in rad/s, dominant first: b_0/b_1, b_1/b_2, ...
    for k in range(1, D.degree() + 1):
        if k in b and (k - 1) in b:
            q[f"w_p{k}"] = b[k - 1] / b[k]

    # Zero magnitudes in rad/s, lowest first.
    for k in range(1, N.degree() + 1):
        if k in a and (k - 1) in a:
            q[f"w_z{k}"] = a[k - 1] / a[k]

    # DC gain times the coefficient-ratio dominant-pole estimate simplifies
    # algebraically to a_0/b_1. It is a GBW proxy, not the exact unity-gain
    # crossing of the full transfer function. G_1/C_m is a further model
    # approximation that the proposer must justify.
    q["w_GBW"] = a[0] / b[1] if 1 in b else sp.nan
    q["GBW_Hz"] = q["w_GBW"] / (2 * sp.pi)

    if 2 in b:
        q["discriminant"] = b[1] ** 2 - 4 * b[0] * b[2]

    if extra:
        q.update(extra)
    return q


_DESCRIPTIONS = {
    "a_k": "numerator coefficient of s^k (exact)",
    "b_k": "denominator coefficient of s^k (exact)",
    "DC_gain": "a_0/b_0, the exact DC gain (linear, not dB)",
    "w_pk": "pole magnitude estimate k in rad/s, dominant first: b_(k-1)/b_k. "
            "An ESTIMATE assuming widely separated poles",
    "w_zk": "zero magnitude estimate k in rad/s: a_(k-1)/a_k",
    "w_GBW": "a_0/b_1, an algebraically exact coefficient-ratio GBW ESTIMATE "
             "in rad/s, not the true unity-gain crossing. G_1/C_m is a "
             "further approximation you must justify",
    "GBW_Hz": "w_GBW/(2*pi), a frequency estimate, not the true crossing",
    "discriminant": "b_1^2 - 4*b_0*b_2; positive means the two slowest poles are real",
    "C_prs1": "G_2/omega_t, the second-stage input capacitance",
}


def catalog_description(names: List[str]) -> str:
    """Render the catalog for the prompt, grouping the indexed families."""
    lines: List[str] = []
    fams: Dict[str, List[str]] = {}
    for n in names:
        if n[:2] in ("a_", "b_") and n[2:].isdigit():
            fams.setdefault(n[0] + "_k", []).append(n)
        elif n.startswith("w_p") and n[3:].isdigit():
            fams.setdefault("w_pk", []).append(n)
        elif n.startswith("w_z") and n[3:].isdigit():
            fams.setdefault("w_zk", []).append(n)
        else:
            fams.setdefault(n, []).append(n)

    for fam, members in fams.items():
        desc = _DESCRIPTIONS.get(fam, "")
        shown = ", ".join(sorted(members)) if len(members) > 1 else members[0]
        lines.append(f"  {shown:<28} {desc}")
    return "\n".join(lines)
