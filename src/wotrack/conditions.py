"""Checkable validity conditions.

An approximation is only trustworthy inside a region of the design space, and
White-Op's failure mode is that this region is stated in prose ("assuming the
second pole is far beyond the unity-gain frequency") and then never enforced.
Here a condition is a first-class object that can be *evaluated at a design
point* and *handed to the optimizer as a constraint*.

The condition language is deliberately tiny::

    gm2*ro2 >> 1
    Abs(p2) >> GBW
    C_L >> Cprs_1
    PM > 45

``>>`` and ``<<`` are order-of-magnitude claims, not SymPy relations: ``A >> B``
holds when ``|A|/|B| >= margin`` (default 10). That ratio is what makes a
condition *gradable* rather than merely true/false — a condition sitting at
ratio 1.2 is the one the sweep should be suspicious of.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from typing import Dict, Mapping, Sequence

import sympy as sp

__all__ = ["Condition", "ConditionResult", "parse_condition", "DEFAULT_MARGIN"]

DEFAULT_MARGIN = 10.0

# Longest operators first so '>>' is not read as '>'.
_OPS = (">>", "<<", ">=", "<=", "==", ">", "<")
_OP_RE = re.compile(r"(>>|<<|>=|<=|==|>|<)")


@dataclass(frozen=True)
class ConditionResult:
    """Outcome of evaluating a :class:`Condition` at one design point."""

    condition: "Condition"
    satisfied: bool
    ratio: float
    """How comfortably the condition holds.

    For ``>>``/``<<`` this is ``|strong|/|weak|``, so it must reach ``margin``.
    For ordinary comparisons it is the same ratio but only needs to exceed 1.
    ``inf`` means the weak side evaluated to zero; ``nan`` means the point could
    not be evaluated.
    """
    lhs_value: float
    rhs_value: float
    evaluable: bool = True
    """False when the point left symbols unresolved or produced inf/nan.

    A condition that could not be evaluated is *not* evidence of anything.
    Folding it in with genuine violations would let an unevaluable condition
    "explain" every divergence in a sweep and silently disable the detector.
    """

    @property
    def slack(self) -> float:
        """``ratio / threshold``: >= 1 when satisfied, < 1 when violated."""
        thr = self.condition.margin if self.condition.op in (">>", "<<") else 1.0
        if thr == 0 or math.isnan(self.ratio):
            return float("nan")
        return self.ratio / thr

    def __str__(self) -> str:  # pragma: no cover - display helper
        mark = "ok" if self.satisfied else "VIOLATED"
        return f"[{mark}] {self.condition.text}  (ratio {self.ratio:.3g})"


@dataclass(frozen=True)
class Condition:
    """A single checkable claim about a design point."""

    lhs: sp.Expr
    op: str
    rhs: sp.Expr
    text: str
    margin: float = DEFAULT_MARGIN

    @property
    def free_symbols(self) -> set[sp.Symbol]:
        return set(self.lhs.free_symbols) | set(self.rhs.free_symbols)

    def evaluate(self, point: Mapping[sp.Symbol | str, float]) -> ConditionResult:
        """Check this condition at a design point.

        *point* maps symbols (or their names) to numeric values. Symbols that
        stay unresolved make the result ``nan`` rather than raising, so a sweep
        can report "not evaluable here" instead of dying.
        """
        subs = {sp.Symbol(str(k)): v for k, v in point.items()}
        try:
            lv = float(sp.N(self.lhs.subs(subs)))
            rv = float(sp.N(self.rhs.subs(subs)))
        except (TypeError, ValueError):
            nan = float("nan")
            return ConditionResult(self, False, nan, nan, nan, evaluable=False)

        if not (math.isfinite(lv) and math.isfinite(rv)):
            nan = float("nan")
            return ConditionResult(self, False, nan, lv, rv, evaluable=False)

        if self.op == ">>":
            ratio = abs(lv) / abs(rv) if rv != 0 else float("inf")
            ok = ratio >= self.margin
        elif self.op == "<<":
            ratio = abs(rv) / abs(lv) if lv != 0 else float("inf")
            ok = ratio >= self.margin
        elif self.op in (">", ">="):
            ratio = abs(lv) / abs(rv) if rv != 0 else float("inf")
            ok = lv > rv if self.op == ">" else lv >= rv
        elif self.op in ("<", "<="):
            ratio = abs(rv) / abs(lv) if lv != 0 else float("inf")
            ok = lv < rv if self.op == "<" else lv <= rv
        else:  # '=='
            ratio = 1.0 if lv == rv else 0.0
            ok = lv == rv
        return ConditionResult(self, bool(ok), float(ratio), lv, rv)

    def as_optimizer_constraint(self) -> str:
        """Render as an inequality suitable for a GEKKO/IPOPT constraint.

        ``A >> B`` becomes the concrete, solvable ``A >= margin*B``. This is the
        step that turns a stated approximation into something the sizing solve
        is actually obliged to respect.
        """
        lhs, rhs = sp.sstr(self.lhs), sp.sstr(self.rhs)
        if self.op == ">>":
            return f"{lhs} >= {self.margin:g}*({rhs})"
        if self.op == "<<":
            return f"{self.margin:g}*({lhs}) <= {rhs}"
        return f"{lhs} {self.op} {rhs}"

    def __str__(self) -> str:  # pragma: no cover - display helper
        return self.text


def parse_condition(text: str, margin: float = DEFAULT_MARGIN) -> Condition:
    """Parse ``"Abs(p2) >> GBW"`` into a :class:`Condition`."""
    text = text.strip()
    m = _OP_RE.search(text)
    if m is None:
        raise ValueError(f"no comparison operator in condition: {text!r}")
    op = m.group(1)
    lhs_text, rhs_text = text[: m.start()], text[m.end() :]
    if not lhs_text.strip() or not rhs_text.strip():
        raise ValueError(f"condition is missing a side: {text!r}")
    return Condition(
        lhs=sp.sympify(lhs_text.strip()),
        op=op,
        rhs=sp.sympify(rhs_text.strip()),
        text=text,
        margin=margin,
    )
