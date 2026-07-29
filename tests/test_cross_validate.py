"""Cross-validate the two independent derivation paths against each other.

`derive.raw_tf` (opaque-symbol substitution, VCCS handled by swapping N+/N-) and
`wotrack.engine` (element-named symbols, VCCS handled by negating gm) were
written separately and take different routes to the same transfer function.
Agreement between them, plus `check_mzc.py`'s match against the published
coefficients, is what licenses treating the exact TF as ground truth.
"""

import sys
from pathlib import Path

import pytest
import sympy as sp

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from derive import raw_tf  # noqa: E402
from paths import netlist  # noqa: E402
from wotrack import derive_transfer_function, parse_netlist  # noqa: E402

TOPOLOGIES = ["SMC", "SMCNR", "MZC", "NMC", "NMCNR", "MNMC", "NGCC", "NMCF", "DFCFC"]


@pytest.mark.parametrize("name", TOPOLOGIES)
def test_two_derivations_agree(name):
    path = netlist(name)

    num, den, s_theirs, _ = raw_tf(path)
    theirs = sp.cancel(sp.together(num / den))
    theirs = theirs.subs({s_theirs: sp.Symbol("s")})
    # Their path substitutes design variables in; ours keeps element symbols.
    nl = parse_netlist(path)
    ours = sp.cancel(derive_transfer_function(nl).expr.subs(nl.substitutions()))

    diff = sp.cancel(sp.together(theirs - ours))
    assert diff == 0, f"{name}: derivations disagree by {diff}"


def test_vccs_sign_agrees_on_the_miller_term():
    """The trap: an odd number of transconductances flips sign if this is wrong."""
    num, den, s, _ = raw_tf(netlist("MZC"))
    G_2, C_m = sp.symbols("G_2 C_m")
    b1 = sp.Poly(sp.expand(den), s).all_coeffs()[1]
    # Pole splitting must enter b_1 with a positive G_2*C_m term. The coefficient
    # is symbolic in the gains, so evaluate it at a representative positive point.
    coeff = sp.expand(b1).coeff(C_m).coeff(G_2)
    A_1, A_2, A_f = sp.symbols("A_1 A_2 A_f")
    assert float(coeff.subs({A_1: 60.0, A_2: 40.0, A_f: 40.0})) > 0
