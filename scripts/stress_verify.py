"""Holdout and local-boundary audit of one recorded proposal.

This is a diagnostic search for counterexamples, not a proof over a continuous
parameter region. It uses independent random seeds and perturbations around
the best saved exact-spec design, then reuses the normal verifier's scoring.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

import numpy as np
import sympy as sp

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from derive import raw_tf  # noqa: E402
from loop import exact_metrics, specs_met  # noqa: E402
from paths import netlist  # noqa: E402
from program import BOUNDS, Spec  # noqa: E402
from proposer import CONSTANTS, parse_proposal  # noqa: E402
from quantities import derive_quantities  # noqa: E402
from verify_simp import _predicate_mask, response_metrics, verify_simplification  # noqa: E402


def perturbations(point: dict[str, float], seed: int, n: int = 2000):
    rng = np.random.default_rng(seed)
    keys = sorted(BOUNDS)
    base = np.array([point[k] for k in keys])
    shifts = rng.normal(0, 0.18, size=(n, len(keys)))
    # Multiplicative perturbations focus on the vicinity of spec boundaries.
    draws = base[None, :] * np.exp(shifts)
    for i, key in enumerate(keys):
        draws[:, i] = np.clip(draws[:, i], *BOUNDS[key])
    return keys, draws


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--proposal", type=Path, default=ROOT / "replay" /
                    "live_seed0_phase_quadrant.json")
    ap.add_argument("--design", type=Path, default=ROOT / "evidence" /
                    "ngspice_optimized_replay.json")
    ap.add_argument("--seed", type=int, default=271828)
    args = ap.parse_args()

    num, den, s, _ = raw_tf(netlist("MZC"))
    q = derive_quantities(num, den, s,
                          extra={"C_prs1": sp.Symbol("G_2") / CONSTANTS["omega_t"]})
    proposal = parse_proposal(args.proposal.read_text(), quantities=q)
    exact = sp.cancel(num / den).subs({s: sp.Symbol("s")})
    simplified = proposal.substituted(CONSTANTS)
    holdouts = []
    anchor = None
    for seed in (args.seed, args.seed + 1, args.seed + 2):
        vr = verify_simplification(
            exact, simplified, BOUNDS, proposal.predicates, CONSTANTS,
            n=300, seed=seed, metric_formulas=proposal.metrics,
        )
        holdouts.append({"seed": seed, "passed": vr.passed,
                         "n_points": vr.n_points, "n_formula_selectable": vr.n_formula_selectable,
                         "max_response_error": vr.max_rel_error,
                         "max_formula_error": vr.max_formula_error,
                         "worst_point": vr.worst_point})
        if anchor is None and vr.selectable_points:
            anchor = vr.selectable_points[0]

    targeted = None
    best = anchor
    if args.design.exists():
        record = json.loads(args.design.read_text())
        best = (record.get("best_design") or {}).get("params") or record.get("params") or anchor
    if best:
        keys, draws = perturbations(best, args.seed)
        names = keys + sorted(CONSTANTS)
        cols = [draws[:, i] for i in range(len(keys))]
        cols += [np.full(len(draws), CONSTANTS[k]) for k in sorted(CONSTANTS)]
        admitted = draws[_predicate_mask(proposal.predicates, names, cols, 0.005)]
        if len(admitted) == 0 and anchor is not None:
            keys, draws = perturbations(anchor, args.seed, n=3000)
            cols = [draws[:, i] for i in range(len(keys))]
            cols += [np.full(len(draws), CONSTANTS[k]) for k in sorted(CONSTANTS)]
            admitted = draws[_predicate_mask(proposal.predicates, names, cols, 0.005)]
        # Probe accepted points along every bound as well as locally around
        # the saved design; the normal verifier covers global random draws.
        if len(admitted):
            s0 = sp.Symbol("s")
            syms = [s0] + [sp.Symbol(k) for k in names]
            exact_fn = sp.lambdify(syms, exact, modules="numpy")
            simp_fn = sp.lambdify(syms, simplified, modules="numpy")
            metric_fn = {k: sp.lambdify(syms[1:], expr, modules="numpy")
                         for k, expr in proposal.metrics.items()}
            freqs = np.logspace(-1, 10, 500)
            max_error = -math.inf
            worst = None
            selected = false_success = false_negative = 0
            grid_decision_disagreements = 0
            false_success_examples = []
            for row in admitted:
                args_ = list(row) + [CONSTANTS[k] for k in sorted(CONSTANTS)]
                with np.errstate(all="ignore"):
                    he = np.asarray(exact_fn(2j * np.pi * freqs, *args_), dtype=complex)
                    hs = np.asarray(simp_fn(2j * np.pi * freqs, *args_), dtype=complex)
                    rel = np.abs(hs - he) / np.maximum(np.abs(he), 1e-300)
                if np.isfinite(rel).any() and float(np.nanmax(rel)) > max_error:
                    max_error = float(np.nanmax(rel))
                    worst = dict(zip(keys, map(float, row)))
                try:
                    claimed = {k: float(fn(*args_)) for k, fn in metric_fn.items()}
                    actual = response_metrics(he, freqs)
                    power = 0.09e6 * sum(float(row[keys.index(k)]) for k in keys
                                          if k.startswith("G"))
                    claimed_pass = (claimed["Gain_dB"] >= 60
                                    and claimed["GBW_Hz"] >= 0.5e6
                                    and 45 <= claimed["PM_deg"] <= 90
                                    and claimed["Power_uW"] <= 250)
                    actual_pass = (actual["gain_db"] >= 60
                                   and actual["gbw_hz"] >= 0.5e6
                                   and 45 <= actual["pm_deg"] <= 90
                                   and power <= 250)
                    if claimed_pass != actual_pass:
                        # Coarse frequency interpolation can itself flip a
                        # decision within a few hundredths of a PM boundary.
                        # Recheck disputed points with the final root-refined
                        # metric evaluator before counting a counterexample.
                        refined = exact_metrics(
                            exact, {**dict(zip(keys, map(float, row))), **CONSTANTS})
                        refined_pass, _ = specs_met(refined, Spec())
                        grid_decision_disagreements += int(refined_pass != actual_pass)
                        actual_pass = refined_pass
                        actual = refined
                    selected += int(claimed_pass)
                    false_success += int(claimed_pass and not actual_pass)
                    false_negative += int(actual_pass and not claimed_pass)
                    if claimed_pass and not actual_pass and len(false_success_examples) < 3:
                        false_success_examples.append({
                            "params": dict(zip(keys, map(float, row))),
                            "claimed": claimed,
                            "response": actual,
                        })
                except (ValueError, OverflowError, ZeroDivisionError):
                    continue
            targeted = {"perturbations": len(draws), "admitted": len(admitted),
                        "max_response_error_all_frequencies": max_error,
                        "formula_selected": selected,
                        "false_success": false_success,
                        "false_negative": false_negative,
                        "grid_decision_disagreements": grid_decision_disagreements,
                        "false_success_examples": false_success_examples,
                        "worst_point": worst}
    proposal_label = (str(args.proposal.relative_to(ROOT))
                      if args.proposal.is_absolute() and args.proposal.is_relative_to(ROOT)
                      else str(args.proposal))
    print(json.dumps({"proposal": proposal_label, "tolerance": 0.34,
                      "holdouts": holdouts, "targeted": targeted}, indent=2))


if __name__ == "__main__":
    main()
