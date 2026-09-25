"""Controls for the acceptance criterion.

An acceptance test that can never return True would report "not passed" forever
and look like a meaningful negative result. These tests pin both directions:
a predicate that genuinely separates |p_2| from the unity-gain frequency must be
recognised, and one that plainly does not must be rejected.
"""

import sys
from pathlib import Path

import pytest
import sympy as sp
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from acceptance import Separation  # noqa: E402
from derive import raw_tf  # noqa: E402
from paths import netlist  # noqa: E402
from predicate import Predicate  # noqa: E402
from program import BOUNDS  # noqa: E402
from proposer import CONSTANTS  # noqa: E402

G_1, G_2, G_f, A_1, C_m, C_L, omega_t = sp.symbols(
    "G_1 G_2 G_f A_1 C_m C_L omega_t"
)


@pytest.fixture(scope="module")
def sep():
    # 900 rather than 500: the criterion requires a predicate to admit a real
    # fraction of the space before its separation is judged, and the canonical
    # constraint admits ~6%, which is too few points to clear the floor at 500.
    num, den, s, _ = raw_tf(netlist("MZC"))
    return Separation(num, den, s, BOUNDS, CONSTANTS, n=900, seed=3)


def test_design_space_reaches_the_bad_corner(sep):
    """If the bounds alone kept |p_2| outside f_unity, the test would be vacuous."""
    assert sep.min_free < 1.0


def test_positive_control_a_real_separation_is_recognised(sep):
    """|p_2| >= 2*w_GBW, written in the design variables, must be detected."""
    p2 = G_2 * C_m / (C_L * (C_m + G_2 / omega_t))     # rad/s
    w_gbw = G_1 / C_m                                   # rad/s
    p = Predicate("CTRL+", "|p_2| >= 2 * unity-gain frequency", p2, w_gbw, 2.0, "control")
    r = sep.grade(p)
    assert r.n_held >= 20, f"control predicate admitted too few designs: {r}"
    assert r.separates, f"acceptance test failed to recognise a real separation: {r}"


def test_negative_control_a_gain_bound_is_not_a_separation(sep):
    """A_1 >= 10 says nothing about where the non-dominant pole sits."""
    r = sep.grade(Predicate("CTRL-", "A_1 >> 1", A_1, sp.Integer(1), 10.0, "control"))
    assert not r.separates, f"acceptance test wrongly credited a gain bound: {r}"


def test_whiteop_predicates_do_not_separate(sep):
    """The finding this build exists to establish, stated as a test.

    None of White-Op's stated MZC conditions bounds |p_2| against the unity-gain
    frequency, which is why its optimizer could walk to a 6-degree design.
    """
    R_L, A_2, A_f = sp.symbols("R_L A_2 A_f")
    whiteop = [
        Predicate("A1", "A_1 >> 1", A_1, sp.Integer(1), 10.0),
        Predicate("A2", "C_m floor", C_m, G_1 * C_L / (A_1 * G_2), 1.0),
        Predicate("A3", "C_L >> C_prs1", C_L, G_2 / omega_t, 10.0),
        Predicate(
            "B1", "real separated poles",
            (G_2 * C_m) ** 2,
            4 * (G_1 / A_1) * (G_2 / A_2 + G_f / A_f + 1 / R_L) * C_L * (C_m + G_2 / omega_t),
            1.0,
        ),
        Predicate("C1", "LHP zero", G_f, 1.1 * G_1, 1.0),
    ]
    reports = [sep.grade(p) for p in whiteop]
    assert not any(r.separates for r in reports), (
        "expected none of White-Op's conditions to separate |p_2| from GBW; got "
        + ", ".join(str(r) for r in reports if r.separates)
    )


def test_joint_guard_is_graded_as_a_conjunction():
    """Two individually weak conditions can jointly exclude every bad design."""
    synthetic = Separation.__new__(Separation)
    synthetic.ratio = np.r_[np.full(60, 1.5), np.full(40, 0.5)]
    synthetic.exact_ratio = np.r_[np.full(60, 1.25), np.full(40, 0.4)]
    synthetic.exact_spec = np.r_[np.ones(30, dtype=bool), np.zeros(70, dtype=bool)]
    synthetic.valid = np.ones(100, dtype=bool)
    synthetic.min_free = 0.5
    synthetic.min_exact_free = 0.4
    masks = {
        "A": np.r_[np.ones(80, dtype=bool), np.zeros(20, dtype=bool)],
        "B": np.r_[np.ones(60, dtype=bool), np.zeros(20, dtype=bool),
                     np.ones(20, dtype=bool)],
    }
    synthetic._holds = lambda p: masks[p.id]
    a = Predicate("A", "first", G_1, G_2)
    b = Predicate("B", "second", G_1, G_2)
    assert not synthetic.grade(a).separates
    assert not synthetic.grade(b).separates
    joint = synthetic.grade_all([a, b])
    assert joint.separates
    assert joint.n_held == 60
    assert joint.n_exact_spec_held == 30
    assert joint.min_exact_spec_held == 1.25
