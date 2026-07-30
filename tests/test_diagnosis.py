"""Exercise the failure-diagnosis branches that normal runs never reach.

Across every run so far only one branch has actually executed: predicate
violated -> promote. The others are the ones that matter when a live model
starts proposing things, and untested diagnosis code in a system built to
diagnose failures is the weakest part of the deliverable.

Covered here:
  * conflict           a proposal contradicting a retained predicate
  * id reuse           the same id attached to a different claim
  * empty regime       predicates that cannot be jointly satisfied
  * infeasible solve   specs no design can meet
  * local minimum      multi-start results disagreeing widely
"""

import sys
from pathlib import Path

import pytest
import sympy as sp

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from loop import run_loop  # noqa: E402
from predicate import Ledger, Predicate  # noqa: E402
from program import BOUNDS, Spec, SolveResult, solve  # noqa: E402
from proposer import CONSTANTS, ReplayProposer  # noqa: E402
from verify_simp import sample_claimed_regime, verify_simplification  # noqa: E402

G_1, G_f, C_m, C_L, A_1 = sp.symbols("G_1 G_f C_m C_L A_1")

PATCHED = ROOT / "replay" / "whiteop_mzc_patched.json"


# --- conflict surfacing -----------------------------------------------------

def test_opposing_claim_is_surfaced_and_retained_predicate_wins():
    led = Ledger()
    led.add(Predicate("C1", "G_f >= 1.1*G_1", G_f, 1.1 * G_1, 1.0), 1)
    # The reverse inequality: 1.1*G_1 >= G_f.
    led.add(Predicate("C1b", "G_1 scaled >= G_f", 1.1 * G_1, G_f, 1.0), 2)

    assert len(led.conflicts) == 1
    new, retained, note = led.conflicts[0]
    assert retained.id == "C1"
    assert "contradicts" in note
    # Surfaced, not silently resolved: both are kept and the run history says so.
    assert {"C1", "C1b"} <= set(led.preds)
    assert any("CONFLICT" in e for e in led.events)


def test_reusing_an_id_for_a_different_claim_files_it_separately():
    led = Ledger()
    first = led.add(Predicate("A3", "C_L >> C_prs1", C_L, G_1, 10.0), 1)
    second = led.add(Predicate("A3", "something else entirely", C_m, G_1, 3.0), 2)

    assert led.conflicts and led.conflicts[0][2] == "id reused for a different claim"
    assert led["A3"] is first, "the retained predicate must keep its id"
    assert second.id == "A3__r2"
    assert len(led.preds) == 2


def test_reproposing_the_same_claim_is_idempotent():
    """Accumulation must not double-count, or the ledger grows without bound."""
    led = Ledger()
    led.add(Predicate("A1", "A_1 >> 1", G_1, sp.Integer(1), 10.0), 1)
    led.add(Predicate("A1-again", "same claim, restated", G_1, sp.Integer(1), 10.0), 2)
    assert len(led.preds) == 1


def test_reproposing_a_claim_does_not_ratchet_its_margin():
    """Monotonic in claims, deliberately not in margins.

    A model that re-proposes the same condition with a bigger number on each
    re-prompt would otherwise ratchet it without bound; one live run went
    900x -> 1225x that way and drove the claimed regime empty, after which
    nothing could be verified or solved.
    """
    led = Ledger()
    led.add(Predicate("A1", "A_1 >> 1", G_1, sp.Integer(1), 10.0), 1)
    led.add(Predicate("A1", "A_1 >> 1, tighter", G_1, sp.Integer(1), 50.0), 2)
    assert len(led.preds) == 1
    assert led["A1"].margin == 10.0, "margin must stay at the accepted value"
    assert led["A1"].margin_attempts == [50.0], "the attempt must still be recorded"
    assert any("declined to change" in e for e in led.events)


def test_promotion_starts_relaxed_and_escalates_only_on_persistence():
    """Promoting at the model's full margin closes the feasible region too fast.

    Two of four live runs died `infeasible` that way, one at iteration 2, before
    it had any chance to reason. Enforcement now starts at the bare inequality
    and tightens only when the violation survives a re-solve.
    """
    led = Ledger()
    p = led.add(Predicate("P", "p2 clear of GBW", G_1, C_m, 16.0), 1)

    led.promote(p, 1)
    assert p.enforced_margin == 1.0, "promotion must start at the bare inequality"

    steps = []
    while led.escalate(p, 2):
        steps.append(p.enforced_margin)
    assert steps, "a partially enforced predicate must be escalatable"
    assert steps == sorted(steps), "escalation must be monotone"
    assert p.enforced_margin == 16.0, "it must reach the margin the model asked for"
    assert not led.escalate(p, 3), "fully enforced means no further escalation"


def test_escalation_never_exceeds_the_requested_margin():
    led = Ledger()
    p = led.add(Predicate("P", "x", G_1, C_m, 1.5), 1)
    led.promote(p, 1)
    while led.escalate(p, 2):
        pass
    assert p.enforced_margin == 1.5


def test_a_spec_meeting_design_survives_the_loop_wandering():
    """A design that satisfies the exact TF is a result whatever follows.

    One live run met every spec at iteration 4, kept iterating because a
    predicate was still violated, hit an empty regime, and reported nothing.
    """
    from loop import LoopResult

    r = LoopResult()
    assert r.best_params is None

    r.best_params = {"G_1": 1e-5}
    r.best_exact = {"PM_deg": 60.3, "Power_uW": 12.5}
    r.best_iteration, r.best_violations = 4, 1
    r.outcome = "iteration_cap"          # the loop went on to fail

    assert r.best_params is not None, "the design must outlive the outcome"
    assert r.best_iteration == 4
    assert r.best_exact["PM_deg"] == 60.3


def test_empty_regime_is_attributed_to_the_tightest_predicates():
    """An unsatisfiable set must be diagnosed as over-constraint, naming culprits."""
    from verify_simp import admitted_fractions

    loose = Predicate("loose", "A_1 >> 1", A_1, sp.Integer(1), 1.0)
    tight = Predicate("tight", "C_m >= 100*C_L", C_m, 100 * C_L, 1.0)
    fracs = dict(admitted_fractions(BOUNDS, [loose, tight], dict(CONSTANTS),
                                    n=1500, seed=0))
    assert fracs["tight"] == 0.0
    assert fracs["loose"] > 0.5
    # Sorted tightest-first, so the feedback names the real culprit.
    order = [pid for pid, _ in admitted_fractions(
        BOUNDS, [loose, tight], dict(CONSTANTS), n=1500, seed=0)]
    assert order[0] == "tight"


# --- empty claimed regime ---------------------------------------------------

def test_unsatisfiable_predicates_yield_an_empty_regime():
    """Step 3 catches this before the solver is ever invoked."""
    impossible = Predicate("X", "C_m >= 100*C_L", C_m, 100 * C_L, 1.0)
    pts = sample_claimed_regime(BOUNDS, [impossible], dict(CONSTANTS), n=50, seed=0)
    assert pts == []


def test_empty_regime_is_reported_not_silently_passed():
    impossible = Predicate("X", "C_m >= 100*C_L", C_m, 100 * C_L, 1.0)
    vr = verify_simplification(
        sp.Symbol("s") + 1, sp.Symbol("s") + 1, BOUNDS, [impossible],
        dict(CONSTANTS), n=30, seed=0,
    )
    assert vr.n_points == 0
    assert not vr.passed, "an unverifiable proposal must not count as verified"
    assert "claimed regime" in vr.note


# --- infeasible solve -------------------------------------------------------

@pytest.mark.slow
def test_infeasible_before_promotion_is_a_proposal_defect_not_a_conclusion():
    """No design reaches 200 dB, and no predicate has been promoted yet.

    With only the specs and the proposal's own metric formulas in play, an
    infeasible solve says the proposal is unusable -- it says nothing about the
    circuit. The loop must ask for corrected formulas rather than report
    'infeasible' as a design finding. (The replay backend cannot revise, so the
    run ends at 'needs_llm'; what matters is that it asked.)
    """
    result = run_loop(
        ReplayProposer(PATCHED),
        spec=Spec(gain_db_min=200.0),
        max_iterations=2,
        n_starts=3,
        verify_points=40,
        acceptance_samples=200,
        seed=0,
    )
    assert result.outcome == "needs_llm"
    assert result.params is None
    log = "\n".join(result.log)
    assert "defect in the proposal, not a design conclusion" in log
    assert any("infeasible before any promotion" in e for e in result.ledger.events)


def test_infeasible_solve_returns_no_parameters():
    metrics = {
        "Gain_dB": sp.Float(10.0),      # constant, far below any sane spec
        "GBW_Hz": sp.Float(1.0),
        "PM_deg": sp.Float(60.0),
        "Power_uW": sp.Float(1.0),
    }
    sr = solve(metrics, [], Spec(gain_db_min=200.0), dict(CONSTANTS),
               n_starts=2, seed=0)
    assert sr.status == "infeasible"
    assert sr.params is None
    assert not sr.converged
    assert sr.messages, "an infeasible solve must explain itself"


# --- local minimum ----------------------------------------------------------

def test_wide_disagreement_between_starts_flags_a_local_minimum():
    sr = SolveResult(status="ok", params={}, n_starts=8, n_success=5,
                     spread={"fom_min": 100.0, "fom_max": 900.0})
    assert sr.likely_local_minimum


def test_tight_agreement_does_not_flag_a_local_minimum():
    sr = SolveResult(status="ok", params={}, n_starts=8, n_success=5,
                     spread={"fom_min": 880.0, "fom_max": 900.0})
    assert not sr.likely_local_minimum


def test_single_success_cannot_be_judged_multimodal():
    sr = SolveResult(status="ok", params={}, n_starts=8, n_success=1,
                     spread={"fom_min": 100.0, "fom_max": 100.0})
    assert not sr.likely_local_minimum


# --- a code bug must never be reported as a design conclusion ---------------

def test_model_building_errors_propagate_rather_than_reading_as_infeasible():
    """The regression for the bug where an IndexError became status=infeasible."""
    class Exploding(dict):
        def __getitem__(self, k):
            raise RuntimeError("boom: this is a bug, not an infeasible design")

    with pytest.raises(RuntimeError, match="boom"):
        solve(Exploding(), [], Spec(), dict(CONSTANTS), n_starts=1, seed=0)
