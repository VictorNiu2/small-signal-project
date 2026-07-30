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

from predicate import SOLVER_TOL, Predicate

__all__ = ["VerificationResult", "verify_simplification", "sample_claimed_regime"]

_S = sp.Symbol("s")


def _lambdify(expr: sp.Expr, names: Sequence[str]):
    syms = [sp.Symbol(n) for n in names]
    return sp.lambdify((_S, *syms), expr, modules="numpy")


def _predicate_mask(
    predicates: Sequence[Predicate],
    names: Sequence[str],
    cols: Sequence[np.ndarray],
    tol: float,
) -> np.ndarray:
    """Vectorised "does every predicate hold" mask over a batch of design points.

    Predicates now carry the engine's substituted algebra, which is far bigger
    than the hand-written expressions they replaced. Evaluating those per point
    through ``sp.N(expr.subs(...))`` is slow enough to look like a hang, so each
    side is lambdified once and applied to the whole batch.
    """
    n = len(cols[0])
    keep = np.ones(n, dtype=bool)
    syms = [sp.Symbol(k) for k in names]
    known = set(names)

    for p in predicates:
        free = {x.name for x in (p.lhs.free_symbols | p.rhs.free_symbols)}
        if not free <= known:
            continue                      # not evaluable here; not evidence
        fl = sp.lambdify(syms, p.lhs, modules="numpy")
        fr = sp.lambdify(syms, p.rhs, modules="numpy")
        with np.errstate(all="ignore"):
            lhs = np.broadcast_to(np.asarray(fl(*cols), dtype=float), (n,))
            rhs = np.broadcast_to(np.asarray(fr(*cols), dtype=float), (n,))
            ok = np.abs(lhs) >= (1.0 - tol) * p.margin * np.abs(rhs)
            ok |= rhs == 0.0              # matches Predicate.check's rhs==0 case
            ok &= np.isfinite(lhs) & np.isfinite(rhs)
        keep &= ok
    return keep


def admitted_fractions(
    bounds: Dict[str, Tuple[float, float]],
    predicates: Sequence[Predicate],
    constants: Dict[str, float],
    n: int = 4000,
    seed: int = 0,
    tol: float = SOLVER_TOL,
) -> List[Tuple[str, float]]:
    """Fraction of the design space each predicate admits, on its own.

    When the joint regime is empty this says which predicates are responsible,
    so the model can be told "these are too tight" instead of the useless and
    misleading "your simplification is wrong".
    """
    rng = np.random.default_rng(seed)
    keys = sorted(bounds)
    lo = np.array([math.log10(bounds[k][0]) for k in keys])
    hi = np.array([math.log10(bounds[k][1]) for k in keys])
    draws = 10 ** rng.uniform(lo, hi, size=(n, len(keys)))
    names = keys + sorted(constants)
    cols = [draws[:, i] for i in range(len(keys))]
    cols += [np.full(n, constants[k]) for k in sorted(constants)]

    out: List[Tuple[str, float]] = []
    for p in predicates:
        keep = _predicate_mask([p], names, cols, tol)
        out.append((p.id, float(keep.mean())))
    return sorted(out, key=lambda t: t[1])


def sample_claimed_regime(
    bounds: Dict[str, Tuple[float, float]],
    predicates: Sequence[Predicate],
    constants: Dict[str, float],
    n: int = 200,
    seed: int = 0,
    max_tries: int = 400,
    tol: float = SOLVER_TOL,
) -> List[Dict[str, float]]:
    """Draw points log-uniformly from *bounds* that satisfy every predicate.

    Log-uniform because these variables span decades; uniform sampling would put
    nearly every draw in the top decade and never probe the corner where an
    approximation fails.
    """
    keys = sorted(bounds)
    lo = np.array([math.log10(bounds[k][0]) for k in keys])
    hi = np.array([math.log10(bounds[k][1]) for k in keys])
    names = keys + sorted(constants)

    out: List[Dict[str, float]] = []
    budget = max(max_tries * n, n)
    drawn = 0
    rng = np.random.default_rng(seed)

    while len(out) < n and drawn < budget:
        batch = min(max(4 * n, 2000), budget - drawn)
        drawn += batch
        draws = 10 ** rng.uniform(lo, hi, size=(batch, len(keys)))
        cols = [draws[:, i] for i in range(len(keys))]
        cols += [np.full(batch, constants[k]) for k in sorted(constants)]
        keep = _predicate_mask(predicates, names, cols, tol)
        for i in np.flatnonzero(keep):
            out.append({**constants, **dict(zip(keys, draws[i]))})
            if len(out) >= n:
                break
    return out


def response_metrics(H: np.ndarray, freqs: np.ndarray) -> Dict[str, float]:
    """Gain / GBW / PM read off a sampled frequency response."""
    mag = np.abs(H)
    if not np.isfinite(mag).any() or mag[0] <= 0:
        return {"gain_db": math.nan, "gbw_hz": math.nan, "pm_deg": math.nan}
    phase = np.unwrap(np.angle(H)) - np.angle(H[0])
    out = {"gain_db": 20 * math.log10(mag[0]), "gbw_hz": math.nan, "pm_deg": math.nan}
    below = np.where(mag < 1.0)[0]
    if below.size and below[0] > 0:
        i = below[0]
        y0, y1 = math.log10(mag[i - 1]), math.log10(mag[i])
        t = 0.0 if y1 == y0 else -y0 / (y1 - y0)
        lx0, lx1 = math.log10(freqs[i - 1]), math.log10(freqs[i])
        out["gbw_hz"] = 10 ** (lx0 + t * (lx1 - lx0))
        out["pm_deg"] = 180.0 + math.degrees(phase[i - 1] + t * (phase[i] - phase[i - 1]))
    return out


def metric_error(exact_m: Dict[str, float], simp_m: Dict[str, float]) -> float:
    """Disagreement in the quantities the design is actually specified on.

    Each term is normalised by the scale that matters for the design decision,
    so the three are commensurate:

      gain  relative error on the linear gain
      GBW   relative error
      PM    degrees, over the 45-degree width of the allowed PM band

    Scoring pointwise |H| instead lets a single worst frequency, often far from
    anything the specs care about, dominate the verdict.
    """
    terms = []
    ge, gs = exact_m["gain_db"], simp_m["gain_db"]
    if math.isfinite(ge) and math.isfinite(gs):
        terms.append(abs(10 ** (gs / 20) - 10 ** (ge / 20)) / max(10 ** (ge / 20), 1e-300))
    be, bs = exact_m["gbw_hz"], simp_m["gbw_hz"]
    if math.isfinite(be) and math.isfinite(bs) and be > 0:
        terms.append(abs(bs - be) / be)
    pe, ps = exact_m["pm_deg"], simp_m["pm_deg"]
    if math.isfinite(pe) and math.isfinite(ps):
        terms.append(abs(ps - pe) / 45.0)
    return max(terms) if terms else math.nan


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
    max_metric_error: float = math.nan
    median_metric_error: float = math.nan
    max_selectable_error: float = math.nan
    n_selectable: int = 0
    score: str = "response"
    """Which error drives the verdict.

    'response'    max pointwise |H| error over the band. The incumbent.
    'metrics'     max Gain/GBW/PM error. Fragile -- one absurd design point
                  (G_f/G_1 = 85, PM 164 deg) destroys the separation.
    'selectable'  max Gain/GBW/PM error over designs the SIMPLIFIED model
                  believes meet spec. Best separation measured (6.7x vs 2.5x),
                  but validated on MZC only.
    """

    @property
    def error(self) -> float:
        if self.score == "metrics":
            return self.max_metric_error
        if self.score == "selectable":
            return self.max_selectable_error
        return self.max_rel_error

    @property
    def passed(self) -> bool:
        return (
            self.n_points > 0
            and math.isfinite(self.error)
            and self.error <= self.tolerance
        )

    def feedback(self) -> str:
        """Text handed back to the LLM when verification fails."""
        if self.passed:
            return ""
        lines = [
            "Your simplified transfer function was checked against the exact one at "
            f"{self.n_points} random design points drawn from the region your own "
            "predicates claim to be valid.",
            f"Worst error: {self.error:.3g} (tolerance {self.tolerance:.3g}, "
            f"scored on {self.score}).",
            f"  pointwise |H| error: max {self.max_rel_error:.3g}, "
            f"median {self.median_rel_error:.3g}",
            f"  Gain/GBW/PM error:   max {self.max_metric_error:.3g}, "
            f"median {self.median_metric_error:.3g}",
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
    f_min: float = 1e-2,
    f_max: float = 1e10,
    n_freq: int = 500,
    score: str = "response",
    spec_gain_db: float = 60.0,
    spec_pm_deg: Tuple[float, float] = (45.0, 90.0),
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
    merrors: List[float] = []
    sel_errors: List[float] = []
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
        me_, ms_ = response_metrics(He, freqs), response_metrics(Hs, freqs)
        merr = metric_error(me_, ms_)
        merrors.append(merr)
        # "Selectable": designs the optimizer could actually pick, i.e. ones the
        # SIMPLIFIED model believes meet spec. Filtering on the exact response
        # instead would throw away the very failures this exists to catch --
        # White-Op's own bad design had an exact PM of 6 degrees.
        if (math.isfinite(merr)
                and math.isfinite(ms_["pm_deg"])
                and spec_pm_deg[0] <= ms_["pm_deg"] <= spec_pm_deg[1]
                and ms_["gain_db"] >= spec_gain_db):
            sel_errors.append(merr)
        if score == "metrics":
            err = merr if math.isfinite(merr) else err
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

    finite_m = [m for m in merrors if math.isfinite(m)]
    return VerificationResult(
        n_points=len(errors),
        n_sampled_ok=len(points),
        max_rel_error=float(np.max(errors)),
        median_rel_error=float(np.median(errors)),
        tolerance=tolerance,
        worst_point=worst,
        worst_detail=worst_detail,
        max_metric_error=float(np.max(finite_m)) if finite_m else math.nan,
        median_metric_error=float(np.median(finite_m)) if finite_m else math.nan,
        max_selectable_error=float(np.max(sel_errors)) if sel_errors else math.nan,
        n_selectable=len(sel_errors),
        score=score,
    )
