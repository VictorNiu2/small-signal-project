"""GEKKO/IPOPT sizing, adapted from White-Op's released step-7 program.

Kept from theirs: the scaled variable set (uS / pF, so IPOPT sees numbers near
unity rather than 1e-32), the bounds, the FoM objective, and the multi-start
pattern. Changed: the metric formulas and the extra constraints are no longer
hardcoded -- they come from the LLM's proposal and from whichever predicates the
loop has promoted so far.

Predicates enter as `lhs >= margin*rhs`, evaluated at the native magnitude of
each side.

KNOWN LIMITATION, not yet addressed. Earlier revisions of this docstring claimed
a scale-free ratio form, `lhs/rhs >= margin`. That was never implemented -- see
the `m.Equation` call below. The two are algebraically equivalent for positive
`rhs` but not numerically: the product form hands IPOPT both sides at whatever
magnitude they naturally have, and a condition like
`(G_2*C_m)**2 >= 4*g_o1*g_o2*C_L*(C_m+C_prs1)` sits around 1e-32 on both sides.

Results obtained so far are unaffected in the sense that solves converged and
the enforced guards demonstrably worked (0% against 100% undetected spec
violations). But some runs that were reported as `infeasible`, and attributed to
over-constraint, may in part be conditioning: a constraint at 1e-32 is exactly
what makes IPOPT report no solution. Switching to the ratio form and re-running
would separate the two explanations.
"""

from __future__ import annotations

import io
import math
from contextlib import redirect_stdout
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np
import sympy as sp

from predicate import Predicate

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
    status: str                      # 'ok' | 'infeasible' | 'error'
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

    A live model writes whatever maths it likes, and anything missing here
    surfaces as an opaque AttributeError from deep inside lambdify. ``atan2``
    is the one that actually came up: GEKKO has no two-argument arctangent, so
    it is expressed as ``atan(y/x)``, which is correct for ``x > 0``. Every
    ``atan2`` seen so far has had a positive second argument (a frequency
    ratio); a negative one would be off by pi.
    """
    funcs = {
        "log": m.log, "log10": m.log10, "exp": m.exp, "sqrt": m.sqrt,
        "sin": m.sin, "cos": m.cos, "tan": m.tan,
        "asin": m.asin, "acos": m.acos, "atan": m.atan,
        "sinh": m.sinh, "cosh": m.cosh, "tanh": m.tanh,
        "erf": m.erf,
        "atan2": lambda y, x: m.atan(y / x),
        "arctan2": lambda y, x: m.atan(y / x),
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


def _one_start(metrics, promoted, spec, consts, seed, variables=None):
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
    raw, gvars = {}, {}
    for name in variables:
        k = _KINDS[kind_of(name)]
        init = (float(rng.uniform(k["lo"], k["hi"])) if kind_of(name) == "A"
                else _log_uniform(k["lo"], k["hi"]))
        v = m.Var(init, lb=k["lo"], ub=k["hi"], name=name.replace("_", ""))
        raw[name] = v
        gvars[name] = v if k["si"] == 1.0 else m.Intermediate(v * k["si"])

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
    # Product form, at each side's native magnitude. See the module docstring
    # for why a ratio form would condition better and why that is still open.
    for p in promoted:
        lhs = _to_gekko(p.lhs, m, gvars, consts)
        rhs = _to_gekko(p.rhs, m, gvars, consts)
        margin = p.enforced_margin if p.enforced_margin is not None else p.margin
        m.Equation(lhs >= margin * rhs)

    fom = m.Intermediate(
        (gbw / 1e6) * (spec.c_l * 1e12) / (power / 1000.0)
    )
    m.Maximize(fom)

    # Only failures raised by the solver itself count as infeasibility. Errors
    # from building or reading the model are bugs and must not be reported as a
    # design conclusion, so they propagate.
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
    return params, vals, _val(fom)


def solve(
    metrics: Dict[str, sp.Expr],
    promoted: Sequence[Predicate],
    spec: Spec,
    constants: Dict[str, float],
    n_starts: int = 12,
    seed: int = 0,
    variables: Optional[Sequence[str]] = None,
) -> SolveResult:
    """Multi-start solve. Returns the best feasible design found."""
    best = None
    messages: List[str] = []
    foms: List[float] = []

    for k in range(n_starts):
        try:
            params, vals, fom = _one_start(metrics, promoted, spec, constants,
                                           seed + k, variables)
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
            status="infeasible", n_starts=n_starts, n_success=0, messages=messages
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
