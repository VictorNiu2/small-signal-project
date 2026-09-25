"""The approximation-tracking design loop.

    derive exact TF  ->  LLM proposes simplification + predicates + metrics
                     ->  VERIFY simplified against exact (step 3, load-bearing)
                     ->  GEKKO solve
                     ->  check predicates at the solution
                     ->  promote one violated predicate, re-solve
                     ->  if predicates all hold but the EXACT transfer function
                         still misses spec, send the ledger back to the LLM

Specs are always judged against the exact transfer function, never against the
LLM's own approximate metric formulas. Judging an approximation by its own
formulas is precisely how White-Op reported 377 MHz for an 8.5 MHz design.
"""

from __future__ import annotations

import copy
import json
import math
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import numpy as np
import sympy as sp
from scipy.optimize import brentq

from acceptance import Separation
from derive import raw_tf
from paths import netlist as netlist_path
from predicate import Ledger, Predicate
from program import BOUNDS, Spec, SolveResult, solve
from proposer import CONSTANTS, DESIGN_VARS, NeedsLLM, Proposal, ProposalError, Proposer
from quantities import derive_quantities
from verify_simp import (VerificationResult, admitted_fractions, formula_error,
                         verify_simplification)

__all__ = ["LoopResult", "run_loop", "exact_metrics"]

S = sp.Symbol("s")
MAX_ITERATIONS = 5


# --- exact evaluation -------------------------------------------------------

def exact_metrics(exact: sp.Expr, params: Dict[str, float],
                  f_min: float = 1e-1, f_max: float = 1e10,
                  n: int = 6001) -> Dict[str, float]:
    """Gain / GBW / PM read from the exact transfer function, numerically."""
    names = sorted({x.name for x in exact.free_symbols if x.name != "s"})
    fn = sp.lambdify([S] + [sp.Symbol(n_) for n_ in names], exact, modules="numpy")
    args = [float(params[n_]) for n_ in names]

    freqs = np.logspace(math.log10(f_min), math.log10(f_max), n)
    with np.errstate(all="ignore"):
        H = np.asarray(fn(2j * np.pi * freqs, *args), dtype=complex)
        dc = complex(fn(0.0, *args))

    mag = np.abs(H)
    phase = np.unwrap(np.angle(H)) - np.angle(dc)
    gain_db = 20 * math.log10(abs(dc)) if abs(dc) > 0 else -math.inf

    gbw, pm = float("nan"), float("nan")
    below = np.where(mag < 1.0)[0]
    if below.size and below[0] > 0:
        i = below[0]
        x0, x1 = math.log10(freqs[i - 1]), math.log10(freqs[i])

        def log_magnitude(log_frequency: float) -> float:
            h = complex(fn(2j * np.pi * 10 ** log_frequency, *args))
            return math.log(max(abs(h), 1e-300))

        try:
            crossing = brentq(log_magnitude, x0, x1, xtol=1e-12)
            gbw = 10 ** crossing
            h_cross = complex(fn(2j * np.pi * gbw, *args))
            raw_phase = np.angle(h_cross) - np.angle(dc)
            # Match the root's principal phase to the unwrapped branch used by
            # the sampled response. Interpolating PM itself can be inaccurate
            # near a sharp second-pole transition.
            phase_cross = raw_phase + 2 * np.pi * round(
                (phase[i - 1] - raw_phase) / (2 * np.pi))
            pm = 180.0 + math.degrees(phase_cross)
        except (ValueError, RuntimeError, OverflowError, ZeroDivisionError):
            pass

    # Power sums every transconductance in the topology, not MZC's three.
    g_sum = sum(v for k, v in params.items() if k.startswith("G"))
    return {"Gain_dB": gain_db, "GBW_Hz": gbw, "PM_deg": pm,
            "Power_uW": 0.09 * g_sum * 1e6}


def specs_met(m: Dict[str, float], spec: Spec) -> Tuple[bool, List[str]]:
    # GEKKO commonly returns a value a few ulps below an active spec boundary.
    # Treat only floating-point equality as equality; a measurable miss still
    # fails the exact-response check.
    def at_least(value: float, bound: float) -> bool:
        return value >= bound or math.isclose(value, bound, rel_tol=1e-9,
                                               abs_tol=1e-9)

    def at_most(value: float, bound: float) -> bool:
        return value <= bound or math.isclose(value, bound, rel_tol=1e-9,
                                              abs_tol=1e-9)

    misses = []
    if not at_least(m["Gain_dB"], spec.gain_db_min):
        misses.append(f"Gain {m['Gain_dB']:.2f} dB < {spec.gain_db_min:g}")
    if not at_least(m["GBW_Hz"], spec.gbw_hz_min):
        misses.append(f"GBW {m['GBW_Hz']/1e6:.4g} MHz < {spec.gbw_hz_min/1e6:g}")
    if not (at_least(m["PM_deg"], spec.pm_deg_min)
            and at_most(m["PM_deg"], spec.pm_deg_max)):
        misses.append(f"PM {m['PM_deg']:.2f} deg outside "
                      f"[{spec.pm_deg_min:g}, {spec.pm_deg_max:g}]")
    if not at_most(m["Power_uW"], spec.power_uw_max):
        misses.append(f"Power {m['Power_uW']:.2f} uW > {spec.power_uw_max:g}")
    return (not misses), misses


# --- run record -------------------------------------------------------------

@dataclass
class LoopResult:
    outcome: str = "unknown"
    """'converged' | 'needs_llm' | 'infeasible' | 'solver_failed' | 'iteration_cap' | 'verification_failed'"""
    iterations: int = 0
    params: Optional[Dict[str, float]] = None
    exact: Dict[str, float] = field(default_factory=dict)
    approx: Dict[str, float] = field(default_factory=dict)
    best_params: Optional[Dict[str, float]] = None
    """Best spec-meeting design seen at ANY iteration.

    The loop keeps going while a predicate is violated, even once the specs are
    met, because a violated predicate means the model that produced the design
    is not trustworthy. But it used to throw the design away when it then
    wandered into a re-proposal -- one run met every spec at iteration 4 and
    reported nothing. A design that satisfies the exact transfer function is a
    result whatever happens afterwards.
    """
    best_exact: Dict[str, float] = field(default_factory=dict)
    best_iteration: Optional[int] = None
    best_violations: Optional[int] = None
    ledger: Optional[Ledger] = None
    log: List[str] = field(default_factory=list)
    proposals: List[Proposal] = field(default_factory=list)
    acceptance: Dict[str, object] = field(default_factory=dict)
    stalled_because: str = ""

    def write(self, path: Path) -> Path:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("\n".join(self.log), encoding="utf-8")
        return path


class _Log:
    def __init__(self):
        self.lines: List[str] = []

    def __call__(self, msg: str = ""):
        print(msg)
        self.lines.append(msg)

    def rule(self, title: str):
        self(f"\n{'=' * 78}\n{title}\n{'=' * 78}")


# --- acceptance test --------------------------------------------------------

# The acceptance criterion lives in acceptance.py and is behavioural: an
# individual predicate or the retained conjunction separates the engine's
# coefficient-ratio pole and GBW estimates on sampled designs. The physical
# pole/unity ratio is reported separately. Name-matching would be too easy to
# satisfy by accident.


# --- the loop ---------------------------------------------------------------

def run_loop(
    proposer: Proposer,
    spec: Optional[Spec] = None,
    topology: str = "MZC",
    max_iterations: int = MAX_ITERATIONS,
    n_starts: int = 12,
    verify_tolerance: float = 0.34,
    verify_points: int = 200,
    seed: int = 0,
    acceptance_samples: int = 1200,
    log_dir: Optional[Path] = None,
) -> LoopResult:
    spec = spec or Spec()
    L = _Log()
    ledger = Ledger()
    result = LoopResult(ledger=ledger)
    consts = dict(CONSTANTS, C_L=spec.c_l, R_L=spec.r_l)

    # --- 1. exact transfer function: ground truth for the whole run ---------
    L.rule(f"1. Exact transfer function ({topology}) -- derived symbolically, once")
    num, den, s_raw, dt = raw_tf(
        netlist_path(topology),
        element_overrides={"C_L": spec.c_l, "R_L": spec.r_l},
    )
    exact = sp.cancel(sp.together(num / den)).subs({s_raw: S})
    N, D = sp.Poly(sp.expand(num), s_raw), sp.Poly(sp.expand(den), s_raw)
    L(f"  derived in {dt:.2f}s -> numerator order {N.degree()}, denominator order {D.degree()}")

    free = {x.name for x in exact.free_symbols} - {"s"}
    unexpected = free - set(DESIGN_VARS)
    if unexpected:
        L(f"  WARNING: unexpected free symbols in exact TF: {sorted(unexpected)}")
    L(f"  free design variables: {sorted(free)}")
    L("  This expression is ground truth. Specs are judged against it, never")
    L("  against the LLM's approximate formulas.")

    # Named quantities the LLM writes its predicates over, so their algebra is
    # the engine's rather than the model's transcription of it.
    quantities = derive_quantities(
        num, den, s_raw,
        extra={"C_prs1": sp.Symbol("G_2") / consts["omega_t"]},
    )
    L(f"  engine quantity catalog for predicates: {', '.join(sorted(quantities))}")

    proposal: Optional[Proposal] = None
    feedback = ""
    iteration = 0
    n_proposals = 0
    discovery: Optional[Dict[str, object]] = None

    while iteration < max_iterations:
        iteration += 1
        result.iterations = iteration
        L.rule(f"ITERATION {iteration}")

        # --- 2. propose (only on the first pass, or after a revision request)
        if proposal is None:
            L(f"\n[2] Requesting approximation set from proposer ({proposer.name})")
            try:
                proposal = proposer.propose(
                    num, den, s_raw, spec.as_dict(), ledger, iteration, feedback,
                    quantities=quantities, constants=consts,
                )
            except NeedsLLM as exc:
                L(f"\n  STALLED: {exc}")
                result.outcome = "needs_llm"
                result.stalled_because = str(exc)
                break
            except ProposalError as exc:
                L(f"\n  Proposer failed: {exc}")
                result.outcome = "verification_failed"
                result.stalled_because = str(exc)
                break

            result.proposals.append(proposal)
            n_proposals += 1
            L(f"  source: {proposal.source}")
            L(f"  reasoning: {proposal.reasoning[:400]}")
            L(f"  proposed {len(proposal.predicates)} predicate(s):")
            for p in proposal.predicates:
                L(f"    - [{p.id}] {p.text}")
                # The as-written form over engine quantity names; the substituted
                # algebra is correct but unreadable.
                L(f"        {p.as_written or f'{p.lhs} >= {p.margin:g}*({p.rhs})'}")
            if log_dir:
                Path(log_dir).mkdir(parents=True, exist_ok=True)
                (Path(log_dir) / f"iter{iteration:02d}_proposal_raw.json").write_text(
                    proposal.raw, encoding="utf-8"
                )

            # A rejected proposal has not established any valid approximation
            # claims. Stage its predicates and retain them only after step 3
            # passes; otherwise an impossible first proposal poisons every
            # subsequent revision with an empty claimed region.
            candidate_ledger = copy.deepcopy(ledger)
            previous_conflicts = len(candidate_ledger.conflicts)
            for p in proposal.predicates:
                candidate_ledger.add(p, iteration)

            # --- 3. verify the simplification against exact -----------------
            L("\n[3] Verifying simplified TF against exact, inside the claimed regime")
            simp = proposal.substituted(consts)
            vr = verify_simplification(
                exact, simp, BOUNDS, list(candidate_ledger.preds.values()), consts,
                tolerance=verify_tolerance, n=verify_points, seed=seed + iteration,
                metric_formulas=proposal.metrics,
                spec_gain_db=spec.gain_db_min, spec_gbw_hz=spec.gbw_hz_min,
                spec_pm_deg=(spec.pm_deg_min, spec.pm_deg_max),
                spec_power_uw=spec.power_uw_max,
            )
            if vr.n_points < vr.required_points:
                # Too few samples cannot establish validity across the claimed
                # region, even if the one point found happened to match.
                L(f"  could not verify: {vr.note}")
                L(f"  usable points: {vr.n_points}/{vr.required_points}")
                fracs = admitted_fractions(BOUNDS, list(candidate_ledger.preds.values()),
                                           consts, n=4000, seed=seed + iteration)
                L("  most restrictive predicates (fraction of design space admitted):")
                for pid, f in fracs[:5]:
                    L(f"    {pid:<32} {f*100:8.3f}%")
                tight = [pid for pid, f in fracs if f < 0.02]
                feedback = (
                    f"Only {vr.n_points} of {vr.required_points} requested "
                    "design points in the claimed region produced usable "
                    "responses. This approximation cannot be verified at the "
                    "requested sample size.\n\n"
                    "The claimed region may be too narrow. "
                    "Fraction of the design space each predicate admits on its own:\n"
                    + "\n".join(f"    {pid}: {f*100:.3f}%" for pid, f in fracs[:8])
                    + "\n\nDrop or loosen the tightest ones"
                    + (f" (notably {', '.join(tight[:4])})" if tight else "")
                    + ". Prefer a few physical conditions -- how poles, zeros and "
                      "the unity-gain frequency sit relative to each other -- over "
                      "many coefficient-residual domination conditions, which "
                      "compound into an empty region. Margins are kept at the "
                      "value a claim is first accepted with, so re-proposing the "
                      "same condition with a larger margin will not change anything."
                )
                ledger.log(f"iter {iteration}: claimed regime insufficiently sampled; "
                           "fed back as unverifiable")
                proposal = None
                continue
            else:
                L(f"  sampled {vr.n_points} point(s) satisfying every predicate")
                L(f"  max relative error {vr.max_rel_error:.4g} "
                  f"(median {vr.median_rel_error:.4g}, tolerance {vr.tolerance:.3g})")
                L(f"  submitted metric formula error on "
                  f"{vr.n_formula_selectable}/{vr.required_formula_selectable} "
                  f"selectable samples: max {vr.max_formula_error:.4g}, "
                  f"median {vr.median_formula_error:.4g}")
                L(f"  all-regime formula error (diagnostic): "
                  f"max {vr.max_formula_error_all:.4g}")
            if not vr.passed:
                L("  -> REJECTED. The transfer function or submitted metric")
                L("     formulas disagree with the checked response.")
                if vr.worst_point:
                    L("     worst point:")
                    for k, v in sorted(vr.worst_point.items()):
                        L(f"       {k} = {v:.6g}")
                feedback = vr.feedback()
                ledger.log(
                    f"iter {iteration}: proposal rejected, TF error "
                    f"{vr.max_rel_error:.3g}, formula error "
                    f"{vr.max_formula_error:.3g}, tolerance {vr.tolerance:.3g}"
                )
                proposal = None      # force a re-proposal
                continue
            ledger = candidate_ledger
            result.ledger = ledger
            if len(ledger.conflicts) > previous_conflicts:
                L("\n  CONFLICTS surfaced (retained predicates win):")
                for new, old, note in ledger.conflicts[previous_conflicts:]:
                    L(f"    - {note}: '{new.text}' vs retained [{old.id}]")

            # Credit only a predicate from a verified proposal. A guard from
            # an unusable approximation cannot count as loop discovery.
            if discovery is None:
                sep = Separation(num, den, s_raw, BOUNDS, consts,
                                 n=acceptance_samples, seed=seed + 31, spec=spec)
                sep_now = [sep.grade(p) for p in ledger.preds.values()]
                found_now = [r for r in sep_now if r.separates]
                joint_now = sep.grade_all(list(ledger.preds.values()))
                if found_now or (len(ledger.preds) > 1 and joint_now.separates):
                    discovery = {
                        "proposal_index": n_proposals,
                        "iteration": iteration,
                        "predicate_ids": [r.predicate_id for r in found_now],
                        "joint_separates": joint_now.separates,
                        "before_any_feedback": n_proposals == 1,
                    }
                    label = (", ".join(discovery["predicate_ids"]) if found_now
                             else "all retained predicates jointly")
                    L(f"\n  >> separating guard accepted on proposal "
                      f"#{n_proposals}: {label}")
                    L("     " + ("present on the FIRST proposal, before any loop "
                                 "feedback -- attribution depends on the prompt arm"
                                 if n_proposals == 1 else
                                 "produced AFTER loop feedback -- this is the loop working"))
            L("  -> accepted for use in the optimizer")

        # --- 4. solve ------------------------------------------------------
        L(f"\n[4] GEKKO multi-start solve ({n_starts} starts), "
          f"{len(ledger.promoted)} promoted constraint(s)")
        for p in ledger.promoted:
            em = p.enforced_margin if p.enforced_margin is not None else p.margin
            L(f"    constraint: {p.as_written or f'{p.lhs} >= {p.margin:g}*({p.rhs})'}"
              f"   [{p.id}] enforced at {em:g}x")
        sr = solve(proposal.metrics, ledger.promoted, spec, consts,
                   n_starts=n_starts, seed=seed + 100 * iteration,
                   warm_starts=vr.selectable_points)
        L(f"  {sr.n_success}/{sr.n_starts} starts converged; status = {sr.status}")

        if not sr.converged:
            L(f"  -> {sr.status.upper()} with the current constraint set.")
            for msg in sr.messages[:4]:
                L(f"     {msg}")

            if not ledger.promoted:
                # Nothing has been promoted yet, so the only constraints are the
                # specs and the model's own metric formulas. A constant metric
                # can prove a proposal defect; failed starts alone cannot.
                L("     No predicate has been promoted, so the only constraints are")
                L("     the specs and the proposal's own metric formulas. That makes")
                L("     this a defect in the proposal, not a design conclusion."
                  if sr.status == "infeasible" else
                  "     This is a solver failure, not proof the design is infeasible.")
                feedback = (
                    "The optimizer could not establish a solved design satisfying the specs "
                    "using your metric formulas, before any of your predicates were "
                    "added as constraints. Your formulas are:\n"
                    + "\n".join(f"    {k} = {v}" for k, v in proposal.metrics.items())
                    + "\n\nSpecs: " + ", ".join(f"{k} {v}" for k, v in spec.as_dict().items())
                    + "\nVariable bounds: "
                    + ", ".join(f"{k} in [{lo:g}, {hi:g}]" for k, (lo, hi) in BOUNDS.items())
                    + ("\n\nA constant metric formula proves this proposal cannot meet "
                       "the specifications. Correct the metric formulas."
                       if sr.status == "infeasible" else
                       "\n\nThe sampled verification points include designs your "
                       "formulas call feasible. The optimizer failed to converge; "
                       "simplify or improve the conditioning of your formulas.")
                )
                ledger.log(f"iter {iteration}: {sr.status} before any promotion; "
                           "requesting corrected metric formulas")
                proposal = None
                continue

            if sr.status == "solver_failed":
                L("     Promoted constraints are active; their joint feasibility is")
                L("     unproven after the failed solver starts.")
            else:
                L("     A constant submitted metric violates a specification.")
            result.outcome = sr.status
            result.stalled_because = ("solver failed to converge" if sr.status ==
                                      "solver_failed" else
                                      "submitted constant metric violates spec")
            break

        params = sr.params
        result.params, result.approx = params, sr.metrics
        L("  best design:")
        for k in DESIGN_VARS:
            L(f"    {k:5s} = {params[k]:.6g}")
        L("  metrics from the LLM's approximate formulas:")
        for k, v in sr.metrics.items():
            L(f"    {k:9s} = {v:.6g}")

        # --- 5. check predicates + exact specs ------------------------------
        L("\n[5] Checking predicates at the solution, and specs against the EXACT TF")
        ex = exact_metrics(exact, params)
        result.exact = ex
        L("  metrics from the exact transfer function:")
        for k, v in ex.items():
            L(f"    {k:9s} = {v:.6g}")
        gbw_ratio = (sr.metrics["GBW_Hz"] / ex["GBW_Hz"]) if ex["GBW_Hz"] else float("nan")
        L(f"  approximate/exact GBW ratio = {gbw_ratio:.4g}"
          f"   PM error = {sr.metrics['PM_deg'] - ex['PM_deg']:+.2f} deg")

        values = {sp.Symbol(k): v for k, v in {**consts, **params}.items()}
        point = {**consts, **params}
        rows = ledger.check_all(values, iteration)
        for p, holds, ratio in rows:
            L(f"    [{'OK  ' if holds else 'FAIL'}] {p.id}: {p.text}")
            L(f"           slack ratio = {ratio:.4g}"
              + ("" if holds else f"   <- violated by {1/ratio:.0f}x"))

        ok, misses = specs_met(ex, spec)
        L(f"\n  specs (exact): {'MET' if ok else 'MISSED -> ' + '; '.join(misses)}")

        violated = [p for p, h, _ in rows if not h]

        # Remember any spec-meeting design, whatever the loop does next.
        # Prefer fewer outstanding predicate violations, then lower power.
        if ok:
            cand = (len(violated), ex["Power_uW"])
            prev = ((result.best_violations, result.best_exact.get("Power_uW", math.inf))
                    if result.best_params is not None else None)
            if prev is None or cand < prev:
                result.best_params = dict(params)
                result.best_exact = dict(ex)
                result.best_iteration = iteration
                result.best_violations = len(violated)
                L(f"  -> recorded as the best spec-meeting design so far "
                  f"({len(violated)} predicate(s) still violated)")

        # Sampling can miss the corner the optimizer selects. Recheck formula
        # fidelity there only if the proposal claims the corner is valid. When
        # a predicate fails, promotion is the intended next step instead.
        if not violated:
            simplified_at_solution = exact_metrics(proposal.substituted(consts), params)
            formula_at_solution = formula_error(
                sr.metrics,
                {"gain_db": simplified_at_solution["Gain_dB"],
                 "gbw_hz": simplified_at_solution["GBW_Hz"],
                 "pm_deg": simplified_at_solution["PM_deg"]},
                simplified_at_solution["Power_uW"],
            )
            L(f"  submitted formula error at solved design = {formula_at_solution:.4g}")
            if not math.isfinite(formula_at_solution) or formula_at_solution > verify_tolerance:
                feedback = (
                    "At the design selected by the optimizer, your submitted metric "
                    "formulas disagree with the frequency response of your own "
                    "simplified transfer function. Correct the formulas or add a "
                    "condition that excludes this design.\n"
                    f"Normalized maximum error: {formula_at_solution:.4g}; "
                    f"tolerance: {verify_tolerance:.4g}.\n"
                    "Your formulas:\n"
                    + "\n".join(f"    {k} = {v:.6g}" for k, v in sr.metrics.items())
                    + "\nResponse of your simplified transfer function:\n"
                    + "\n".join(f"    {k} = {v:.6g}"
                                for k, v in simplified_at_solution.items())
                )
                ledger.log(f"iter {iteration}: submitted metric formulas failed at "
                           f"the optimizer's design ({formula_at_solution:.3g})")
                L("  -> requesting corrected metric formulas for the selected design")
                proposal = None
                continue

        if ok and not violated:
            L("\n  All predicates hold and the exact transfer function meets spec.")
            result.outcome = "converged"
            break

        # --- 6. diagnose ----------------------------------------------------
        L("\n[6] Diagnosis")
        if violated:
            # Failure cause 2: a predicate was violated. Promote exactly one.
            nxt = ledger.next_promotion(values)
            if nxt is not None:
                L(f"  cause: predicate violated ({len(violated)} of {len(rows)}).")
                L(f"  promoting the worst one, [{nxt.id}], and re-solving.")
                L("  (one at a time: promoting all at once risks an empty feasible region)")
                ledger.promote(nxt, iteration)
                ledger.log(
                    f"iter {iteration}: promoted [{nxt.id}] after it failed at the solution"
                )
                continue
            # Enforcement starts relaxed, so before blaming the approximation
            # set, try tightening what is already enforced.
            escalated = [p for p in violated if ledger.escalate(p, iteration)]
            if escalated:
                L(f"  cause: {len(violated)} predicate(s) violated, all already")
                L("  promoted, but enforced below the margin they ask for.")
                for p in escalated:
                    L(f"  tightening [{p.id}] to {p.enforced_margin:g}x "
                      f"(asks {p.margin:g}x) and re-solving.")
                continue

            L("  every violated predicate is already fully enforced, yet it still")
            L("  fails at the solution -- the approximation set itself is wrong.")
        elif sr.likely_local_minimum:
            # Failure cause 1: multimodal landscape.
            L("  cause: successful starts disagree widely; likely a local minimum.")
            L("  re-running multi-start with different seeds before concluding.")
            sr2 = solve(proposal.metrics, ledger.promoted, spec, consts,
                        n_starts=n_starts * 2, seed=seed + 7919 * iteration,
                        warm_starts=vr.selectable_points)
            if sr2.converged and sr2.fom > sr.fom:
                L(f"  found a better design (FoM {sr.fom:.4g} -> {sr2.fom:.4g}); continuing")
                ledger.log(f"iter {iteration}: re-ran multi-start, improved FoM")
                continue
            L("  re-running did not help; the miss is not a local-minimum artifact.")

        # Predicates all hold, solve converged, exact TF still misses spec.
        L("  All retained predicates hold and the solve converged, yet the exact")
        L("  transfer function misses spec. The approximation set does not")
        L("  describe this design point: a condition is missing.")
        feedback = (
            "Your approximation set was used to size the circuit. Every predicate "
            "you gave HOLDS at the solved design point, and the solver converged. "
            "But the EXACT transfer function at that point gives:\n"
            + "\n".join(f"    {k} = {v:.6g}" for k, v in ex.items())
            + "\n  while your own formulas predicted:\n"
            + "\n".join(f"    {k} = {v:.6g}" for k, v in sr.metrics.items())
            + f"\n\nSolved design point:\n"
            + "\n".join(f"    {k} = {params[k]:.6g}" for k in DESIGN_VARS)
            + "\n\nSo a validity condition is missing from your set. Identify which "
              "approximation breaks at this point and add the predicate that "
              "would have excluded it."
        )
        ledger.log(
            f"iter {iteration}: predicates all hold but exact TF misses spec "
            f"({'; '.join(misses)}); requesting a revised approximation set"
        )
        proposal = None
        continue

    else:
        result.outcome = "iteration_cap"
        result.stalled_because = f"reached the {max_iterations}-iteration cap"
        L.rule(f"Stopped: iteration cap ({max_iterations}) reached, not converged")

    # --- acceptance test ----------------------------------------------------
    L.rule("Acceptance test")
    L("Pass condition: the loop independently discovers a predicate that keeps")
    L("the coefficient-ratio pole estimate above the coefficient-ratio GBW estimate.")
    L("This is an approximation-domain check; the exact pole/unity ratio is")
    L("reported as a separate physical diagnostic.\n")

    sep = Separation(num, den, s_raw, BOUNDS, consts,
                     n=acceptance_samples, seed=seed + 31, spec=spec)
    reports = [sep.grade(p) for p in ledger.preds.values()]
    joint = sep.grade_all(list(ledger.preds.values()))
    by_id = {r.predicate_id: r for r in reports}
    if reports:
        L(f"  unconstrained, the design space reaches w_p2/w_GBW = "
          f"{reports[0].min_ratio_free:.4g} at worst")
        L(f"  (exact |p_2|/f_unity there: {reports[0].min_exact_free:.4g})")
    L(f"  predicates retained: {len(ledger.preds)}")
    for p in ledger.preds.values():
        r = by_id.get(p.id)
        tag = ""
        if r is not None:
            if r.separates:
                tag = "  <- SEPARATES the coefficient-ratio estimates"
            elif math.isfinite(r.min_ratio_held):
                tag = (f"  (admits w_p2/w_GBW down to {r.min_ratio_held:.3g};"
                       f" exact {r.min_exact_held:.3g})")
            else:
                tag = f"  ({r.note})"
        L(f"    [{p.id}] {p.text}{tag}")
    found = [p for p in ledger.preds.values()
             if by_id.get(p.id) and by_id[p.id].separates]
    joint_passed = len(ledger.preds) > 1 and joint.separates
    passed = bool(found) or joint_passed
    if len(ledger.preds) > 1:
        L(f"  all predicates jointly: {joint.n_held} sampled designs admitted; "
          f"minimum coefficient ratio {joint.min_ratio_held:.4g}; "
          f"separates={joint.separates}")
        L(f"  among {joint.n_exact_spec_held} stable exact-spec admitted designs, "
          f"minimum physical pole/unity ratio "
          f"{joint.min_exact_spec_held:.4g}")
    L(f"\n  RESULT: {'PASS' if passed else 'NOT PASSED'}")
    if not passed:
        L(f"  stalled at: {result.stalled_because or result.outcome}")

    # A pass is only evidence about the LOOP if the constraint arrived after the
    # loop had something to say. Arriving on proposal #1 credits the prompt.
    attribution = "none"
    if passed and discovery:
        variant = getattr(proposer, "variant", None)
        if not discovery["before_any_feedback"]:
            attribution = "loop_feedback"
        elif variant in ("hinted", "whiteop"):
            attribution = "prompt"
        else:
            # Neutral arm, first proposal: nothing in the prompt pointed at this
            # condition and the loop had said nothing yet, so the model supplied
            # it from its own knowledge. Distinct from a prompt handing it over,
            # and equally distinct from the loop discovering it.
            attribution = "model_prior"
        L(f"  discovered on proposal #{discovery['proposal_index']} "
          f"(iteration {discovery['iteration']}) -> credit: {attribution}")
        if attribution != "loop_feedback":
            L("  NOTE: the separating constraint was present before the loop gave any")
            L("  feedback, so this run does not show the LOOP discovering it.")
            if attribution == "model_prior":
                L("  The neutral prompt gave no hint either, so this is the model's")
                L("  own prior knowledge of Miller compensation.")
    result.acceptance = {
        "passed": passed,
        "criterion": "sampled coefficient-ratio separation (model diagnostic)",
        "separating_predicates": [p.id for p in found],
        "joint_separates": joint_passed,
        "joint_predicate_ids": list(ledger.preds) if joint_passed else [],
        "joint_admitted": joint.n_held,
        "joint_min_coefficient_ratio": joint.min_ratio_held,
        "joint_exact_spec_count": joint.n_exact_spec_held,
        "joint_min_physical_ratio_at_exact_spec": joint.min_exact_spec_held,
        "physical_min_ratios": {
            r.predicate_id: r.min_exact_held for r in reports
            if math.isfinite(r.min_exact_held)
        },
        "outcome": result.outcome,
        "stalled_because": result.stalled_because,
        "prompt_variant": getattr(proposer, "variant", None),
        "n_proposals": n_proposals,
        "discovery": discovery,
        "credit": attribution,
    }

    L.rule("Best design found")
    if result.best_params is None:
        L("  none: no iteration produced a design meeting spec on the exact")
        L("  transfer function.")
    else:
        L(f"  from iteration {result.best_iteration}"
          f"  ({result.best_violations} predicate(s) still violated there)")
        for k in DESIGN_VARS:
            L(f"    {k:5s} = {result.best_params[k]:.6g}")
        L("  exact metrics:")
        for k, v in result.best_exact.items():
            L(f"    {k:9s} = {v:.6g}")
        if result.outcome != "converged":
            L(f"\n  The run ended '{result.outcome}', but this design meets every")
            L("  spec against the exact transfer function and is kept regardless.")

    L.rule("Ledger")
    L(ledger.summary())
    if ledger.events:
        L("\nEvents:")
        for e in ledger.events:
            L(f"  - {e}")

    result.log = L.lines
    return result
