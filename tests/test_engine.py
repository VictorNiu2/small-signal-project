"""Stage 1 acceptance tests: the engine owns the derivation, and it is right."""

from pathlib import Path

import pytest
import sympy as sp

from wotrack import derive_transfer_function, parse_netlist, parse_spice_expr
from wotrack.spice import spice_number

from reference_mzc import H_PAPER

EXAMPLES = Path(__file__).resolve().parents[1] / "external" / "whiteop_examples"
TOPOLOGIES = ["SMC", "SMCNR", "MZC", "NMC", "NMCNR", "MNMC", "NGCC", "NMCF", "DFCFC"]

s = sp.Symbol("s")


# --- netlist parsing --------------------------------------------------------

@pytest.mark.parametrize(
    "text, expected",
    [("10p", 1e-11), ("10Meg", 1e7), ("5n", 5e-9), ("1", 1.0), ("2.5u", 2.5e-6)],
)
def test_spice_number(text, expected):
    assert spice_number(text) == pytest.approx(expected)


def test_expr_keeps_identifiers_with_digits_intact():
    # 'A_1/G_1' must not have its trailing digits eaten by the number scanner.
    expr = parse_spice_expr("A_1/G_1")
    assert expr == sp.Symbol("A_1") / sp.Symbol("G_1")


def test_expr_suffix_and_left_to_right_precedence():
    # SPICE evaluates 'G_2/6.28*5n' as (G_2/6.28)*5e-9, i.e. Cprs = G_next/omega_t.
    expr = parse_spice_expr("G_2/6.28*5n")
    assert sp.simplify(expr - sp.Symbol("G_2") / 6.28 * 5e-9) == 0


def test_mzc_netlist_structure():
    nl = parse_netlist(EXAMPLES / "MZC.sp")
    assert nl.ports == ["NodeInput", "NodeOutput", "NodeGround"]
    assert {e.name for e in nl.elements} == {
        "G_1", "Rprs_1", "Cprs_1", "G_2", "Rprs_2",
        "C_L", "R_L", "C_m", "G_f", "Rprs_f",
    }
    # The feedforward stage carries its sign in the netlist value, not the name.
    assert nl["G_f"].value == -sp.Symbol("G_f")
    assert nl["G_2"].value == sp.Symbol("G_2")


# --- the headline claim -----------------------------------------------------

def test_mzc_matches_published_transfer_function():
    """H_engine - H_paper == 0, exactly, with no approximation."""
    tf = derive_transfer_function(EXAMPLES / "MZC.sp")
    diff = sp.cancel(sp.together(tf.expr - H_PAPER))
    assert diff == 0, f"engine and paper disagree: {diff}"


def test_mzc_coefficients_match_termwise():
    """Not just equal as a ratio - the same normalised coefficients."""
    tf = derive_transfer_function(EXAMPLES / "MZC.sp")
    pn, pd = sp.fraction(sp.cancel(sp.together(H_PAPER)))
    ref_n, ref_d = sp.Poly(pn, s), sp.Poly(pd, s)

    # Compare up to a single common scale factor free of s.
    scale = sp.cancel(tf.denom.all_coeffs()[0] / ref_d.all_coeffs()[0])
    assert sp.simplify(scale.diff(s)) == 0

    for got, ref in zip(tf.numer.all_coeffs(), ref_n.all_coeffs()):
        assert sp.simplify(got - scale * ref) == 0
    for got, ref in zip(tf.denom.all_coeffs(), ref_d.all_coeffs()):
        assert sp.simplify(got - scale * ref) == 0


def test_mzc_shape():
    tf = derive_transfer_function(EXAMPLES / "MZC.sp")
    assert tf.order == 2
    assert tf.n_zeros == 1


# --- sign convention regression --------------------------------------------

def test_vccs_sign_matches_spice_not_lcapy():
    """A bare positive gm into a resistive load is an inverting stage.

    Two such stages cascade to a *positive* DC gain. If the VCCS sign were
    taken from Lcapy's convention instead of SPICE's, SMC's DC gain would come
    out negative and the Miller term in b_1 would flip sign.
    """
    nl = parse_netlist(EXAMPLES / "SMC.sp")
    tf = derive_transfer_function(nl)

    G_1, G_2, Rprs_1, Rprs_2, R_L = sp.symbols("G_1 G_2 Rprs_1 Rprs_2 R_L")
    # A_v = (g_m1 * R_prs1) * (g_m2 * (R_prs2 || R_L)), positive.
    expected = (G_1 * Rprs_1) * (G_2 * (Rprs_2 * R_L) / (Rprs_2 + R_L))
    assert sp.cancel(tf.dc_gain() - expected) == 0


def test_miller_term_sign_in_denominator():
    """The pole-splitting term in b_1 is +G_2*C_m, not -G_2*C_m."""
    tf = derive_transfer_function(EXAMPLES / "MZC.sp")
    G_2, C_m = sp.symbols("G_2 C_m")
    b_1 = tf.denom_coeffs()[1]
    b_0 = tf.denom_coeffs()[0]
    # b_1 carries the engine's common scale factor; compare against b_0's.
    Rprs_1, Rprs_2, Rprs_f, R_L = sp.symbols("Rprs_1 Rprs_2 Rprs_f R_L")
    scale = Rprs_1 * Rprs_2 * Rprs_f * R_L
    assert sp.expand(b_1 / scale).coeff(C_m).coeff(G_2) == 1


# --- all nine topologies ----------------------------------------------------

@pytest.mark.parametrize("name", TOPOLOGIES)
def test_every_topology_derives(name):
    tf = derive_transfer_function(EXAMPLES / f"{name}.sp")
    assert tf.order >= 2
    assert tf.denom_coeffs()[0] != 0
    assert tf.dc_gain() != 0
