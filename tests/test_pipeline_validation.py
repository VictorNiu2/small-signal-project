"""End-to-end and analytic checks for the proposal-to-design pipeline."""

import json
import math
from pathlib import Path

import pytest
import sympy as sp

from loop import exact_metrics, run_loop
from predicate import Predicate
from proposer import ProposalError, ReplayProposer, parse_proposal
from verify_simp import sample_claimed_regime


ROOT = Path(__file__).resolve().parents[1]
S, G_1 = sp.symbols("s G_1")


def _proposal_with(metric="60", lhs="G_1", margin=1):
    return json.dumps({
        "simplified_tf": "1/(1+s)",
        "metrics": {
            "Gain_dB": "70", "GBW_Hz": "1e6",
            "PM_deg": metric, "Power_uW": "10",
        },
        "predicates": [{"id": "P", "text": "test condition", "lhs": lhs,
                        "rhs": "1e-5", "margin": margin}],
    })


@pytest.mark.parametrize("raw, message", [
    (_proposal_with(metric="s"), "metric PM_deg uses non-design symbols"),
    (_proposal_with(lhs="s"), "predicate 0 lhs uses non-design symbols"),
    (_proposal_with(margin=float("nan")), "finite positive margin"),
    (_proposal_with(margin=0), "finite positive margin"),
])
def test_invalid_design_conditions_are_rejected_at_parse_time(raw, message):
    with pytest.raises(ProposalError, match=message):
        parse_proposal(raw)


def test_unevaluable_predicate_cannot_be_silently_skipped():
    invalid = Predicate("frequency", "depends on s", S, sp.Integer(1))
    points = sample_claimed_regime(
        {"G_1": (1e-5, 1e-3)}, [invalid], {}, n=5, max_tries=1)
    assert points == []


def test_exact_unity_crossing_is_refined_beyond_sparse_grid():
    dc_gain, pole_hz = 100, 1000
    transfer = dc_gain / (1 + S / (2 * sp.pi * pole_hz))
    measured = exact_metrics(transfer, {}, f_min=100, f_max=1e6, n=12)
    exact_gbw = pole_hz * math.sqrt(dc_gain**2 - 1)
    exact_pm = 180 - math.degrees(math.atan(math.sqrt(dc_gain**2 - 1)))
    assert measured["GBW_Hz"] == pytest.approx(exact_gbw, rel=1e-10)
    assert measured["PM_deg"] == pytest.approx(exact_pm, abs=1e-9)


@pytest.mark.slow
def test_saved_live_proposal_converges_through_full_pipeline():
    fixture = ROOT / "replay" / "live_seed0_phase_quadrant.json"
    result = run_loop(ReplayProposer(fixture), max_iterations=5, n_starts=12,
                      verify_points=200, acceptance_samples=1200, seed=4)
    assert result.outcome == "converged"
    assert result.acceptance["passed"]
    assert result.exact["Gain_dB"] >= 60
    assert result.exact["GBW_Hz"] >= 0.5e6
    assert 45 <= result.exact["PM_deg"] <= 90
    assert result.exact["Power_uW"] <= 250
