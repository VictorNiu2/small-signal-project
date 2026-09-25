"""Regressions for phase translation, solver evidence, and load propagation."""

from pathlib import Path

import pytest
import sympy as sp

from derive import raw_tf
from paths import netlist
from predicate import Predicate
from program import BOUNDS, Spec, SolverFailure, solve
from proposer import CONSTANTS, NeedsLLM, build_prompt, parse_proposal
from quantities import derive_quantities
from verify_simp import verify_simplification


def test_atan2_phase_in_negative_x_quadrant_matches_sympy():
    g = sp.Symbol("G_1")
    # At G_1=30 uS, atan2(50 uS, -20 uS) lies in quadrant II. The old
    # atan(y/x) translation shifted the phase margin by 180 degrees.
    metrics = {
        "Gain_dB": sp.Integer(70),
        "GBW_Hz": sp.Integer(1_000_000),
        "PM_deg": 180 - 180 * sp.atan2(sp.Float(50e-6), g - sp.Float(50e-6)) / sp.pi,
        "Power_uW": sp.Integer(10),
    }
    result = solve(metrics, [], Spec(), dict(CONSTANTS), n_starts=1,
                   variables=["G_1"], warm_starts=[{"G_1": 30e-6}])
    assert result.converged, result.messages
    assert result.params["G_1"] < 50e-6
    expected = float(metrics["PM_deg"].subs(g, result.params["G_1"]))
    assert result.metrics["PM_deg"] == pytest.approx(expected, abs=0.01)
    assert 45 <= expected <= 90


def test_saved_live_phase_proposal_now_solves():
    """The accepted seed-0 proposal previously reported 0/12 starts solved."""
    num, den, s, _ = raw_tf(netlist("MZC"))
    quantities = derive_quantities(
        num, den, s, extra={"C_prs1": sp.Symbol("G_2") / CONSTANTS["omega_t"]})
    fixture = (Path(__file__).resolve().parents[1] / "replay" /
               "live_seed0_phase_quadrant.json")
    proposal = parse_proposal(fixture.read_text(), quantities=quantities)
    exact = sp.cancel(sp.together(num / den)).subs({s: sp.Symbol("s")})
    verified = verify_simplification(
        exact, proposal.substituted(), BOUNDS, proposal.predicates, CONSTANTS,
        n=40, seed=5, metric_formulas=proposal.metrics)
    assert verified.passed
    assert verified.selectable_points
    result = solve(proposal.metrics, [], Spec(), dict(CONSTANTS),
                   n_starts=2, seed=500, warm_starts=verified.selectable_points)
    assert result.n_success == 2, result.messages


def test_failed_starts_do_not_claim_infeasibility(monkeypatch):
    def fail(*args, **kwargs):
        raise SolverFailure("synthetic numerical failure")

    monkeypatch.setattr("program._one_start", fail)
    metrics = {
        "Gain_dB": sp.Integer(70), "GBW_Hz": sp.Integer(1_000_000),
        "PM_deg": sp.Integer(60), "Power_uW": sp.Integer(10),
    }
    result = solve(metrics, [], Spec(), dict(CONSTANTS), n_starts=2)
    assert result.status == "solver_failed"
    assert not result.converged


def test_tiny_promoted_constraint_is_enforced():
    g = sp.Symbol("G_1")
    metrics = {
        "Gain_dB": sp.Integer(70), "GBW_Hz": g * 10**11,
        "PM_deg": sp.Integer(60), "Power_uW": sp.Integer(10),
    }
    tiny = sp.Rational(1, 10**28)
    guard = Predicate("tiny", "G_1 <= 40 uS", 40e-6 * tiny, g * tiny)
    result = solve(metrics, [guard], Spec(), dict(CONSTANTS), n_starts=1,
                   variables=["G_1"], warm_starts=[{"G_1": 30e-6}])
    assert result.converged, result.messages
    assert result.params["G_1"] <= 40e-6 * (1 + 1e-4)


def test_custom_load_changes_exact_circuit_and_prompt():
    path = netlist("MZC")
    n1, d1, s1, _ = raw_tf(path)
    n2, d2, s2, _ = raw_tf(
        path, element_overrides={"C_L": 20e-12, "R_L": 5e6})
    assert sp.cancel(n1 / d1 - (n2 / d2).subs(s2, s1)) != 0
    prompt = build_prompt(n2, d2, s2, Spec(c_l=20e-12, r_l=5e6).as_dict(),
                          None, constants=dict(CONSTANTS, C_L=20e-12, R_L=5e6))
    assert "C_L = 2e-11" in prompt
    assert "R_L = 5e+06" in prompt


def test_run_loop_passes_custom_load_through_derivation(monkeypatch):
    import loop

    observed = {}

    class StopAfterDerivation:
        name = "load-capture"

        def propose(self, num, den, svar, specs, ledger, iteration,
                    feedback="", quantities=None, constants=None):
            observed["constants"] = constants
            observed["transfer"] = sp.cancel(num / den)
            raise NeedsLLM("captured load")

    monkeypatch.setattr(loop, "assess", lambda *args, **kwargs: [])
    result = loop.run_loop(StopAfterDerivation(), spec=Spec(c_l=20e-12, r_l=5e6),
                           max_iterations=1)
    default_num, default_den, _, _ = raw_tf(netlist("MZC"))
    assert result.outcome == "needs_llm"
    assert observed["constants"]["C_L"] == pytest.approx(20e-12)
    assert observed["constants"]["R_L"] == pytest.approx(5e6)
    assert sp.cancel(observed["transfer"] - default_num / default_den) != 0
