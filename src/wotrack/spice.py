"""Parser for White-Op's behavioral-level HSPICE netlists.

Handles the subset used by ``white_op/examples/tcasi2000/*.sp``: a single
``.subckt`` containing resistors, capacitors and VCCS (``G``) elements whose
values are either SPICE numbers (``10p``, ``10Meg``) or quoted expressions over
design variables (``'A_1/G_1'``, ``'G_2/6.28*5n'``, ``'-G_f'``).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Sequence, Tuple

import sympy as sp

__all__ = ["Element", "Netlist", "parse_netlist", "parse_spice_expr", "spice_number"]


# --- SPICE numeric literals -------------------------------------------------

_SUFFIXES = {
    "t": 1e12,
    "g": 1e9,
    "meg": 1e6,
    "k": 1e3,
    "mil": 25.4e-6,
    "m": 1e-3,
    "u": 1e-6,
    "n": 1e-9,
    "p": 1e-12,
    "f": 1e-15,
}

# A number must not be glued to an identifier on either side, otherwise the
# trailing digits of names like ``A_1`` or ``Rprs_2_out`` would be swallowed.
# Longer suffixes are listed first so ``10Meg`` does not parse as ``10m``.
_NUMBER_RE = re.compile(
    r"(?<![A-Za-z0-9_.])"
    r"(\d+\.?\d*(?:[eE][-+]?\d+)?)"
    r"(meg|mil|[tgkmunpf])?"
    r"(?![A-Za-z0-9_])",
    re.IGNORECASE,
)

_IDENT_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


def spice_number(text: str) -> float:
    """Convert a single SPICE literal such as ``10p`` or ``10Meg`` to a float."""
    m = _NUMBER_RE.fullmatch(text.strip())
    if m is None:
        raise ValueError(f"not a SPICE number: {text!r}")
    mantissa, suffix = m.group(1), m.group(2)
    scale = _SUFFIXES[suffix.lower()] if suffix else 1.0
    return float(mantissa) * scale


def _expand_numbers(text: str) -> str:
    """Rewrite SPICE literals inside an expression to plain float literals."""

    def repl(m: re.Match) -> str:
        mantissa, suffix = m.group(1), m.group(2)
        if not suffix:
            return mantissa
        return repr(float(mantissa) * _SUFFIXES[suffix.lower()])

    return _NUMBER_RE.sub(repl, text)


def parse_spice_expr(text: str) -> sp.Expr:
    """Parse a SPICE value expression into a SymPy expression.

    Every identifier becomes a plain :class:`~sympy.Symbol`, shadowing SymPy's
    own names so that e.g. an ``E`` or ``I`` in a netlist stays a variable.
    Operator precedence is SymPy's, which matches SPICE for these netlists:
    ``G_2/6.28*5n`` evaluates left-to-right as ``(G_2/6.28)*5e-9``.
    """
    body = _expand_numbers(text.strip().strip("'\""))
    local = {name: sp.Symbol(name) for name in set(_IDENT_RE.findall(body))}
    return sp.sympify(body, locals=local)


# --- Netlist model ----------------------------------------------------------

_KINDS = {"R": "R", "C": "C", "G": "G"}
_N_NODES = {"R": 2, "C": 2, "G": 4}


@dataclass(frozen=True)
class Element:
    """One netlist element."""

    name: str
    kind: str  # 'R', 'C' or 'G'
    nodes: Tuple[str, ...]  # (n+, n-) or (n+, n-, nc+, nc-)
    raw_value: str  # value text exactly as written
    value: sp.Expr  # parsed value expression over design variables

    @property
    def symbol(self) -> sp.Symbol:
        """The element-named symbol used in the *unbiased* transfer function.

        White-Op's step 3 keeps ``Rprs_1``/``Cprs_1``/``C_L`` as opaque symbols
        rather than substituting ``A_1/G_1`` etc.; this is that symbol.
        """
        return sp.Symbol(self.name)


@dataclass
class Netlist:
    """A parsed behavioral-level subcircuit."""

    name: str
    ports: List[str]
    elements: List[Element]
    ground: str = "NodeGround"
    source: Path | None = None
    comments: List[str] = field(default_factory=list)

    def __getitem__(self, name: str) -> Element:
        for el in self.elements:
            if el.name == name:
                return el
        raise KeyError(name)

    def of_kind(self, kind: str) -> List[Element]:
        return [el for el in self.elements if el.kind == kind]

    @property
    def nodes(self) -> List[str]:
        seen: List[str] = []
        for el in self.elements:
            for n in el.nodes:
                if n not in seen:
                    seen.append(n)
        return seen

    @property
    def input_port(self) -> str:
        return self.ports[0]

    @property
    def output_port(self) -> str:
        return self.ports[1]

    def substitutions(self) -> Dict[sp.Symbol, sp.Expr]:
        """Map each R/C element symbol to its design-variable expression.

        This is the bridge from the unbiased transfer function (in ``Rprs_1``,
        ``Cprs_1``, ``C_L``, ...) to the actual free variables (``A_1``, ``G_1``,
        ``C_m``, ...). ``G`` elements are excluded: their values already *are*
        the design variables, up to the sign that encodes stage polarity.
        """
        return {el.symbol: el.value for el in self.elements if el.kind in ("R", "C")}

    def design_variables(self) -> List[sp.Symbol]:
        """Free symbols remaining after :meth:`substitutions` is applied."""
        free: set[sp.Symbol] = set()
        for el in self.elements:
            if el.kind == "G":
                free |= el.value.free_symbols
            else:
                free |= el.value.free_symbols
        return sorted(free, key=lambda x: x.name)


def parse_netlist(path: str | Path, ground: str = "NodeGround") -> Netlist:
    """Parse a behavioral-level HSPICE netlist file."""
    path = Path(path)
    name = path.stem
    ports: List[str] = []
    elements: List[Element] = []
    comments: List[str] = []

    for lineno, raw in enumerate(path.read_text().splitlines(), start=1):
        line = raw.strip()
        if not line:
            continue
        if line.startswith("*"):
            comments.append(line.lstrip("* ").strip())
            continue
        low = line.lower()
        if low.startswith(".subckt"):
            fields = line.split()
            name = fields[1]
            ports = fields[2:]
            continue
        if low.startswith(".ends") or low.startswith(".end"):
            continue
        if line.startswith("."):
            continue  # other directives are not part of the small-signal model

        fields = line.split()
        el_name = fields[0]
        kind = _KINDS.get(el_name[0].upper())
        if kind is None:
            raise ValueError(f"{path}:{lineno}: unsupported element {el_name!r}")

        n_nodes = _N_NODES[kind]
        nodes = tuple(fields[1 : 1 + n_nodes])
        value_text = " ".join(fields[1 + n_nodes :])
        if not value_text:
            raise ValueError(f"{path}:{lineno}: element {el_name!r} has no value")

        elements.append(
            Element(
                name=el_name,
                kind=kind,
                nodes=nodes,
                raw_value=value_text,
                value=parse_spice_expr(value_text),
            )
        )

    if not elements:
        raise ValueError(f"{path}: no elements found")

    return Netlist(
        name=name,
        ports=ports,
        elements=elements,
        ground=ground,
        source=path,
        comments=comments,
    )


def parse_all(directory: str | Path) -> Dict[str, Netlist]:
    """Parse every ``*.sp`` netlist in *directory*, keyed by file stem."""
    directory = Path(directory)
    out: Dict[str, Netlist] = {}
    for p in sorted(directory.glob("*.sp")):
        out[p.stem] = parse_netlist(p)
    return out
