"""Regressions for the checks that gate a proposal before optimization."""

import sys

import pytest
import sympy as sp

from predicate import Predicate
from verify_simp import sample_claimed_regime, verify_simplification


S, G_1 = sp.symbols("s G_1")
TF = 100 / (1 + S / 1000)
GOOD_FORMULAS = {
    "Gain_dB": sp.Integer(40),
    "GBW_Hz": 1000 * sp.sqrt(9999) / (2 * sp.pi),
    "PM_deg": 180 - sp.atan(sp.sqrt(9999)) * 180 / sp.pi,
    "Power_uW": sp.Rational(9, 100) * G_1 * 10**6,
}


def verify(**kwargs):
    return verify_simplification(
        TF, TF, {"G_1": (1e-6, 2e-6)}, [], {},
        n=5, n_freq=600, f_max=1e6, tolerance=0.05,
        metric_formulas=GOOD_FORMULAS, spec_gain_db=30,
        spec_gbw_hz=1e4, spec_pm_deg=(45, 100), **kwargs,
    )


def test_metric_formulas_are_checked_even_when_transfer_function_is_exact():
    good = verify()
    assert good.passed
    bad = dict(GOOD_FORMULAS, GBW_Hz=sp.Integer(10**9))
    result = verify_simplification(
        TF, TF, {"G_1": (1e-6, 2e-6)}, [], {},
        n=5, n_freq=600, f_max=1e6, tolerance=0.05,
        metric_formulas=bad, spec_gain_db=30,
        spec_gbw_hz=1e4, spec_pm_deg=(45, 100),
    )
    assert result.max_rel_error == pytest.approx(0)
    assert result.max_formula_error > 1
    assert not result.passed


def test_formula_gate_uses_designs_the_proposal_calls_selectable():
    formulas = dict(GOOD_FORMULAS)
    formulas["Gain_dB"] = sp.Piecewise(
        (0, G_1 < sp.Rational(3, 2) * 10**-6), (40, True))
    result = verify_simplification(
        TF, TF, {"G_1": (1e-6, 2e-6)}, [], {},
        n=200, n_freq=600, f_max=1e6, tolerance=0.05,
        metric_formulas=formulas, spec_gain_db=30,
        spec_gbw_hz=1e4, spec_pm_deg=(45, 100),
    )
    assert result.n_formula_selectable >= result.required_formula_selectable
    assert result.selectable_points
    assert all(set(point) == {"G_1"} for point in result.selectable_points)
    assert result.max_formula_error_all > 0.5
    assert result.max_formula_error < 0.05
    assert result.passed


def test_verifier_checks_admitted_design_boundaries():
    result = verify()
    assert result.passed
    assert result.n_points > result.required_points
    assert {round(p["G_1"] * 1e6) for p in result.selectable_points} >= {1, 2}


def test_formula_gate_rejects_when_no_selectable_points_are_sampled():
    result = verify_simplification(
        TF, TF, {"G_1": (1e-6, 2e-6)}, [], {},
        n=20, n_freq=600, f_max=1e6, tolerance=0.05,
        metric_formulas=dict(GOOD_FORMULAS, Gain_dB=sp.Integer(0)),
        spec_gain_db=30, spec_gbw_hz=1e4, spec_pm_deg=(45, 100),
    )
    assert result.n_formula_selectable == 0
    assert not result.passed
    assert "Only 0" in result.feedback()


def test_one_sample_does_not_verify_a_requested_five_point_check(monkeypatch):
    import verify_simp

    monkeypatch.setattr(verify_simp, "sample_claimed_regime",
                        lambda *args, **kwargs: [{"G_1": 1.5e-6}])
    result = verify()
    assert result.n_points == 1
    assert result.required_points == 5
    assert not result.passed
    assert "Only 1 of 5" in result.feedback()


def test_signed_predicate_matches_written_inequality_in_both_paths():
    p = Predicate("signed", "G_1 - 3 >= 1", G_1 - 3, sp.Integer(1))
    assert not p.check({G_1: 1.5})[0]
    assert sample_claimed_regime({"G_1": (1, 2)}, [p], {}, n=5,
                                 max_tries=1) == []
    zero_rhs = Predicate("zero", "G_1 - 3 >= 0", G_1 - 3, sp.Integer(0))
    assert not zero_rhs.check({G_1: 1.5})[0]


def test_reproduce_returns_failure_when_a_required_step_fails(monkeypatch, tmp_path):
    import reproduce

    monkeypatch.setattr(reproduce, "HERE", tmp_path)
    monkeypatch.setattr(reproduce, "STEPS", [("failing.py", "Required step", False)])
    monkeypatch.setattr(reproduce, "run", lambda cmd: (1, "failed", 0.1))
    monkeypatch.setattr(sys, "argv", ["reproduce.py", "--no-tests"])
    assert reproduce.main() == 1
    report = next((tmp_path / "reports").glob("results_*.md"))
    assert "failing.py" in report.read_text()
    assert "status: **INCOMPLETE**" in report.read_text()


def test_optimizer_selected_point_rechecks_formula_fidelity(monkeypatch):
    import loop
    from pathlib import Path
    from program import SolveResult
    from proposer import ReplayProposer
    from verify_simp import VerificationResult
    from wotrack.mzc_whiteop import ITERATION_02_PARAMS

    replay = Path(__file__).resolve().parents[1] / "replay" / "whiteop_mzc_patched.json"
    params = dict(ITERATION_02_PARAMS, G_f=1.2e-5)
    monkeypatch.setattr(loop, "verify_simplification", lambda *a, **kw:
                        VerificationResult(5, 5, 0.0, 0.0, 0.34,
                                           required_points=5))
    monkeypatch.setattr(loop, "solve", lambda *a, **kw: SolveResult(
        status="ok", params=params,
        metrics={"Gain_dB": 70.0, "GBW_Hz": 1e9,
                 "PM_deg": 60.0, "Power_uW": 10.0},
        fom=1.0, n_starts=1, n_success=1,
    ))
    result = loop.run_loop(ReplayProposer(replay), max_iterations=2,
                           verify_points=5, acceptance_samples=50, n_starts=1)
    assert result.outcome == "needs_llm"
    assert any("submitted metric formulas failed at" in event
               for event in result.ledger.events)


def test_violated_guard_is_promoted_before_formula_fidelity_is_judged(monkeypatch):
    import loop
    from pathlib import Path
    from program import SolveResult
    from proposer import ReplayProposer
    from verify_simp import VerificationResult
    from wotrack.mzc_whiteop import ITERATION_02_PARAMS

    replay = Path(__file__).resolve().parents[1] / "replay" / "whiteop_mzc_patched.json"
    monkeypatch.setattr(loop, "verify_simplification", lambda *a, **kw:
                        VerificationResult(5, 5, 0.0, 0.0, 0.34,
                                           required_points=5))
    monkeypatch.setattr(loop, "solve", lambda *a, **kw: SolveResult(
        status="ok", params=dict(ITERATION_02_PARAMS),
        metrics={"Gain_dB": 70.0, "GBW_Hz": 1e9,
                 "PM_deg": 60.0, "Power_uW": 10.0},
        fom=1.0, n_starts=1, n_success=1,
    ))
    result = loop.run_loop(ReplayProposer(replay), max_iterations=1,
                           verify_points=5, acceptance_samples=50, n_starts=1)
    assert result.ledger["C1"].promoted
    assert not any("submitted metric formulas failed at" in event
                   for event in result.ledger.events)
