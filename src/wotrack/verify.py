"""Simplified-vs-exact verification by parameter sweep.

Both expressions come from the same engine, so any disagreement between them is
*approximation error* and nothing else — no simulator in the loop, no derivation
error to confound it. AC simulation stays where it belongs, as the final
ground-truth pass, not as the approximation metric.

The point of sweeping rather than checking one design point: a region where the
simplified transfer function departs from the exact one, **and no tracked
condition is violated there**, is a validity condition the LLM failed to state.
That is what :func:`sweep` reports as ``unexplained``. Matching at the nominal
design proves very little; White-Op's MZC run matched at nominal and still broke
once the optimizer pushed ``C_m`` to its bound.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Mapping, Optional, Sequence, Tuple

import numpy as np
import sympy as sp

from .decisions import DecisionLog

__all__ = [
    "Metrics",
    "frequency_response",
    "extract_metrics",
    "compare_at_point",
    "SweepPoint",
    "SweepReport",
    "sweep",
    "log_uniform_sampler",
]

_S = sp.Symbol("s")


def _lambdify(expr: sp.Expr, symbols: Sequence[sp.Symbol]) -> Callable:
    return sp.lambdify((_S, *symbols), expr, modules="numpy")


def _ordered_symbols(*exprs: sp.Expr) -> List[sp.Symbol]:
    syms = set()
    for e in exprs:
        syms |= {x for x in e.free_symbols if x.name != "s"}
    return sorted(syms, key=lambda x: x.name)


def frequency_response(
    expr: sp.Expr, params: Mapping[str, float], freqs: np.ndarray
) -> np.ndarray:
    """Evaluate ``H(j*2*pi*f)`` over *freqs* (Hz) at a design point."""
    syms = _ordered_symbols(expr)
    missing = [x.name for x in syms if x.name not in params]
    if missing:
        raise KeyError(f"no value supplied for {missing}")
    fn = _lambdify(expr, syms)
    s = 2j * np.pi * np.asarray(freqs, dtype=float)
    with np.errstate(all="ignore"):
        return np.asarray(fn(s, *[float(params[x.name]) for x in syms]), dtype=complex)


@dataclass(frozen=True)
class Metrics:
    """Small-signal metrics read off a transfer function."""

    gain_db: float
    gbw_hz: float
    pm_deg: float

    def as_dict(self) -> Dict[str, float]:
        return {"gain_db": self.gain_db, "gbw_hz": self.gbw_hz, "pm_deg": self.pm_deg}


def extract_metrics(
    expr: sp.Expr,
    params: Mapping[str, float],
    f_min: float = 1e-1,
    f_max: float = 1e10,
    n: int = 4001,
) -> Metrics:
    """DC gain, unity-gain frequency and phase margin, read numerically.

    Phase is unwrapped from DC, so a topology whose DC gain is positive (as
    these behavioral models are) starts at 0 deg and PM = 180 + arg H(j w_ugf).
    """
    freqs = np.logspace(math.log10(f_min), math.log10(f_max), n)
    H = frequency_response(expr, params, freqs)

    dc = complex(_dc_value(expr, params))
    gain_db = 20.0 * math.log10(abs(dc)) if abs(dc) > 0 else -math.inf

    mag = np.abs(H)
    phase = np.unwrap(np.angle(H))
    # Anchor the unwrapped phase at its DC value (0 or pi) so PM is absolute.
    phase = phase - np.angle(dc)

    ugf, pm = math.nan, math.nan
    below = np.where(mag < 1.0)[0]
    if below.size and below[0] > 0:
        i = below[0]
        # Interpolate the |H| = 1 crossing in log-log space.
        x0, x1 = math.log10(freqs[i - 1]), math.log10(freqs[i])
        y0, y1 = math.log10(mag[i - 1]), math.log10(mag[i])
        t = 0.0 if y1 == y0 else (0.0 - y0) / (y1 - y0)
        ugf = 10 ** (x0 + t * (x1 - x0))
        ph = phase[i - 1] + t * (phase[i] - phase[i - 1])
        pm = 180.0 + math.degrees(ph)
    return Metrics(gain_db=gain_db, gbw_hz=ugf, pm_deg=pm)


def _dc_value(expr: sp.Expr, params: Mapping[str, float]) -> complex:
    syms = _ordered_symbols(expr)
    sub = {x: float(params[x.name]) for x in syms}
    numeric = expr.subs(sub)
    try:
        return complex(sp.N(numeric.subs(_S, 0)))
    except (TypeError, ValueError, ZeroDivisionError):
        # Only fall back to the (much slower) limit if s=0 is indeterminate.
        return complex(sp.N(sp.limit(numeric, _S, 0)))


# --- comparison -------------------------------------------------------------


@dataclass(frozen=True)
class Comparison:
    """Exact vs simplified at one design point."""

    max_rel_error: float
    """Largest ``|H_simp - H_exact| / |H_exact|`` over the band, up to ~2x GBW."""
    rel_error_at_gbw: float
    exact: Metrics
    simplified: Metrics

    @property
    def gain_db_error(self) -> float:
        return abs(self.simplified.gain_db - self.exact.gain_db)

    @property
    def gbw_rel_error(self) -> float:
        if not math.isfinite(self.exact.gbw_hz) or self.exact.gbw_hz == 0:
            return math.nan
        return abs(self.simplified.gbw_hz - self.exact.gbw_hz) / self.exact.gbw_hz

    @property
    def pm_deg_error(self) -> float:
        return abs(self.simplified.pm_deg - self.exact.pm_deg)


def compare_at_point(
    exact: sp.Expr,
    simplified: sp.Expr,
    params: Mapping[str, float],
    f_min: float = 1e-1,
    f_max: float = 1e10,
    n: int = 2001,
) -> Comparison:
    """Compare a simplified transfer function against the exact one."""
    freqs = np.logspace(math.log10(f_min), math.log10(f_max), n)
    He = frequency_response(exact, params, freqs)
    Hs = frequency_response(simplified, params, freqs)

    with np.errstate(all="ignore"):
        rel = np.abs(Hs - He) / np.maximum(np.abs(He), 1e-300)
    rel = np.where(np.isfinite(rel), rel, np.nan)

    me = extract_metrics(exact, params, f_min, f_max, n)
    ms = extract_metrics(simplified, params, f_min, f_max, n)

    # Only the band that matters for the metrics: DC up to a couple of decades
    # past unity gain. Far above GBW both expressions are tiny and the relative
    # error there says nothing about PM or GBW.
    band = freqs <= (me.gbw_hz * 100 if math.isfinite(me.gbw_hz) else f_max)
    max_rel = float(np.nanmax(rel[band])) if band.any() else float("nan")

    at_gbw = float("nan")
    if math.isfinite(me.gbw_hz):
        at_gbw = float(rel[np.argmin(np.abs(freqs - me.gbw_hz))])

    return Comparison(max_rel, at_gbw, me, ms)


# --- sweeping ---------------------------------------------------------------


@dataclass
class SweepPoint:
    """One sampled design point, with everything needed to explain it."""

    params: Dict[str, float]
    comparison: Comparison
    violated: List[str] = field(default_factory=list)
    """ids of tracked decisions whose condition genuinely failed here."""
    unevaluable: List[str] = field(default_factory=list)
    """ids whose condition could not be evaluated at this point."""
    worst_slack: float = math.inf

    @property
    def diverged(self) -> bool:
        return self._diverged

    _diverged: bool = False


@dataclass
class SweepReport:
    """Result of a sweep, framed around what it was built to detect."""

    points: List[SweepPoint]
    tolerance: float
    design: str = ""

    @property
    def diverged(self) -> List[SweepPoint]:
        return [p for p in self.points if p.diverged]

    @property
    def unexplained(self) -> List[SweepPoint]:
        """Points where the approximation broke but no tracked condition did.

        Each of these is a validity condition the LLM did not state.
        """
        return [p for p in self.points if p.diverged and not p.violated]

    @property
    def explained(self) -> List[SweepPoint]:
        return [p for p in self.points if p.diverged and p.violated]

    @property
    def conservative(self) -> List[SweepPoint]:
        """Points where a condition fired but the approximation was actually fine.

        Not a bug — conditions are meant to have margin — but a large count means
        the conditions are costing the optimizer feasible design space.
        """
        return [p for p in self.points if not p.diverged and p.violated]

    @property
    def unevaluable(self) -> List[SweepPoint]:
        return [p for p in self.points if p.unevaluable]

    @property
    def ok(self) -> bool:
        """True when every divergence is accounted for by a tracked condition."""
        return not self.unexplained

    def summary(self) -> str:
        n = len(self.points)
        lines = [
            f"swept {n} design point(s), tolerance {self.tolerance:.1%} relative error",
            f"  diverged:    {len(self.diverged)}",
            f"  explained:   {len(self.explained)} (a tracked condition was violated there)",
            f"  UNEXPLAINED: {len(self.unexplained)} (missing validity condition)",
            f"  conservative:{len(self.conservative):4d} (condition fired but approximation held)",
        ]
        if self.unevaluable:
            ids = sorted({i for p in self.unevaluable for i in p.unevaluable})
            lines.append(
                f"  NOT EVALUABLE at {len(self.unevaluable)} point(s): {', '.join(ids)}"
                "  <- these conditions are not actually being checked"
            )
        if self.unexplained:
            worst = max(self.unexplained, key=lambda p: p.comparison.max_rel_error)
            lines.append("")
            lines.append("worst unexplained point:")
            for k, v in sorted(worst.params.items()):
                lines.append(f"    {k} = {v:.6g}")
            c = worst.comparison
            lines.append(f"    max rel error = {c.max_rel_error:.3g}")
            lines.append(f"    PM  exact {c.exact.pm_deg:.2f} deg vs simplified {c.simplified.pm_deg:.2f} deg")
            lines.append(f"    GBW exact {c.exact.gbw_hz:.4g} Hz vs simplified {c.simplified.gbw_hz:.4g} Hz")
        return "\n".join(lines)


def log_uniform_sampler(
    bounds: Mapping[str, Tuple[float, float]], n: int, seed: int = 0
) -> List[Dict[str, float]]:
    """Sample *n* points log-uniformly inside *bounds*.

    Log-uniform because these variables span decades; uniform sampling would put
    almost every sample in the top decade and never probe the corner where an
    approximation actually fails.
    """
    rng = np.random.default_rng(seed)
    keys = sorted(bounds)
    lo = np.array([math.log10(bounds[k][0]) for k in keys])
    hi = np.array([math.log10(bounds[k][1]) for k in keys])
    draws = 10 ** rng.uniform(lo, hi, size=(n, len(keys)))
    return [dict(zip(keys, row)) for row in draws]


def sweep(
    exact: sp.Expr,
    simplified: sp.Expr,
    points: Sequence[Mapping[str, float]],
    log: Optional[DecisionLog] = None,
    tolerance: float = 0.05,
    fixed: Optional[Mapping[str, float]] = None,
    design: str = "",
    extra_condition_values: Optional[Callable[[Mapping[str, float]], Dict[str, float]]] = None,
) -> SweepReport:
    """Compare simplified against exact across *points*, explaining each divergence.

    *extra_condition_values* supplies derived quantities that conditions may
    refer to but that are not design variables — pole locations, ``GBW`` and so
    on — computed from the exact transfer function at each point.
    """
    fixed = dict(fixed or {})
    results: List[SweepPoint] = []

    for raw in points:
        params = {**fixed, **dict(raw)}
        try:
            cmp = compare_at_point(exact, simplified, params)
        except (KeyError, ZeroDivisionError, ValueError):
            continue

        cond_point = dict(params)
        if extra_condition_values is not None:
            cond_point.update(extra_condition_values(params))

        violated: List[str] = []
        unevaluable: List[str] = []
        worst_slack = math.inf
        if log is not None:
            for d, res in log.check_all(cond_point):
                if not res.evaluable:
                    unevaluable.append(d.id)
                    continue
                if not res.satisfied:
                    violated.append(d.id)
                if res.slack == res.slack:  # not nan
                    worst_slack = min(worst_slack, res.slack)

        err = cmp.max_rel_error
        diverged = bool(err == err and err > tolerance)
        sp_ = SweepPoint(
            params=params, comparison=cmp, violated=violated,
            unevaluable=unevaluable, worst_slack=worst_slack,
        )
        sp_._diverged = diverged
        results.append(sp_)

    return SweepReport(points=results, tolerance=tolerance, design=design)
