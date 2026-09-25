"""Step 3: verify the LLM's transfer function and submitted metric formulas.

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

The transfer function is checked throughout the claimed region. Metric formulas
are checked where their own predictions meet every specification, because those
are the designs the optimizer can select. Formula error elsewhere is reported
as a diagnostic. The chosen design is checked again in loop.py once all
predicates hold.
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
            # An unevaluable condition cannot define a verified regime. In
            # particular, silently skipping an s-dependent predicate would
            # admit designs whose claimed validity condition was never checked.
            return np.zeros(n, dtype=bool)
        fl = sp.lambdify(syms, p.lhs, modules="numpy")
        fr = sp.lambdify(syms, p.rhs, modules="numpy")
        with np.errstate(all="ignore"):
            lhs = np.broadcast_to(np.asarray(fl(*cols), dtype=float), (n,))
            rhs = np.broadcast_to(np.asarray(fr(*cols), dtype=float), (n,))
            target = p.margin * rhs
            scale = np.maximum(np.abs(lhs), np.abs(target))
            ok = lhs >= target - tol * scale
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


def _boundary_probes(points, bounds, predicates, constants, limit):
    """Probe feasible design-space faces near sampled interior points."""
    if not points or limit <= 0:
        return []
    keys = sorted(bounds)
    anchors = [points[i] for i in sorted({0, len(points) // 2, len(points) - 1})]
    candidates = []
    for anchor in anchors:
        for key in keys:
            for edge in bounds[key]:
                candidates.append({**anchor, key: edge})
    names = keys + sorted(constants)
    cols = [np.array([pt[k] for pt in candidates]) for k in names]
    keep = _predicate_mask(predicates, names, cols, SOLVER_TOL)
    return [candidates[i] for i in np.flatnonzero(keep)[:limit]]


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


def formula_error(formulas: Dict[str, float], response: Dict[str, float],
                  power_uw: float) -> float:
    """Largest spec-scaled error in the four formulas used by the optimizer."""
    expected = (response["gain_db"], response["gbw_hz"],
                response["pm_deg"], power_uw)
    keys = ("Gain_dB", "GBW_Hz", "PM_deg", "Power_uW")
    values = [formulas.get(k, math.nan) for k in keys]
    if not all(math.isfinite(v) for v in (*expected, *values)):
        return math.inf
    try:
        gain_err = abs(10 ** ((values[0] - expected[0]) / 20) - 1)
    except OverflowError:
        return math.inf
    gbw_err = abs(values[1] - expected[1]) / max(expected[1], 1e-300)
    pm_err = abs(values[2] - expected[2]) / 45.0
    power_err = abs(values[3] - expected[3]) / max(expected[3], 1e-300)
    return max(gain_err, gbw_err, pm_err, power_err)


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
    required_points: int = 1
    max_formula_error: float = math.nan
    median_formula_error: float = math.nan
    max_formula_error_all: float = math.nan
    median_formula_error_all: float = math.nan
    formulas_checked: bool = False
    n_formula_selectable: int = 0
    required_formula_selectable: int = 0
    formula_worst_point: Optional[Dict[str, float]] = None
    formula_worst_detail: Dict[str, float] = field(default_factory=dict)
    selectable_points: List[Dict[str, float]] = field(default_factory=list)
    """Verified sampled designs satisfying the submitted metric specifications."""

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
            self.n_points >= self.required_points
            and math.isfinite(self.error)
            and self.error <= self.tolerance
            and (not self.formulas_checked or
                 (self.n_formula_selectable >= self.required_formula_selectable
                  and math.isfinite(self.max_formula_error)
                  and self.max_formula_error <= self.tolerance))
        )

    def feedback(self) -> str:
        """Text handed back to the LLM when verification fails."""
        if self.passed:
            return ""
        if self.n_points < self.required_points:
            return (f"Only {self.n_points} of {self.required_points} requested "
                    "design points in the claimed regime gave usable responses. "
                    "The approximation is unverifiable at this sample size. "
                    "Loosen the predicates or propose a model with a larger "
                    "valid region.")
        if (self.formulas_checked and
                self.n_formula_selectable < self.required_formula_selectable):
            return (f"Only {self.n_formula_selectable} of "
                    f"{self.required_formula_selectable} required sampled designs "
                    "are selectable under your own metric formulas and the "
                    "specifications. The formulas cannot be verified on enough "
                    "candidate designs. Widen the claimed region or correct "
                    "the formulas.")
        lines = [
            "Your simplified transfer function was checked against the exact one at "
            f"{self.n_points} random design points drawn from the region your own "
            "predicates claim to be valid.",
            f"Transfer-function error: {self.error:.3g} "
            f"(tolerance {self.tolerance:.3g}, scored on {self.score}).",
            f"  pointwise |H| error: max {self.max_rel_error:.3g}, "
            f"median {self.median_rel_error:.3g}",
            f"  Gain/GBW/PM error:   max {self.max_metric_error:.3g}, "
            f"median {self.median_metric_error:.3g}",
        ]
        if self.formulas_checked:
            lines.append(
                f"  Submitted formula error on {self.n_formula_selectable} "
                f"selectable designs: max {self.max_formula_error:.3g}, "
                f"median {self.median_formula_error:.3g}")
            lines.append(f"  All claimed-regime points (diagnostic): max "
                         f"{self.max_formula_error_all:.3g}, "
                         f"median {self.median_formula_error_all:.3g}")
            if self.formula_worst_point is not None:
                lines.append("Worst formula disagreement at design point:")
                lines.extend(f"    {k} = {v:.6g}"
                             for k, v in sorted(self.formula_worst_point.items()))
                lines.extend(f"    {k} = {v:.6g}"
                             for k, v in self.formula_worst_detail.items())
        if self.worst_point:
            lines.append("Worst point (all your predicates HOLD here):")
            for k, v in sorted(self.worst_point.items()):
                lines.append(f"    {k} = {v:.6g}")
        if self.worst_detail:
            lines.append("At that point:")
            for k, v in self.worst_detail.items():
                lines.append(f"    {k} = {v:.6g}")
        lines.append(
            "Your predicates admit these points. Correct the metric formulas "
            "or the simplified transfer function, or add a condition that "
            "excludes a region where either approximation fails."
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
    spec_gbw_hz: float = 0.5e6,
    spec_pm_deg: Tuple[float, float] = (45.0, 90.0),
    spec_power_uw: float = 250.0,
    metric_formulas: Optional[Dict[str, sp.Expr]] = None,
) -> VerificationResult:
    """Compare *simplified* against *exact* over frequency, inside the claimed regime."""
    points = sample_claimed_regime(bounds, predicates, constants, n=n, seed=seed)
    if not points:
        return VerificationResult(
            0, 0, float("nan"), float("nan"), tolerance,
            note="no sampled point satisfied all predicates; the claimed regime "
                 "may be empty within the design bounds",
            required_points=n, formulas_checked=metric_formulas is not None,
        )
    # Random interior draws can miss a bad approximation on an admitted face
    # of the design bounds. Only add probes after the requested random sample
    # is complete, so they cannot disguise an insufficiently sampled regime.
    if len(points) >= n:
        points += _boundary_probes(
            points, bounds, predicates, constants,
            limit=min(2 * len(bounds), max(2, math.ceil(0.15 * n))),
        )

    names = sorted(set(bounds) | set(constants))
    fe = _lambdify(exact, names)
    fs = _lambdify(simplified, names)
    metric_fns = None
    if metric_formulas is not None:
        syms = [sp.Symbol(k) for k in names]
        metric_fns = {
            k: sp.lambdify(syms, expr, modules="numpy")
            for k, expr in metric_formulas.items()
        }
    freqs = np.logspace(math.log10(f_min), math.log10(f_max), n_freq)
    jw = 2j * np.pi * freqs

    errors: List[float] = []
    merrors: List[float] = []
    sel_errors: List[float] = []
    formula_errors: List[float] = []
    selectable_formula_errors: List[float] = []
    selectable_points: List[Dict[str, float]] = []
    formula_worst_point, formula_worst_detail = None, {}
    formula_worst_error = -1.0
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
        if metric_fns is not None:
            try:
                claimed = {k: float(fn(*args)) for k, fn in metric_fns.items()}
                power = 0.09 * sum(pt[k] for k in pt if k.startswith("G")) * 1e6
                ferr = formula_error(claimed, ms_, power)
                selectable = (claimed.get("Gain_dB", math.nan) >= spec_gain_db
                              and claimed.get("GBW_Hz", math.nan) >= spec_gbw_hz
                              and spec_pm_deg[0] <= claimed.get("PM_deg", math.nan)
                              <= spec_pm_deg[1]
                              and claimed.get("Power_uW", math.nan) <= spec_power_uw)
                if selectable:
                    selectable_formula_errors.append(ferr)
                    if math.isfinite(ferr):
                        selectable_points.append({k: pt[k] for k in bounds})
                if selectable and ferr > formula_worst_error:
                    formula_worst_error = ferr
                    formula_worst_point = dict(pt)
                    formula_worst_detail = {
                        "claimed_gain_dB": claimed.get("Gain_dB", math.nan),
                        "response_gain_dB": ms_["gain_db"],
                        "claimed_GBW_Hz": claimed.get("GBW_Hz", math.nan),
                        "response_GBW_Hz": ms_["gbw_hz"],
                        "claimed_PM_deg": claimed.get("PM_deg", math.nan),
                        "response_PM_deg": ms_["pm_deg"],
                        "claimed_power_uW": claimed.get("Power_uW", math.nan),
                        "reference_power_uW": power,
                    }
                formula_errors.append(ferr)
            except (TypeError, ValueError, ZeroDivisionError, OverflowError):
                formula_errors.append(math.inf)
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
            required_points=n, formulas_checked=metric_formulas is not None,
        )

    finite_m = [m for m in merrors if math.isfinite(m)]
    required_formula_selectable = min(n, max(5, math.ceil(n * 0.1)))
    note = (f"only {len(errors)} of {n} requested design points gave usable "
            "responses" if len(errors) < n else "")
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
        note=note,
        required_points=n,
        max_formula_error=(max(selectable_formula_errors)
                           if selectable_formula_errors else math.nan),
        median_formula_error=(float(np.median(selectable_formula_errors))
                              if selectable_formula_errors else math.nan),
        max_formula_error_all=(max(formula_errors)
                               if metric_fns is not None else math.nan),
        median_formula_error_all=(float(np.median(formula_errors))
                                  if metric_fns is not None else math.nan),
        formulas_checked=metric_fns is not None,
        n_formula_selectable=len(selectable_formula_errors),
        required_formula_selectable=(required_formula_selectable
                                     if metric_fns is not None else 0),
        formula_worst_point=formula_worst_point,
        formula_worst_detail=formula_worst_detail,
        selectable_points=selectable_points,
    )
