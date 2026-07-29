"""Verification tests anchored to White-Op's published MZC numbers.

These are the checks that make the demo trustworthy: the metric extraction is
validated against results White-Op reported independently, and the sweep
detector is validated by ablation.
"""

from pathlib import Path

import pytest
import sympy as sp

from wotrack import derive_transfer_function, parse_netlist
from wotrack.decisions import attribute_failure
from wotrack.mzc_whiteop import (
    CM_LOWER_BOUND,
    ENFORCED_IN_GEKKO,
    ITERATION_01_PARAMS,
    ITERATION_02_PARAMS,
    C_L_VALUE,
    R_L_VALUE,
    derived_quantities,
    simplified_transfer_function,
    whiteop_decision_log,
)
from wotrack.verify import compare_at_point, extract_metrics, log_uniform_sampler, sweep

EXAMPLES = Path(__file__).resolve().parents[1] / "external" / "whiteop_examples"
FIXED = {"C_L": C_L_VALUE, "R_L": R_L_VALUE}


@pytest.fixture(scope="module")
def exact():
    nl = parse_netlist(EXAMPLES / "MZC.sp")
    return sp.cancel(derive_transfer_function(nl).expr.subs(nl.substitutions()))


@pytest.fixture(scope="module")
def simplified():
    return simplified_transfer_function()


# --- metric extraction, checked against White-Op's own reported numbers ------

def test_metrics_reproduce_whiteop_reported_iteration_2(exact):
    """White-Op reports gain 67.24 dB, GBW 0.94 MHz, PM 67.02 deg for this design.

    Those come from its optimizer; ours come from the exact transfer function by
    a completely independent numerical path, so agreement validates both.
    """
    m = extract_metrics(exact, {**FIXED, **ITERATION_02_PARAMS})
    assert m.gain_db == pytest.approx(67.24, abs=0.05)
    assert m.gbw_hz == pytest.approx(0.94e6, rel=0.02)
    assert m.pm_deg == pytest.approx(67.02, abs=0.5)


def test_simplified_model_is_accurate_at_the_shipped_design(exact, simplified):
    cmp = compare_at_point(exact, simplified, {**FIXED, **ITERATION_02_PARAMS})
    assert cmp.max_rel_error < 0.05
    assert cmp.pm_deg_error < 1.0


# --- the failure -------------------------------------------------------------

def test_iteration_1_design_is_actually_unstable(exact):
    """White-Op's analytic model claimed PM 64.42 deg here. It is nowhere near."""
    m = extract_metrics(exact, {**FIXED, **ITERATION_01_PARAMS})
    assert m.pm_deg < 15.0


def test_iteration_1_simplified_model_diverges_badly(exact, simplified):
    cmp = compare_at_point(exact, simplified, {**FIXED, **ITERATION_01_PARAMS})
    assert cmp.max_rel_error > 0.5


def test_optimizer_parked_on_the_cm_lower_bound():
    """C_m sits exactly on the step-7 'A2' constraint bound."""
    point = {**FIXED, **ITERATION_01_PARAMS}
    assert point["C_m"] == pytest.approx(CM_LOWER_BOUND(point), rel=1e-3)


def test_the_condition_that_catches_it_was_never_enforced():
    point = {**FIXED, **ITERATION_01_PARAMS}
    cond_point = {**point, **derived_quantities(point)}
    log = whiteop_decision_log()

    worst = log.violations(cond_point)[0][0]
    assert worst.validity_condition == "p_2 > 2*omega_GBW"
    # Stated in step 6, absent from the step-7 GEKKO model.
    assert worst.id not in ENFORCED_IN_GEKKO


def test_failure_is_attributed_to_the_approximation_not_the_topology():
    point = {**FIXED, **ITERATION_01_PARAMS}
    cond_point = {**point, **derived_quantities(point)}
    att = attribute_failure(
        whiteop_decision_log(), cond_point, specs_met=False, solver_converged=True
    )
    assert att.cause == "approximation"
    assert "p_2 > 2*omega_GBW" in att.detail


# --- the sweep detector, validated by ablation ------------------------------

@pytest.fixture(scope="module")
def sweep_points():
    bounds = {
        "G_1": (1e-6, 1e-4), "G_2": (1e-5, 1e-3), "G_f": (1e-6, 1e-4),
        "C_m": (1e-14, 1e-11),
        "A_1": (40.0, 100.0), "A_2": (40.0, 100.0), "A_f": (40.0, 100.0),
    }
    return log_uniform_sampler(bounds, n=120, seed=7)


def _run(log, points, exact, simplified):
    return sweep(
        exact, simplified, points, log=log, tolerance=0.05,
        fixed=FIXED, extra_condition_values=derived_quantities, design="MZC",
    )


def test_full_condition_set_explains_almost_every_divergence(sweep_points, exact, simplified):
    report = _run(whiteop_decision_log(), sweep_points, exact, simplified)
    assert report.diverged, "sweep must actually reach the region where the model breaks"
    assert len(report.unexplained) / len(report.diverged) < 0.05


def test_removing_a_condition_makes_the_detector_fire(sweep_points, exact, simplified):
    """Ablation: this is what validates the sweep as a missing-condition detector."""
    full = _run(whiteop_decision_log(), sweep_points, exact, simplified)
    ablated = _run(whiteop_decision_log(omit=["approx-05"]), sweep_points, exact, simplified)
    assert len(ablated.unexplained) > 10 * max(len(full.unexplained), 1)


def test_no_condition_is_silently_unevaluable(sweep_points, exact, simplified):
    """An unevaluable condition would 'explain' nothing yet look harmless."""
    report = _run(whiteop_decision_log(), sweep_points, exact, simplified)
    assert report.unevaluable == []
