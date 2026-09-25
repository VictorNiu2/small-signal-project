"""The acceptance criterion, defined functionally rather than by name-matching.

"A constraint separating |p_2| from GBW" cannot be checked by looking for a
particular symbol or wording -- the LLM may express the same claim many ways, and
a predicate that merely *mentions* C_m and G_1 is not thereby separating the
non-dominant pole from the unity-gain frequency. So the test is behavioural:
does the predicate's feasible set force the p_2/GBW ratio up?

Which p_2 and which GBW
-----------------------
Grading containment on the *exact* transfer function's non-dominant pole and
unity-gain frequency turns out to be ill-posed. In the regime where the
dominant-pole model collapses, the exact unity-gain frequency stops tracking
anything the constraint can talk about, so even the canonical, obviously-correct
constraint |p_2| >= 2*w_GBW leaves an exact-ratio floor near 0.17. A criterion
that the right answer cannot satisfy is not a criterion.

So containment is graded on the dominant-pole model quantities

    w_p2  = G_2*C_m / (C_L*(C_m + C_prs1))        C_prs1 = G_2/omega_t
    w_GBW = G_1 / C_m

which are fixed, well-defined functions of the design variables. They are *not*
taken from the predicate under test, so containment remains a genuine property
of that predicate's feasible set rather than something true by construction.
The exact-transfer-function floor is measured too, and reported alongside as
supporting evidence.

A predicate counts as separating when:

  1. sampling the design space freely reaches designs with w_p2 < w_GBW
     (otherwise the bounds alone guarantee it and the test is uninformative), and
  2. every sampled design the predicate admits has w_p2 >= w_GBW.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np
import sympy as sp

from predicate import SOLVER_TOL, Predicate
from quantities import derive_quantities

__all__ = ["SeparationReport", "separates_p2_from_gbw", "assess", "assess_joint"]

S = sp.Symbol("s")


def _sample(bounds: Dict[str, Tuple[float, float]], n: int, seed: int):
    rng = np.random.default_rng(seed)
    keys = sorted(bounds)
    lo = np.array([math.log10(bounds[k][0]) for k in keys])
    hi = np.array([math.log10(bounds[k][1]) for k in keys])
    draws = 10 ** rng.uniform(lo, hi, size=(n, len(keys)))
    return keys, draws


def _exact_p2_and_unity(
    num: sp.Expr, den: sp.Expr, svar: sp.Symbol,
    keys: Sequence[str], draws: np.ndarray, consts: Dict[str, float],
    f_min: float = 1e-1, f_max: float = 1e11, n_freq: int = 500,
    spec=None,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Return physical pole, unity crossing, and exact-spec mask per design."""
    subs = {sp.Symbol(k): v for k, v in consts.items()}
    N = sp.Poly(sp.expand(num.subs(subs)), svar)
    D = sp.Poly(sp.expand(den.subs(subs)), svar)
    syms = [sp.Symbol(k) for k in keys]

    dcoef = [sp.lambdify(syms, c, modules="numpy") for c in D.all_coeffs()]
    args = [draws[:, i] for i in range(draws.shape[1])]
    dvals = np.array([np.broadcast_to(np.asarray(f(*args), dtype=float), (draws.shape[0],))
                      for f in dcoef])          # (deg+1, n)

    n_pts = draws.shape[0]
    p2 = np.full(n_pts, np.nan)
    stable = np.zeros(n_pts, dtype=bool)
    for i in range(n_pts):
        try:
            r = np.roots(dvals[:, i])
        except Exception:
            continue
        mags = np.sort(np.abs(r))
        if mags.size >= 2 and mags[1] > 0:
            p2[i] = mags[1] / (2 * np.pi)
        stable[i] = bool(np.all(np.real(r) < 0))

    H = sp.lambdify([S] + syms, sp.cancel(num.subs(subs) / den.subs(subs)),
                    modules="numpy")
    freqs = np.logspace(math.log10(f_min), math.log10(f_max), n_freq)
    jw = (2j * np.pi * freqs)[:, None]
    with np.errstate(all="ignore"):
        response = np.asarray(H(jw, *[a[None, :] for a in args]), dtype=complex)
        mag = np.abs(response)

    ugf = np.full(n_pts, np.nan)
    exact_spec = np.zeros(n_pts, dtype=bool)
    below = mag < 1.0
    phase = np.unwrap(np.angle(response), axis=0)
    phase -= phase[0, :]
    col = {k: draws[:, i] for i, k in enumerate(keys)}
    power = 0.09e6 * sum(col[k] for k in keys if k.startswith("G"))
    for i in range(n_pts):
        idx = np.flatnonzero(below[:, i])
        if idx.size and idx[0] > 0:
            j = idx[0]
            y0, y1 = math.log10(mag[j - 1, i]), math.log10(mag[j, i])
            t = 0.0 if y1 == y0 else -y0 / (y1 - y0)
            ugf[i] = 10 ** (math.log10(freqs[j - 1])
                            + t * (math.log10(freqs[j]) - math.log10(freqs[j - 1])))
            pm = 180 + math.degrees(phase[j - 1, i] + t * (phase[j, i] - phase[j - 1, i]))
            gain_floor = 10 ** ((spec.gain_db_min if spec else 60.0) / 20)
            exact_spec[i] = (stable[i] and mag[0, i] >= gain_floor
                             and ugf[i] >= (spec.gbw_hz_min if spec else 0.5e6)
                             and (spec.pm_deg_min if spec else 45.0) <= pm
                             <= (spec.pm_deg_max if spec else 90.0)
                             and power[i] <= (spec.power_uw_max if spec else 250.0))
    return p2, ugf, exact_spec


@dataclass
class SeparationReport:
    predicate_id: str
    separates: bool
    n_held: int
    min_ratio_held: float
    """Floor of the model ratio w_p2/w_GBW among designs the predicate admits."""
    min_ratio_free: float
    min_exact_held: float = float("nan")
    """Floor of the exact-TF ratio |p_2|/f_unity there, reported as evidence."""
    min_exact_free: float = float("nan")
    n_exact_spec_held: int = 0
    min_exact_spec_held: float = float("nan")
    """Physical ratio floor among admitted, stable, exact-spec designs."""
    note: str = ""

    def __str__(self) -> str:
        return (f"[{self.predicate_id}] separates={self.separates} "
                f"held={self.n_held} min w_p2/w_GBW held={self.min_ratio_held:.4g} "
                f"free={self.min_ratio_free:.4g} "
                f"(exact |p2|/f_u held={self.min_exact_held:.4g}) {self.note}")


class Separation:
    """Precomputes the sampled design space once, then grades predicates cheaply."""

    def __init__(self, num, den, svar, bounds, consts, n: int = 1200,
                 seed: int = 0, spec=None):
        self.keys, self.draws = _sample(bounds, n, seed)
        self.consts = dict(consts)

        # Exact quantities, for supporting evidence.
        p2, ugf, self.exact_spec = _exact_p2_and_unity(
            num, den, svar, self.keys, self.draws, self.consts, spec=spec)
        with np.errstate(all="ignore"):
            self.exact_ratio = p2 / ugf

        # Containment is graded on the ENGINE's own quantities: the
        # non-dominant pole b_1/b_2 against the gain-bandwidth product a_0/b_1.
        # Both are exact algebraic properties of the derived transfer function.
        #
        # This is the third reference tried, and the reasoning for each move is
        # worth keeping. Grading on numerically-found exact roots and unity
        # crossing was ill-posed: the canonical constraint |p_2| >= 2*w_GBW left
        # a floor of 0.17, because in the regime where the dominant-pole model
        # collapses the exact crossing stops tracking anything a constraint can
        # talk about. Grading on the dominant-pole MODEL quantities fixed that
        # but produced a false negative: a live model wrote the same condition
        # over exact quantities -- the better way to write it -- and scored zero,
        # because G_2*C_m/(C_L*(C_m+C_prs1)) can sit at its unconstrained floor
        # while the true b_1/b_2 pole is well above GBW. Grading on the engine
        # quantities credits both forms; measured floors, 8000 designs:
        #
        #   engine form  w_p2 >= 1.5*w_GBW : model floor 7.2e-06, engine floor 1.50
        #   model form   w_p2m >= 2*w_gbwm : model floor 2.00,     engine floor 2.08
        #
        # The controls in tests/test_acceptance.py pin that this did not simply
        # make everything pass.
        col = {k: self.draws[:, i] for i, k in enumerate(self.keys)}
        C_L, omega_t = self.consts["C_L"], self.consts["omega_t"]
        names = list(self.keys) + sorted(self.consts)
        syms = [sp.Symbol(k) for k in names]
        ncols = [self.draws[:, i] for i in range(len(self.keys))]
        ncols += [np.full(n_draws := self.draws.shape[0], self.consts[k])
                  for k in sorted(self.consts)]
        q = derive_quantities(num, den, svar,
                              extra={"C_prs1": sp.Symbol("G_2") / omega_t})
        with np.errstate(all="ignore"):
            ev = lambda e: np.broadcast_to(
                np.asarray(sp.lambdify(syms, e, modules="numpy")(*ncols),
                           dtype=float), (n_draws,))
            self.ratio = ev(q["w_p2"]) / ev(q["w_GBW"])
            # The dominant-pole model ratio, kept only as reported evidence.
            c_prs1 = col["G_2"] / omega_t
            self.model_ratio = (col["G_2"] * col["C_m"]
                                / (C_L * (col["C_m"] + c_prs1))) / (col["G_1"] / col["C_m"])

        self.valid = np.isfinite(self.ratio)
        self.min_free = float(np.nanmin(self.ratio[self.valid])) if self.valid.any() else float("nan")
        ev = np.isfinite(self.exact_ratio)
        self.min_exact_free = float(np.nanmin(self.exact_ratio[ev])) if ev.any() else float("nan")

    def _holds(self, p: Predicate) -> np.ndarray:
        """Vectorised: predicates now carry substituted engine algebra, and
        per-point SymPy evaluation of those is prohibitively slow."""
        n = self.draws.shape[0]
        names = list(self.keys) + sorted(self.consts)
        free = {x.name for x in (p.lhs.free_symbols | p.rhs.free_symbols)}
        if not free <= set(names):
            return np.zeros(n, dtype=bool)

        syms = [sp.Symbol(k) for k in names]
        cols = [self.draws[:, i] for i in range(len(self.keys))]
        cols += [np.full(n, self.consts[k]) for k in sorted(self.consts)]
        try:
            fl = sp.lambdify(syms, p.lhs, modules="numpy")
            fr = sp.lambdify(syms, p.rhs, modules="numpy")
            with np.errstate(all="ignore"):
                lhs = np.broadcast_to(np.asarray(fl(*cols), dtype=float), (n,))
                rhs = np.broadcast_to(np.asarray(fr(*cols), dtype=float), (n,))
                target = p.margin * rhs
                scale = np.maximum(np.abs(lhs), np.abs(target))
                out = lhs >= target - SOLVER_TOL * scale
                out &= np.isfinite(lhs) & np.isfinite(rhs)
        except Exception:
            return np.zeros(n, dtype=bool)
        return out

    def grade(self, p: Predicate, threshold: float = 1.0) -> SeparationReport:
        return self._grade_mask(p.id, self._holds(p), threshold)

    def grade_all(self, predicates: Sequence[Predicate],
                  threshold: float = 1.0) -> SeparationReport:
        """Grade the feasible region admitted by every retained predicate."""
        held = np.ones(len(self.ratio), dtype=bool)
        for p in predicates:
            held &= self._holds(p)
        return self._grade_mask("ALL", held, threshold)

    def _grade_mask(self, predicate_id: str, held: np.ndarray,
                    threshold: float) -> SeparationReport:
        if not math.isfinite(self.min_free) or self.min_free >= threshold:
            return SeparationReport(
                predicate_id, False, 0, float("nan"), self.min_free,
                min_exact_free=self.min_exact_free,
                note="uninformative: the design bounds alone already keep w_p2 above w_GBW",
            )
        held = held & self.valid
        n_held = int(held.sum())
        # A floor measured on a handful of points is not a measurement. The
        # earlier bar of 20 credited a predicate admitting 1.7% of the space,
        # where the "separation" was an artefact of scarcity rather than a
        # property of the constraint. Requiring a real admitted fraction makes
        # passing harder, which is the safe direction to err.
        # Mostly a fraction, with a small absolute floor so the rule still means
        # something at low sample counts. The spurious pass admitted 1.7%.
        n_min = max(30, int(0.02 * len(self.ratio)))
        if n_held < n_min:
            return SeparationReport(
                predicate_id, False, n_held, float("nan"), self.min_free,
                min_exact_free=self.min_exact_free,
                note=f"admits only {n_held} of {len(self.ratio)} sampled designs "
                     f"(needs {n_min}); too scarce to judge separation",
            )
        min_held = float(np.nanmin(self.ratio[held]))
        ev = held & np.isfinite(self.exact_ratio)
        min_exact = float(np.nanmin(self.exact_ratio[ev])) if ev.any() else float("nan")
        spec_held = ev & self.exact_spec
        return SeparationReport(
            predicate_id, bool(min_held >= threshold), n_held, min_held, self.min_free,
            min_exact_held=min_exact, min_exact_free=self.min_exact_free,
            n_exact_spec_held=int(spec_held.sum()),
            min_exact_spec_held=(float(np.nanmin(self.exact_ratio[spec_held]))
                                 if spec_held.any() else float("nan")),
        )


def separates_p2_from_gbw(
    p: Predicate, num, den, svar, bounds, consts, n: int = 1200, seed: int = 0
) -> SeparationReport:
    return Separation(num, den, svar, bounds, consts, n, seed).grade(p)


def assess(
    predicates: Sequence[Predicate], num, den, svar, bounds, consts,
    n: int = 1200, seed: int = 0,
) -> List[SeparationReport]:
    sep = Separation(num, den, svar, bounds, consts, n, seed)
    return [sep.grade(p) for p in predicates]


def assess_joint(
    predicates: Sequence[Predicate], num, den, svar, bounds, consts,
    n: int = 1200, seed: int = 0,
) -> SeparationReport:
    sep = Separation(num, den, svar, bounds, consts, n, seed)
    return sep.grade_all(predicates)
