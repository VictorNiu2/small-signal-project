"""Engine-owned symbolic derivation: netlist -> exact transfer function.

This replaces White-Op steps 2-3 (LLM writes KCL in prose, then solves by
Cramer's rule in prose) with an Lcapy/SymPy solve, so that no part of the
mechanical algebra depends on the language model.

Sign convention
---------------
Lcapy and HSPICE disagree on the direction of a VCCS. In HSPICE,
``G1 out 0 in 0 gm`` *sinks* ``gm*V(in)`` out of ``out``, so a positive ``gm``
with a resistive load is an **inverting** stage (this is also what White-Op's
step-2 prompt tells the LLM). Lcapy's ``G`` *sources* that current into the
node instead. Every transconductance is therefore negated on translation; the
regression test against the published MZC transfer function pins this down.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Sequence

import sympy as sp
from lcapy import Circuit

from .spice import Netlist, parse_netlist

__all__ = [
    "TransferFunction",
    "to_lcapy_netlist",
    "derive_transfer_function",
    "canonicalise",
]

s = sp.Symbol("s")


def _lcapy_node(netlist: Netlist, node: str) -> str:
    """Lcapy requires the reference node to be literally ``0``."""
    return "0" if node == netlist.ground else node


def to_lcapy_netlist(netlist: Netlist, symbolic: bool = True) -> str:
    """Render a parsed netlist in Lcapy syntax.

    With ``symbolic=True`` every R/C takes an opaque symbol named after the
    element (``Rprs_1``, ``C_L``, ...), matching White-Op's "unbiased" step-3
    convention. With ``symbolic=False`` the design-variable expression from the
    netlist (``A_1/G_1``, ``G_2/6.28*5n``, ...) is substituted in directly.
    """
    lines: List[str] = []
    for el in netlist.elements:
        nodes = " ".join(_lcapy_node(netlist, n) for n in el.nodes)
        if el.kind == "G":
            # Negated: see the module docstring on sign conventions.
            value = sp.sstr(sp.expand(-el.value))
        elif symbolic:
            value = el.name
        else:
            value = sp.sstr(el.value)
        lines.append(f"{el.name} {nodes} {{{value}}}")
    return "\n".join(lines) + "\n"


@dataclass
class TransferFunction:
    """An exact, engine-derived transfer function ``H(s) = Vout/Vin``."""

    netlist_name: str
    expr: sp.Expr  # rational function of s
    numer: sp.Poly
    denom: sp.Poly
    lcapy_netlist: str

    @property
    def order(self) -> int:
        return self.denom.degree()

    @property
    def n_zeros(self) -> int:
        return self.numer.degree()

    def numer_coeffs(self) -> Dict[int, sp.Expr]:
        """Numerator coefficients keyed by power of ``s`` (``a_0``, ``a_1``, ...)."""
        return _coeff_dict(self.numer)

    def denom_coeffs(self) -> Dict[int, sp.Expr]:
        """Denominator coefficients keyed by power of ``s`` (``b_0``, ``b_1``, ...)."""
        return _coeff_dict(self.denom)

    def dc_gain(self) -> sp.Expr:
        return sp.simplify(self.numer_coeffs()[0] / self.denom_coeffs()[0])

    def subs(self, mapping: Dict[sp.Symbol, sp.Expr]) -> sp.Expr:
        return sp.together(self.expr.subs(mapping))

    def __str__(self) -> str:  # pragma: no cover - display helper
        a = self.numer_coeffs()
        b = self.denom_coeffs()
        parts = [f"{self.netlist_name}: H(s), order {self.order}, {self.n_zeros} zero(s)"]
        for k in sorted(a, reverse=True):
            parts.append(f"  a_{k} = {a[k]}")
        for k in sorted(b, reverse=True):
            parts.append(f"  b_{k} = {b[k]}")
        return "\n".join(parts)


def _coeff_dict(poly: sp.Poly) -> Dict[int, sp.Expr]:
    deg = poly.degree()
    return {deg - i: sp.expand(c) for i, c in enumerate(poly.all_coeffs())}


def canonicalise(expr: sp.Expr) -> sp.Expr:
    """Strip SymPy assumptions from every symbol, keying only on the name.

    Lcapy hands back symbols carrying assumptions (its ``s`` is not
    ``sympy.Symbol('s')``), and SymPy treats two symbols with the same name but
    different assumptions as distinct. Left alone that silently turns ``s`` into
    an opaque constant, so polynomials in ``s`` come out with degree 0 and no
    comparison against a hand-written reference can ever succeed.
    """
    return expr.subs({sym: sp.Symbol(sym.name) for sym in expr.free_symbols}, simultaneous=True)


def _normalise(expr: sp.Expr) -> tuple[sp.Poly, sp.Poly]:
    """Split a rational function of ``s`` into numerator/denominator polynomials."""
    num, den = sp.fraction(sp.cancel(sp.together(expr)))
    return sp.Poly(sp.expand(num), s), sp.Poly(sp.expand(den), s)


def derive_transfer_function(
    netlist: Netlist | str | Path,
    symbolic: bool = True,
    in_node: str | None = None,
    out_node: str | None = None,
) -> TransferFunction:
    """Derive the exact small-signal transfer function of *netlist*.

    No approximations are applied: this is the "unbiased" transfer function
    that White-Op's step 3 produces in prose.
    """
    if not isinstance(netlist, Netlist):
        netlist = parse_netlist(netlist)

    in_node = in_node or netlist.input_port
    out_node = out_node or netlist.output_port
    text = to_lcapy_netlist(netlist, symbolic=symbolic)

    cct = Circuit(text)
    H = cct.transfer(
        _lcapy_node(netlist, in_node),
        "0",
        _lcapy_node(netlist, out_node),
        "0",
    )
    expr = canonicalise(H.sympy)
    numer, denom = _normalise(expr)

    return TransferFunction(
        netlist_name=netlist.name,
        expr=sp.cancel(numer.as_expr() / denom.as_expr()),
        numer=numer,
        denom=denom,
        lcapy_netlist=text,
    )
