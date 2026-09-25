"""GEKKO/IPOPT sizing, adapted from White-Op's released step-7 program.

Kept from theirs: the scaled variable set (uS / pF, so IPOPT sees numbers near
unity rather than 1e-32), the bounds, the FoM objective, and the multi-start
pattern. Changed: the metric formulas and the extra constraints are no longer
hardcoded -- they come from the LLM's proposal and from whichever predicates the
loop has promoted so far.

Predicates enter as `lhs >= margin*rhs`. The signed residual is divided by a
positive constant evaluated at each initial point, so IPOPT sees a residual
near unity even when both sides are around 1e-32. This preserves the written
inequality even for predicates with negative right-hand sides.
"""

from __future__ import annotations

import io
import math
from contextlib import redirect_stdout
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np
import sympy as sp

from predicate import SOLVER_TOL, Predicate

__all__ = ["Spec", "BOUNDS", "SolveResult", "solve"]

# White-Op's variable ranges, unchanged. Do not tune these to make a test pass.
BOUNDS: Dict[str, Tuple[float, float]] = {
    "G_1": (10e-6, 1000e-6),
    "G_2": (10e-6, 1000e-6),
    "G_f": (10e-6, 1000e-6),
    "A_1": (40.0, 80.0),
    "A_2": (40.0, 80.0),
    "A_f": (40.0, 80.0),
    "C_m": (0.01e-12, 10e-12),
}

_ORDER = ["G_1", "G_2", "G_f", "A_1", "A_2", "A_f", "C_m"]

# Variable kinds are read off the name, which is the convention every
# tcasi2000 netlist follows: G_* transconductances, A_* stage gains, C_m*
# compensation capacitors. This is what lets the same solver drive a 3-stage
# topology without a second hardcoded variable list.
_KINDS = {
    "G": dict(lo=10.0, hi=1000.0, si=1e-6),      # microsiemens
    "A": dict(lo=40.0, hi=80.0, si=1.0),         # unitless
    "C": dict(lo=0.01, hi=10.0, si=1e-12),       # picofarads
    "R": dict(lo=0.1, hi=1000.0, si=1e3),        # kilohms (nulling resistors)
}


def kind_of(name: str) -> str:
    k = name[0].upper()
    if k not in _KINDS:
        raise ValueError(f"no bound convention for design variable {name!r}")
    return k


def bounds_for(variables: Sequence[str]) -> Dict[str, Tuple[float, float]]:
    """SI bounds for an arbitrary design-variable set, by naming convention."""
    out = {}
    for n in variables:
        k = _KINDS[kind_of(n)]
        out[n] = (k["lo"] * k["si"], k["hi"] * k["si"])
    return out


@dataclass
class Spec:
    gain_db_min: float = 60.0
    gbw_hz_min: float = 0.5e6
    pm_deg_min: float = 45.0
    pm_deg_max: float = 90.0
    power_uw_max: float = 250.0
    c_l: float = 10e-12
    r_l: float = 10e6

    def as_dict(self) -> Dict[str, str]:
        return {
            "Gain": f"> {self.gain_db_min:g} dB",
            "GBW": f"> {self.gbw_hz_min/1e6:g} MHz",
            "PM": f"in [{self.pm_deg_min:g}, {self.pm_deg_max:g}] deg",
            "Power": f"< {self.power_uw_max:g} uW",
            "C_L": f"{self.c_l*1e12:g} pF",
            "R_L": f"{self.r_l/1e6:g} MOhm",
        }


@dataclass
class SolveResult:
    status: str                      # 'ok' | 'infeasible' | 'solver_failed'
    params: Optional[Dict[str, float]] = None
    metrics: Dict[str, float] = field(default_factory=dict)
    fom: float = float("nan")
    n_starts: int = 0
    n_success: int = 0
    messages: List[str] = field(default_factory=list)
    spread: Dict[str, float] = field(default_factory=dict)
    """Spread of the successful starts' objective, to spot local minima."""

    @property
    def converged(self) -> bool:
        return self.status == "ok" and self.params is not None

    @property
    def likely_local_minimum(self) -> bool:
        """Successful starts disagreeing widely means the landscape is multimodal."""
        if self.n_success < 2 or not self.spread:
            return False
        lo, hi = self.spread.get("fom_min", 0.0), self.spread.get("fom_max", 0.0)
        return hi > 0 and (hi - lo) / hi > 0.20


def _to_gekko(expr: sp.Expr, m, gvars: Dict[str, object], consts: Dict[str, float]):
    """Turn a SymPy expression into a GEKKO expression over the model's variables."""
    e = expr.subs({sp.Symbol(k): v for k, v in consts.items()})
    names = [n for n in gvars if sp.Symbol(n) in e.free_symbols]
    if not names:
        return float(sp.N(e))
    fn = sp.lambdify(
        [sp.Symbol(n) for n in names],
        e,
        modules=[_gekko_funcs(m), "numpy"],
    )
    return fn(*[gvars[n] for n in names])


def _gekko_funcs(m) -> dict:
    """SymPy function names mapped onto GEKKO's operators.

    GEKKO has no two-argument arctangent. The half-angle identity preserves
    the quadrant for every point off the negative x-axis (y=0, x<0). The phase
    expressions in this circuit have positive y; in particular their x can be
    negative, so atan(y/x) would be wrong by pi.
    """
    funcs = {
        "log": m.log, "log10": m.log10, "exp": m.exp, "sqrt": m.sqrt,
        "sin": m.sin, "cos": m.cos, "tan": m.tan,
        "asin": m.asin, "acos": m.acos, "atan": m.atan,
        "sinh": m.sinh, "cosh": m.cosh, "tanh": m.tanh,
        "erf": m.erf,
        "atan2": lambda y, x: 2 * m.atan(y / (m.sqrt(x * x + y * y) + x)),
        "arctan2": lambda y, x: 2 * m.atan(y / (m.sqrt(x * x + y * y) + x)),
        "arctan": m.atan, "arcsin": m.asin, "arccos": m.acos,
    }
    # NOT m.abs3/m.abs2: those introduce binary or complementarity variables and
    # need APOPT, while this model is solved with IPOPT -- the result is every
    # start failing and the loop reporting a spurious "infeasible". Every design
    # variable here is positive by its bounds, so a smooth sqrt(x^2) is both
    # correct and differentiable across the feasible region.
    funcs["Abs"] = lambda x: m.sqrt(x * x)
    return {k: v for k, v in funcs.items() if v is not None}


class SolverFailure(Exception):
    """The solver did not find a solution. Distinct from a bug in model building."""


def _val(x) -> float:
    """Read a scalar out of a GEKKO variable/intermediate/expression."""
    v = getattr(x, "value", x)
    v = getattr(v, "value", v)          # GEKKO wraps values in a helper object
    arr = np.atleast_1d(np.asarray(v, dtype=float))
    return float(arr[-1])


def _one_start(metrics, promoted, spec, consts, seed, variables=None, initial=None):
    from gekko import GEKKO

    variables = list(variables or _ORDER)
    rng = np.random.default_rng(seed)
    m = GEKKO(remote=False)
    m.options.SOLVER = 3          # IPOPT
    m.options.MAX_ITER = 500

    def _log_uniform(lo, hi):
        return float(np.exp(rng.uniform(math.log(lo), math.log(hi))))

    # Scaled decision variables, following White-Op's uS / pF scaling so IPOPT
    # sees numbers near unity rather than 1e-32. Built from the variable list so
    # the same solver drives a 2-stage or a 3-stage topology.
    raw, gvars, initial_si = {}, {}, {}
    for name in variables:
        k = _KINDS[kind_of(name)]
        init = (float(initial[name]) / k["si"] if initial is not None
                else float(rng.uniform(k["lo"], k["hi"])) if kind_of(name) == "A"
                else _log_uniform(k["lo"], k["hi"]))
        v = m.Var(init, lb=k["lo"], ub=k["hi"], name=name.replace("_", ""))
        raw[name] = v
        gvars[name] = v if k["si"] == 1.0 else m.Intermediate(v * k["si"])
        initial_si[name] = init * k["si"]

    gain = m.Intermediate(_to_gekko(metrics["Gain_dB"], m, gvars, consts))
    gbw = m.Intermediate(_to_gekko(metrics["GBW_Hz"], m, gvars, consts))
    pm = m.Intermediate(_to_gekko(metrics["PM_deg"], m, gvars, consts))
    power = m.Intermediate(_to_gekko(metrics["Power_uW"], m, gvars, consts))

    m.Equation(gain >= spec.gain_db_min)
    m.Equation(gbw >= spec.gbw_hz_min)
    m.Equation(pm >= spec.pm_deg_min)
    m.Equation(pm <= spec.pm_deg_max)
    m.Equation(power <= spec.power_uw_max)

    # Promoted predicates, as hard inequalities at the margin currently ENFORCED
    # rather than the one the model asked for (see Predicate). This removes the
    # region where the approximation breaks from the feasible set outright --
    # the optimizer is not warned or penalised, it simply cannot go there.
    #
    # A fixed positive scale preserves the signed inequality exactly, including
    # the case where the model gives a negative right-hand side.
    for p in promoted:
        lhs = _to_gekko(p.lhs, m, gvars, consts)
        rhs = _to_gekko(p.rhs, m, gvars, consts)
        margin = p.enforced_margin if p.enforced_margin is not None else p.margin
        substitutions = {sp.Symbol(k): v for k, v in
                         {**consts, **initial_si}.items()}
        lhs0 = float(sp.N(p.lhs.subs(substitutions)))
        rhs0 = float(sp.N(p.rhs.subs(substitutions)))
        scale = max(abs(lhs0), abs(margin * rhs0), 1e-300)
        if not math.isfinite(scale):
            raise ValueError(f"non-finite initial constraint scale for {p.id}")
        m.Equation((lhs - margin * rhs) / scale >= 0)

    fom = m.Intermediate(
        (gbw / 1e6) * (spec.c_l * 1e12) / (power / 1000.0)
    )
    m.Maximize(fom)

    # Solver failures are numerical search failures, not infeasibility proofs.
    # Errors from building or reading the model are bugs and propagate.
    buf = io.StringIO()
    try:
        with redirect_stdout(buf):
            m.solve(disp=False)
    except Exception as exc:
        raise SolverFailure(str(exc).strip()[:200]) from exc

    params = {n: _val(raw[n]) * _KINDS[kind_of(n)]["si"] for n in variables}
    vals = {
        "Gain_dB": _val(gain),
        "GBW_Hz": _val(gbw),
        "PM_deg": _val(pm),
        "Power_uW": _val(power),
    }
    # An optimizer result is only trustworthy if its translated expressions
    # agree with the submitted SymPy formulas at the returned design.
    substitutions = {sp.Symbol(k): v for k, v in {**consts, **params}.items()}
    independently_evaluated = {}
    for key, expression in metrics.items():
        expected = float(sp.N(expression.subs(substitutions)))
        independently_evaluated[key] = expected
        if not math.isfinite(expected) or not math.isclose(
            vals[key], expected, rel_tol=1e-4, abs_tol=1e-3
        ):
            raise SolverFailure(
                f"translated {key}={vals[key]:.6g} disagrees with "
                f"submitted formula={expected:.6g}"
            )
    for key, lower, upper in (
        ("Gain_dB", spec.gain_db_min, None),
        ("GBW_Hz", spec.gbw_hz_min, None),
        ("PM_deg", spec.pm_deg_min, spec.pm_deg_max),
        ("Power_uW", None, spec.power_uw_max),
    ):
        value = independently_evaluated[key]
        if ((lower is not None and value < lower and
             not math.isclose(value, lower, rel_tol=1e-9, abs_tol=1e-9)) or
            (upper is not None and value > upper and
             not math.isclose(value, upper, rel_tol=1e-9, abs_tol=1e-9))):
            raise SolverFailure(f"returned design violates submitted {key} spec")
    for p in promoted:
        lhs_value = float(sp.N(p.lhs.subs(substitutions)))
        rhs_value = float(sp.N(p.rhs.subs(substitutions)))
        margin = p.enforced_margin if p.enforced_margin is not None else p.margin
        target = margin * rhs_value
        slack = SOLVER_TOL * max(abs(lhs_value), abs(target))
        if (not math.isfinite(lhs_value) or not math.isfinite(target) or
                lhs_value < target - slack):
            raise SolverFailure(f"returned design violates promoted predicate {p.id}")
    return params, vals, _val(fom)


def _constant_spec_violation(metrics, spec, constants) -> Optional[str]:
    """Prove infeasibility only when a constant submitted metric misses a spec."""
    limits = {
        "Gain_dB": (spec.gain_db_min, None),
        "GBW_Hz": (spec.gbw_hz_min, None),
        "PM_deg": (spec.pm_deg_min, spec.pm_deg_max),
        "Power_uW": (None, spec.power_uw_max),
    }
    substitutions = {sp.Symbol(k): v for k, v in constants.items()}
    for name, (lower, upper) in limits.items():
        expr = metrics[name].subs(substitutions)
        if expr.free_symbols:
            continue
        value = float(sp.N(expr))
        if (not math.isfinite(value) or
                (lower is not None and value < lower) or
                (upper is not None and value > upper)):
            return f"constant {name}={value:.6g} violates its specification"
    return None


def solve(
    metrics: Dict[str, sp.Expr],
    promoted: Sequence[Predicate],
    spec: Spec,
    constants: Dict[str, float],
    n_starts: int = 12,
    seed: int = 0,
    variables: Optional[Sequence[str]] = None,
    warm_starts: Optional[Sequence[Dict[str, float]]] = None,
) -> SolveResult:
    """Multi-start solve. No convergence alone is not proof of infeasibility."""
    violation = _constant_spec_violation(metrics, spec, constants)
    if violation:
        return SolveResult(status="infeasible", n_starts=n_starts,
                           messages=[violation])
    best = None
    messages: List[str] = []
    foms: List[float] = []

    # Keep random exploration while using independently verified selectable
    # designs as witnesses and initial guesses for up to half the starts.
    witnesses = list(warm_starts or [])
    n_warm = min(len(witnesses), (n_starts + 1) // 2)
    chosen = np.linspace(0, len(witnesses) - 1, n_warm, dtype=int) if n_warm else []
    for k in range(n_starts):
        try:
            params, vals, fom = _one_start(metrics, promoted, spec, constants,
                                           seed + k, variables,
                                           witnesses[chosen[k]] if k < n_warm else None)
        except SolverFailure as exc:
            messages.append(f"start {k}: solver found no solution: {exc}")
            continue
        if not math.isfinite(fom):
            messages.append(f"start {k}: non-finite objective")
            continue
        foms.append(fom)
        if best is None or fom > best[2]:
            best = (params, vals, fom)

    if best is None:
        return SolveResult(
            status="solver_failed", n_starts=n_starts, n_success=0, messages=messages
        )

    params, vals, fom = best
    return SolveResult(
        status="ok",
        params=params,
        metrics=vals,
        fom=fom,
        n_starts=n_starts,
        n_success=len(foms),
        messages=messages,
        spread={"fom_min": min(foms), "fom_max": max(foms)},
    )
