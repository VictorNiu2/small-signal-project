"""Approximation conditions as explicit, checkable objects.

The LLM proposes these alongside each simplification. Checking one is numeric
substitution -- no second LLM call, no trust required.

Design rule this file enforces: **verified predicates accumulate, they are never
replaced.** Swapping accepted approximation sets between iterations can
oscillate -- set A yields parameters violating A, set B yields parameters
violating B, back to A. A rejected proposal contributes no retained claims.
A newly proposed predicate that contradicts a retained one is a *conflict to
surface*, not something to silently resolve.
"""
from dataclasses import dataclass, field
from typing import Optional
import sympy as sp

# Relative slack allowed when deciding whether a predicate holds.
#
# A promoted predicate becomes an active solver constraint, and the optimizer
# will sit exactly on its boundary -- that is what optimizers do. The returned
# point then satisfies it only to the solver's feasibility tolerance, so a
# strict `ratio >= 1` reads its own constraints back as violated and the loop
# can never terminate. Real violations here run from 9x to 180000x, so this
# tolerance is nowhere near large enough to mask one.
SOLVER_TOL = 5e-3


@dataclass
class Predicate:
    id: str
    text: str                  # human-readable rationale, from the LLM
    lhs: sp.Expr               # condition is  lhs  >=  margin * rhs
    rhs: sp.Expr
    margin: float = 1.0
    origin: str = ""           # which derivation step introduced it
    # --- tracking ---
    proposed_at: int = 0       # iteration it was first proposed
    violated_at: list = field(default_factory=list)   # iterations where it failed
    promoted: bool = False     # has it been added as a solver constraint?
    promoted_at: Optional[int] = None
    enforced_margin: Optional[float] = None
    """Margin actually imposed on the solver, which may be below `margin`.

    Promoting a predicate at the full margin the model asked for closes the
    feasible region faster than necessary -- two of four live runs died
    `infeasible` that way, one at iteration 2, before it had any chance to
    reason. So enforcement starts at 1.0 (the bare inequality, no safety factor)
    and escalates toward `margin` only when the violation persists after a
    re-solve. Checking still uses the full `margin`, so a genuinely violated
    predicate keeps reporting violated and keeps driving escalation.
    """
    margin_attempts: list = field(default_factory=list)
    """Margins later proposals asked for and did not get; see Ledger.add."""
    as_written: str = ""
    """The predicate as the LLM expressed it, over the engine's quantity names.

    `lhs`/`rhs` hold the substituted engine algebra, which is correct but
    unreadable; this keeps the legible form for logs and the ledger.
    """

    def check(self, values: dict, tol: float = SOLVER_TOL):
        """Returns (holds, slack_ratio). slack < 1 means violated.

        *tol* is the relative slack allowed before calling it a violation; see
        SOLVER_TOL for why demanding exact satisfaction breaks termination.
        """
        l = complex(sp.N(self.lhs.subs(values))).real
        r = complex(sp.N(self.rhs.subs(values))).real
        target = self.margin * r
        scale = max(abs(l), abs(target))
        holds = l >= target - tol * scale
        # For the usual positive quantities, retain the familiar lhs/rhs
        # slack ratio. Signed or zero right-hand sides need a different
        # diagnostic; absolute values would reverse the inequality.
        if target > 0:
            ratio = l / target
        elif scale == 0:
            ratio = float("inf")
        else:
            ratio = 1.0 + (l - target) / scale
        return holds, ratio

    def evaluable(self, values: dict) -> bool:
        """True when *values* resolves every symbol this predicate refers to."""
        free = self.lhs.free_symbols | self.rhs.free_symbols
        known = {sp.Symbol(str(k)) for k in values}
        return free <= known

    def key(self):
        """Structural identity without expensive algebra on expanded engine terms.

        Parsing already normalizes named quantities with ``sp.together``.
        ``sp.simplify`` here can spend minutes on a single large predicate and
        prevents a live proposal from ever reaching verification.
        """
        return (sp.srepr(self.lhs), sp.srepr(self.rhs))

    def __str__(self):
        if self.as_written:
            return f"[{self.id}] {self.text}  ({self.as_written})"
        m = f"{self.margin:g}*" if self.margin != 1 else ""
        return f"[{self.id}] {self.text}  ({self.lhs} >= {m}{self.rhs})"


class Ledger:
    """Tracks what was proposed, what failed, and why -- so revision is informed."""

    def __init__(self):
        self.preds, self.history = {}, []
        self.conflicts = []      # (new_pred, retained_pred, note)
        self.events = []         # verbatim narrative of the run

    def __getitem__(self, pid: str) -> Predicate:
        return self.preds[pid]

    def __contains__(self, pid: str) -> bool:
        return pid in self.preds

    def __len__(self) -> int:
        return len(self.preds)

    def __iter__(self):
        return iter(self.preds.values())

    # --- accumulation -------------------------------------------------

    def add(self, p: Predicate, iteration: int = 0):
        """Retain a predicate. Never overwrites an existing one.

        Re-proposing the same claim is idempotent (the stronger margin wins).
        Re-using an id for a *different* claim, or proposing a claim that
        directly opposes a retained one, is recorded as a conflict; the retained
        predicate wins and the new one is filed alongside it.
        """
        p.proposed_at = iteration

        same_claim = next((q for q in self.preds.values() if q.key() == p.key()), None)
        if same_claim is not None:
            # Monotonic in CLAIMS, deliberately not in MARGINS.
            #
            # Accumulating claims is what stops the loop oscillating between
            # approximation sets. Accumulating margins does something different
            # and harmful: a model that re-proposes the same condition with a
            # bigger number on each re-prompt ratchets it without bound. One live
            # run went 900x -> 1225x that way and drove the claimed regime empty,
            # after which nothing could be verified or solved. So the claim is
            # retained at the margin it was first accepted with, and the attempt
            # is recorded rather than applied.
            if p.margin != same_claim.margin:
                same_claim.margin_attempts.append(p.margin)
                self.log(
                    f"declined to change [{same_claim.id}] margin "
                    f"{same_claim.margin:g}x -> {p.margin:g}x; the claim is already "
                    "retained, and ratcheting margins empties the claimed regime"
                )
            return same_claim

        opposed = self._opposes(p)
        if opposed is not None:
            self.conflicts.append((p, opposed, "contradicts a retained predicate"))
            self.log(f"CONFLICT: proposed '{p.text}' contradicts retained [{opposed.id}] "
                     f"'{opposed.text}'. Retained wins; surfacing, not resolving.")

        if p.id in self.preds:
            existing = self.preds[p.id]
            self.conflicts.append((p, existing, "id reused for a different claim"))
            new_id = f"{p.id}__r{iteration}"
            self.log(f"CONFLICT: id '{p.id}' reused for a different claim; "
                     f"retaining [{existing.id}], filing new claim as '{new_id}'")
            p.id = new_id

        self.preds[p.id] = p
        return p

    def _opposes(self, p: Predicate) -> Optional[Predicate]:
        """Detect a proposal asserting the reverse inequality of a retained one."""
        for q in self.preds.values():
            if p.lhs == q.rhs and p.rhs == q.lhs:
                return q
        return None

    # --- checking -----------------------------------------------------

    def check_all(self, values, iteration):
        rows = []
        for p in self.preds.values():
            if not p.evaluable(values):
                continue
            holds, ratio = p.check(values)
            if not holds and iteration not in p.violated_at:
                p.violated_at.append(iteration)
            rows.append((p, holds, ratio))
        self.history.append((iteration, [(p.id, h, r) for p, h, r in rows]))
        return rows

    def to_promote(self):
        """Violated but not yet a hard constraint -- add these one at a time."""
        return [p for p in self.preds.values() if p.violated_at and not p.promoted]

    def next_promotion(self, values):
        """The single worst violated predicate: smallest slack ratio.

        One at a time, deliberately. Adding every condition as a constraint up
        front risks an empty feasible region.
        """
        cands = []
        for p in self.to_promote():
            if not p.evaluable(values):
                continue
            holds, ratio = p.check(values)
            if not holds:
                cands.append((ratio, p))
        if not cands:
            return None
        cands.sort(key=lambda t: t[0])
        return cands[0][1]

    def promote(self, p: Predicate, iteration: int):
        p.promoted, p.promoted_at = True, iteration
        p.enforced_margin = min(1.0, p.margin)
        self.log(f"promoted [{p.id}] as a constraint at margin "
                 f"{p.enforced_margin:g}x (asks {p.margin:g}x) -- {p.text}")
        return p

    def escalate(self, p: Predicate, iteration: int) -> bool:
        """Tighten an already-promoted constraint one step toward its margin.

        Returns False when it is already fully enforced, which is the signal
        that enforcement cannot fix this predicate and the approximation set
        itself is at fault.
        """
        if not p.promoted or p.enforced_margin is None:
            return False
        if p.enforced_margin >= p.margin:
            return False
        nxt = min(p.margin, max(p.enforced_margin * 2.0,
                                p.enforced_margin * (p.margin / p.enforced_margin) ** 0.5))
        if nxt <= p.enforced_margin:
            return False
        self.log(f"iter {iteration}: [{p.id}] still violated while enforced at "
                 f"{p.enforced_margin:g}x; tightening to {nxt:g}x (asks {p.margin:g}x)")
        p.enforced_margin = nxt
        return True

    @property
    def promoted(self):
        return [p for p in self.preds.values() if p.promoted]

    # --- narrative ----------------------------------------------------

    def log(self, msg: str):
        self.events.append(msg)

    def summary(self) -> str:
        out = []
        for p in self.preds.values():
            out.append(
                f"  [{p.id}] {p.text}\n"
                f"      {p.lhs} >= {p.margin:g}*({p.rhs})\n"
                f"      proposed@{p.proposed_at}"
                + (f"  violated@{p.violated_at}" if p.violated_at else "  never violated")
                + (f"  PROMOTED@{p.promoted_at}" if p.promoted else "")
            )
        return "\n".join(out) if out else "  (no predicates)"
