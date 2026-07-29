"""Step 3: verify the LLM's simplified transfer function against the exact one.

This is the load-bearing step. Without it, a wrong simplification and a wrong
constraint are indistinguishable -- which is the exact problem this design
exists to fix. Both expressions come from the same ground-truth derivation, so
any disagreement is approximation error and nothing else.

The subtlety is *where* to sample. Comparing at one nominal design point proves
almost nothing; White-Op's model matched at its nominal point and was still
wrong by a factor of 44 in GBW elsewhere. So we sample inside the region the
proposal's own predicates claim to be valid. A discrepancy there is the
proposal's problem: either a simplification is wrong, or a predicate that would
have excluded the point is missing.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np
import sympy as sp

from predicate import Predicate

__all__ = ["VerificationResult", "verify_simplification", "sample_claimed_regime"]

_S = sp.Symbol("s")


def _lambdify(expr: sp.Expr, names: Sequence[str]):
    syms = [sp.Symbol(n) for n in names]
    return sp.lambdify((_S, *syms), expr, modules="numpy")


def sample_claimed_regime(
    bounds: Dict[str, Tuple[float, float]],
    predicates: Sequence[Predicate],
    constants: Dict[str, float],
    n: int = 200,
    seed: int = 0,
    max_tries: int = 400,
) -> List[Dict[str, float]]:
    """Draw points log-uniformly from *bounds* that satisfy every predicate.

    Log-uniform because these variables span decades; uniform sampling would put
    nearly every draw in the top decade and never probe the corner where an
    approximation fails.
    """
    rng = np.random.default_rng(seed)
    keys = sorted(bounds)
    lo = np.array([math.log10(bounds[k][0]) for k in keys])
    hi = np.array([math.log10(bounds[k][1]) for k in keys])

    out: List[Dict[str, float]] = []
    tries = 0
    while len(out) < n and tries < max_tries * n:
        tries += 1
        draw = dict(zip(keys, 10 ** rng.uniform(lo, hi)))
        point = {**constants, **draw}
        vals = {sp.Symbol(k): v for k, v in point.items()}
        if all(
            (not p.evaluable(point)) or p.check(vals)[0]
            for p in predicates
        ):
            out.append(point)
    return out


@dataclass
class VerificationResult:
    """Outcome of comparing simplified against exact inside the claimed regime."""

    n_points: int
    n_sampled_ok: int
    max_rel_error: float
    median_rel_error: float
    tolerance: float
    worst_point: Optional[Dict[str, float]] = None
    worst_detail: Dict[str, float] = field(default_factory=dict)
    note: str = ""

    @property
    def passed(self) -> bool:
        return (
            self.n_points > 0
            and math.isfinite(self.max_rel_error)
            and self.max_rel_error <= self.tolerance
        )

    def feedback(self) -> str:
        """Text handed back to the LLM when verification fails."""
        if self.passed:
            return ""
        lines = [
            "Your simplified transfer function was checked against the exact one at "
            f"{self.n_points} random design points drawn from the region your own "
            "predicates claim to be valid.",
            f"Worst relative error: {self.max_rel_error:.3g} "
            f"(tolerance {self.tolerance:.3g}); median {self.median_rel_error:.3g}.",
        ]
        if self.worst_point:
            lines.append("Worst point (all your predicates HOLD here):")
            for k, v in sorted(self.worst_point.items()):
                lines.append(f"    {k} = {v:.6g}")
        if self.worst_detail:
            lines.append("At that point:")
            for k, v in self.worst_detail.items():
                lines.append(f"    {k} = {v:.6g}")
        lines.append(
            "Because your predicates admit this point, either a simplification is "
            "invalid or a predicate that would exclude it is missing. Add the "
            "missing condition, or change the simplification."
        )
        return "\n".join(lines)


def verify_simplification(
    exact: sp.Expr,
    simplified: sp.Expr,
    bounds: Dict[str, Tuple[float, float]],
    predicates: Sequence[Predicate],
    constants: Dict[str, float],
    tolerance: float = 0.34,
    n: int = 200,
    seed: int = 0,
    f_min: float = 1e0,
    f_max: float = 1e9,
    n_freq: int = 400,
) -> VerificationResult:
    """Compare *simplified* against *exact* over frequency, inside the claimed regime."""
    points = sample_claimed_regime(bounds, predicates, constants, n=n, seed=seed)
    if not points:
        return VerificationResult(
            0, 0, float("nan"), float("nan"), tolerance,
            note="no sampled point satisfied all predicates; the claimed regime "
                 "may be empty within the design bounds",
        )

    names = sorted(set(bounds) | set(constants))
    fe = _lambdify(exact, names)
    fs = _lambdify(simplified, names)
    freqs = np.logspace(math.log10(f_min), math.log10(f_max), n_freq)
    jw = 2j * np.pi * freqs

    errors: List[float] = []
    worst, worst_err, worst_detail = None, -1.0, {}

    for pt in points:
        args = [float(pt[k]) for k in names]
        with np.errstate(all="ignore"):
            He = np.asarray(fe(jw, *args), dtype=complex)
            Hs = np.asarray(fs(jw, *args), dtype=complex)

        mag = np.abs(He)
        if not np.isfinite(mag).any() or mag[0] <= 0:
            continue
        # Restrict to the band that determines the metrics: DC through two
        # decades past unity gain. Far above that both are tiny and their
        # relative error says nothing about Gain, GBW or PM.
        below = np.where(mag < 1.0)[0]
        cutoff = freqs[below[0]] * 100 if below.size else f_max
        band = freqs <= cutoff

        with np.errstate(all="ignore"):
            rel = np.abs(Hs - He) / np.maximum(mag, 1e-300)
        rel = rel[band & np.isfinite(rel)]
        if rel.size == 0:
            continue

        err = float(np.max(rel))
        errors.append(err)
        if err > worst_err:
            worst_err, worst = err, dict(pt)
            ugf = freqs[below[0]] if below.size else float("nan")
            worst_detail = {
                "exact_dc_gain_dB": float(20 * np.log10(mag[0])),
                "exact_unity_gain_Hz": float(ugf),
                "C_m_over_C_prs1": float(
                    pt["C_m"] / (pt["G_2"] / constants["omega_t"])
                ) if "C_m" in pt and "G_2" in pt else float("nan"),
            }

    if not errors:
        return VerificationResult(
            0, len(points), float("nan"), float("nan"), tolerance,
            note="no point produced a usable frequency response",
        )

    return VerificationResult(
        n_points=len(errors),
        n_sampled_ok=len(points),
        max_rel_error=float(np.max(errors)),
        median_rel_error=float(np.median(errors)),
        tolerance=tolerance,
        worst_point=worst,
        worst_detail=worst_detail,
    )
