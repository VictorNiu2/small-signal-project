"""Tests for the tracked-decision layer and failure attribution."""

from pathlib import Path

import pytest
import sympy as sp

from wotrack.conditions import parse_condition
from wotrack.decisions import (
    Attribution,
    Decision,
    DecisionLog,
    DecisionStatus,
    DecisionType,
    attribute_failure,
)


# --- conditions -------------------------------------------------------------

def test_order_of_magnitude_needs_the_margin():
    c = parse_condition("C_L >> Cprs_1")  # default margin 10x
    assert c.evaluate({"C_L": 1e-11, "Cprs_1": 1e-13}).satisfied      # 100x
    assert not c.evaluate({"C_L": 1e-11, "Cprs_1": 5e-12}).satisfied  # 2x


def test_shift_operators_are_not_read_as_comparisons():
    assert parse_condition("a >> b").op == ">>"
    assert parse_condition("a > b").op == ">"
    assert parse_condition("a << b").op == "<<"


def test_slack_grades_a_condition():
    c = parse_condition("x >> y", margin=10.0)
    assert c.evaluate({"x": 100.0, "y": 1.0}).slack == pytest.approx(10.0)
    assert c.evaluate({"x": 1.0, "y": 1.0}).slack == pytest.approx(0.1)


def test_unresolved_symbols_are_unevaluable_not_violated():
    """The distinction the sweep depends on: missing data is not evidence."""
    res = parse_condition("b_1**2 >> 4*b_0*b_2").evaluate({"b_1": 3.0})
    assert not res.evaluable
    assert not res.satisfied


def test_condition_becomes_a_solvable_constraint():
    c = parse_condition("p_2 >> GBW", margin=2.0)
    assert c.as_optimizer_constraint() == "p_2 >= 2*(GBW)"


# --- the log ----------------------------------------------------------------

def test_approximation_without_a_condition_is_rejected():
    log = DecisionLog(design="x")
    with pytest.raises(ValueError, match="validity condition"):
        log.add(DecisionType.APPROXIMATION, choice="drop a term", reasoning="it is small")


def test_topology_needs_no_condition():
    log = DecisionLog(design="x")
    d = log.add(DecisionType.TOPOLOGY, choice="MZC", reasoning="lowest power")
    assert d.status is DecisionStatus.ACTIVE


def test_revision_retires_the_original_and_keeps_the_trail():
    log = DecisionLog(design="x")
    first = log.add(DecisionType.TOPOLOGY, choice="MZC", reasoning="two stages suffice")
    second = log.revise(first.id, choice="NMC", reasoning="needed a third stage for gain")

    assert log[first.id].status is DecisionStatus.RETIRED
    assert second.supersedes == first.id
    assert log.current_topology is second
    # The reason for the original choice survives as the diagnostic trail.
    assert "two stages suffice" in log[first.id].reasoning


def test_unevaluable_conditions_do_not_count_as_violations():
    log = DecisionLog(design="x")
    log.add(DecisionType.APPROXIMATION, choice="c", reasoning="r",
            validity_condition="b_1**2 >> 4*b_0*b_2")
    point = {"b_1": 3.0}  # b_0, b_2 unresolved
    assert log.violations(point) == []
    assert len(log.unevaluable(point)) == 1


def test_round_trip_through_json(tmp_path: Path):
    log = DecisionLog(design="MZC")
    log.add(DecisionType.TOPOLOGY, choice="MZC", reasoning="lowest power")
    log.add(DecisionType.APPROXIMATION, choice="dominant pole", reasoning="Miller splits",
            validity_condition="p_2 >> GBW", step=6)
    path = log.save(tmp_path / "log.json")

    back = DecisionLog.load(path)
    assert len(back) == 2
    assert back.current_topology.choice == "MZC"
    assert back.approximations()[0].condition.op == ">>"


# --- attribution ------------------------------------------------------------

def _log_with(condition: str) -> DecisionLog:
    log = DecisionLog(design="t")
    log.add(DecisionType.TOPOLOGY, choice="MZC", reasoning="two stages reach 60 dB cheaply")
    log.add(DecisionType.APPROXIMATION, choice="dominant pole", reasoning="Miller splitting",
            validity_condition=condition, step=6)
    return log


def test_violated_approximation_blocks_escalation_to_topology():
    log = _log_with("p_2 >> GBW")
    point = {"p_2": 1.0, "GBW": 1.0}  # ratio 1, needs 10
    att = attribute_failure(log, point, specs_met=False, solver_converged=True)
    assert att.cause == "approximation"
    assert "approx-01" in [d.id for d in att.offending]


def test_non_convergence_is_blamed_on_parameters_not_topology():
    log = _log_with("p_2 >> GBW")
    point = {"p_2": 1e3, "GBW": 1.0}  # condition holds
    att = attribute_failure(log, point, specs_met=False, solver_converged=False)
    assert att.cause == "parameters"


def test_topology_is_blamed_only_when_everything_else_checks_out():
    log = _log_with("p_2 >> GBW")
    point = {"p_2": 1e3, "GBW": 1.0}
    att = attribute_failure(log, point, specs_met=False, solver_converged=True)
    assert att.cause == "topology"
    assert "two stages reach 60 dB cheaply" in att.action


def test_meeting_spec_short_circuits():
    log = _log_with("p_2 >> GBW")
    att = attribute_failure(log, {"p_2": 1.0, "GBW": 1.0}, specs_met=True, solver_converged=True)
    assert att.cause == "met_spec"
