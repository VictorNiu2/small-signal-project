"""The decision log: design intent as revisable, first-class objects.

White-Op threads its state as a linear chat transcript, so every iteration
re-reasons from scratch and nothing records *why* a topology or an approximation
was chosen. This module stores each such choice as an object with an id, a
rationale, and — for approximations — a machine-checkable validity condition, so
that step 9 can revise a decision instead of re-deriving one.

The disambiguation rule this exists to serve: a spec miss is caused by bad
parameters, a bad approximation, or an infeasible topology. Escalate to a
topology change *only* when every tracked condition still holds and the solve
converged and the specs still miss.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence

import sympy as sp

from .conditions import Condition, ConditionResult, parse_condition

__all__ = [
    "DecisionType",
    "DecisionStatus",
    "Decision",
    "DecisionLog",
    "Attribution",
    "attribute_failure",
]


class DecisionType(str, Enum):
    TOPOLOGY = "topology"
    APPROXIMATION = "approximation"


class DecisionStatus(str, Enum):
    PROPOSED = "proposed"
    ACTIVE = "active"
    VIOLATED = "violated"
    ENFORCED = "enforced"
    """Condition was violated and has since been added as an optimizer constraint."""
    RETIRED = "retired"
    """Superseded by a revision; kept for the diagnostic trail."""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@dataclass
class Decision:
    """One tracked design decision."""

    id: str
    type: DecisionType
    choice: str
    reasoning: str
    validity_condition: Optional[str] = None
    status: DecisionStatus = DecisionStatus.PROPOSED
    step: Optional[int] = None
    """Which White-Op step produced it (1 for topology, 4-6 for approximations)."""
    iteration: int = 0
    margin: float = 10.0
    supersedes: Optional[str] = None
    created_at: str = field(default_factory=_now)
    history: List[Dict[str, Any]] = field(default_factory=list)
    """Append-only record of status changes, each with a reason."""

    def __post_init__(self) -> None:
        self.type = DecisionType(self.type)
        self.status = DecisionStatus(self.status)
        if self.type is DecisionType.APPROXIMATION and not self.validity_condition:
            raise ValueError(
                f"approximation {self.id!r} has no validity condition; "
                "an untracked approximation is exactly what this log exists to prevent"
            )

    @property
    def condition(self) -> Optional[Condition]:
        if not self.validity_condition:
            return None
        return parse_condition(self.validity_condition, margin=self.margin)

    def check(self, point: Mapping[sp.Symbol | str, float]) -> Optional[ConditionResult]:
        """Evaluate this decision's condition at a solved design point."""
        cond = self.condition
        return None if cond is None else cond.evaluate(point)

    def set_status(self, status: DecisionStatus, reason: str) -> None:
        self.history.append(
            {"at": _now(), "from": self.status.value, "to": DecisionStatus(status).value, "reason": reason}
        )
        self.status = DecisionStatus(status)

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        d["type"] = self.type.value
        d["status"] = self.status.value
        return d


@dataclass
class DecisionLog:
    """An ordered, persistent collection of :class:`Decision` objects."""

    design: str = ""
    decisions: List[Decision] = field(default_factory=list)
    iteration: int = 0

    # --- construction -------------------------------------------------

    def add(
        self,
        type: DecisionType | str,
        choice: str,
        reasoning: str,
        validity_condition: Optional[str] = None,
        step: Optional[int] = None,
        id: Optional[str] = None,
        margin: float = 10.0,
        supersedes: Optional[str] = None,
    ) -> Decision:
        type = DecisionType(type)
        if id is None:
            prefix = "topo" if type is DecisionType.TOPOLOGY else "approx"
            n = sum(1 for d in self.decisions if d.type is type) + 1
            id = f"{prefix}-{n:02d}"
        d = Decision(
            id=id,
            type=type,
            choice=choice,
            reasoning=reasoning,
            validity_condition=validity_condition,
            step=step,
            iteration=self.iteration,
            margin=margin,
            supersedes=supersedes,
        )
        d.set_status(DecisionStatus.ACTIVE, "recorded")
        self.decisions.append(d)
        return d

    def revise(self, decision_id: str, choice: str, reasoning: str, **kw) -> Decision:
        """Supersede a decision, keeping the original for the diagnostic trail."""
        old = self[decision_id]
        old.set_status(DecisionStatus.RETIRED, f"superseded: {reasoning}")
        return self.add(
            type=old.type,
            choice=choice,
            reasoning=reasoning,
            validity_condition=kw.pop("validity_condition", old.validity_condition),
            step=kw.pop("step", old.step),
            margin=kw.pop("margin", old.margin),
            supersedes=old.id,
            **kw,
        )

    # --- access -------------------------------------------------------

    def __getitem__(self, decision_id: str) -> Decision:
        for d in self.decisions:
            if d.id == decision_id:
                return d
        raise KeyError(decision_id)

    def __iter__(self):
        return iter(self.decisions)

    def __len__(self) -> int:
        return len(self.decisions)

    def of_type(self, type: DecisionType | str) -> List[Decision]:
        type = DecisionType(type)
        return [d for d in self.decisions if d.type is type]

    def live(self) -> List[Decision]:
        """Decisions still in force (not retired)."""
        return [d for d in self.decisions if d.status is not DecisionStatus.RETIRED]

    @property
    def current_topology(self) -> Optional[Decision]:
        topo = [d for d in self.of_type(DecisionType.TOPOLOGY) if d.status is not DecisionStatus.RETIRED]
        return topo[-1] if topo else None

    def approximations(self) -> List[Decision]:
        return [d for d in self.live() if d.type is DecisionType.APPROXIMATION]

    # --- checking -----------------------------------------------------

    def check_all(
        self, point: Mapping[sp.Symbol | str, float]
    ) -> List[tuple[Decision, ConditionResult]]:
        """Plug a solved design point back into every tracked condition."""
        out = []
        for d in self.approximations():
            res = d.check(point)
            if res is not None:
                out.append((d, res))
        return out

    def violations(
        self, point: Mapping[sp.Symbol | str, float]
    ) -> List[tuple[Decision, ConditionResult]]:
        """Genuinely violated conditions, worst (smallest slack) first.

        Conditions that could not be evaluated here are excluded: they are
        missing information, not evidence of a broken approximation.
        """
        bad = [(d, r) for d, r in self.check_all(point) if r.evaluable and not r.satisfied]
        return sorted(bad, key=lambda dr: dr[1].slack)

    def unevaluable(
        self, point: Mapping[sp.Symbol | str, float]
    ) -> List[tuple[Decision, ConditionResult]]:
        """Conditions whose symbols this point does not resolve."""
        return [(d, r) for d, r in self.check_all(point) if not r.evaluable]

    def mark_violations(self, point: Mapping[sp.Symbol | str, float]) -> List[Decision]:
        """Update statuses from a design point; returns the newly-violated set."""
        newly: List[Decision] = []
        for d, res in self.violations(point):
            if d.status in (DecisionStatus.ACTIVE, DecisionStatus.PROPOSED):
                d.set_status(
                    DecisionStatus.VIOLATED,
                    f"condition {d.validity_condition!r} failed at solved point "
                    f"(ratio {res.ratio:.3g}, needs {d.margin:g})",
                )
                newly.append(d)
        return newly

    # --- persistence --------------------------------------------------

    def to_json(self, indent: int = 2) -> str:
        return json.dumps(
            {
                "design": self.design,
                "iteration": self.iteration,
                "decisions": [d.to_dict() for d in self.decisions],
            },
            indent=indent,
        )

    def save(self, path: str | Path) -> Path:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(self.to_json(), encoding="utf-8")
        return path

    @classmethod
    def load(cls, path: str | Path) -> "DecisionLog":
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
        log = cls(design=raw.get("design", ""), iteration=raw.get("iteration", 0))
        for d in raw["decisions"]:
            log.decisions.append(Decision(**d))
        return log

    def to_markdown(self) -> str:
        lines = [f"# Decision log — {self.design or 'unnamed design'}", ""]
        lines.append(f"Iteration {self.iteration}, {len(self.decisions)} decision(s).")
        lines.append("")
        for kind, title in ((DecisionType.TOPOLOGY, "Topology"), (DecisionType.APPROXIMATION, "Approximations")):
            ds = self.of_type(kind)
            if not ds:
                continue
            lines.append(f"## {title}")
            lines.append("")
            for d in ds:
                lines.append(f"### `{d.id}` — {d.choice}  *({d.status.value})*")
                lines.append("")
                lines.append(f"- **Reasoning**: {d.reasoning}")
                if d.validity_condition:
                    lines.append(f"- **Valid when**: `{d.validity_condition}` (margin {d.margin:g}x)")
                    lines.append(f"- **As a constraint**: `{d.condition.as_optimizer_constraint()}`")
                if d.step is not None:
                    lines.append(f"- **From step**: {d.step}")
                if d.supersedes:
                    lines.append(f"- **Supersedes**: `{d.supersedes}`")
                for h in d.history:
                    lines.append(f"  - {h['from']} -> {h['to']}: {h['reason']}")
                lines.append("")
        return "\n".join(lines)


# --- failure attribution ---------------------------------------------------


@dataclass
class Attribution:
    """Why a design missed spec — the thing White-Op cannot currently say."""

    cause: str  # 'parameters' | 'approximation' | 'topology' | 'met_spec'
    detail: str
    offending: List[Decision] = field(default_factory=list)
    action: str = ""

    def __str__(self) -> str:  # pragma: no cover - display helper
        return f"{self.cause}: {self.detail}\n  -> {self.action}"


def attribute_failure(
    log: DecisionLog,
    point: Mapping[sp.Symbol | str, float],
    specs_met: bool,
    solver_converged: bool,
) -> Attribution:
    """Attribute a spec miss to parameters, an approximation, or the topology.

    The ordering is what makes the escalation sound: a violated approximation
    means the derivation the optimizer was handed did not describe this design
    point, so nothing can be concluded about the topology yet. Only when the
    approximations still hold *and* the solve converged is a continued miss
    evidence against the topology itself.
    """
    if specs_met:
        return Attribution("met_spec", "all specifications satisfied", action="stop")

    violations = log.violations(point)
    if violations:
        worst = violations[0][0]
        return Attribution(
            cause="approximation",
            detail=(
                f"{len(violations)} tracked condition(s) violated at the solved point; "
                f"worst is {worst.id} ({worst.validity_condition!r}, "
                f"slack {violations[0][1].slack:.3g})"
            ),
            offending=[d for d, _ in violations],
            action=(
                f"add {worst.id}'s condition as an optimizer constraint "
                f"(`{worst.condition.as_optimizer_constraint()}`) and re-solve"
            ),
        )

    if not solver_converged:
        return Attribution(
            cause="parameters",
            detail="approximations hold but the sizing solve did not converge",
            action="re-solve from a different start point before judging the topology",
        )

    topo = log.current_topology
    return Attribution(
        cause="topology",
        detail=(
            "every tracked approximation holds at the solved point and the solve "
            "converged, yet the specs still miss — the miss is not attributable to "
            "the derivation or the sizing"
        ),
        offending=[topo] if topo else [],
        action=(
            "escalate to a topology change; the recorded reason for the current choice "
            f"({topo.reasoning!r}) is the starting point for the revision"
            if topo
            else "escalate to a topology change"
        ),
    )
