# Approximation-tracking op-amp design

An iterative design loop in which an LLM proposes **approximations** and a
symbolic engine does the **algebra**. The loop sizes the circuit, checks whether
those approximations still hold at the solution, and revises when they don't —
keeping a ledger of what was tried and why it failed.

Scope: MZC topology, behavioral level, inner loop only. Built on
[White-Op](https://github.com/zhchenfdu/whiteop) (MIT) — see
[ATTRIBUTION.md](ATTRIBUTION.md).

---

## Headline result

Specs are judged against the engine-derived **exact** transfer function. Asking
what would happen without that check — scoring each design by the LLM's own
metric formulas, the way White-Op does:

| | points | false-success | PM error, median |
|---|---|---|---|
| **live gpt-5.5 runs** | 34 | **76%** | 19.7° |
| replay fixtures | 20 | 0% | 2.9° |

**Zero errors in the safe direction.** The optimizer maximises FoM *subject to
the approximate model*, so it actively seeks where that model is most wrong. One
design claims `PM = 45.0°` — exactly the spec floor — against an actual 23.7°.

### The control: this is not about LLMs

The same optimizer, against two models no LLM touched:

MZC, three models against the guard being enforced or not
(`python control_textbook.py`), false-success with median PM error:

| model | no guard | guard enforced |
|---|---|---|
| textbook two-stage Miller (`w_p2 = G_2/C_L`) | **100%** (21.3°) | **100%** (24.0°) |
| careful hand derivation | **100%** (14.6°) | **0%** (2.9°) |
| engine pole-ratio, exact coefficients | **100%** (39.3°) | **0%** (2.0°) |

Across three topologies with the guard enforced
(`python control_topologies.py`):

| topology | non-dominant poles | accurate model | parasitic-blind |
|---|---|---|---|
| MZC | real | 17% (2.1°) | **100%** (45.8°) |
| NMC | **complex pair** | **100%** (125.6°) | **100%** (130.6°) |
| NMCF | **complex pair** | 0% (26.1°) | **100%** (124.0°) |

> **Unenforced, every closed-form model fails 100% of the time — however it was
> derived, including from exact coefficients. Enforcement fixes that only when
> the guard is written over a quantity that is itself accurate.**

And exact algebra is not enough on its own: the NMC "accurate" model is built
from exact coefficients, yet fails every time by 125°, because `p_k = b_(k-1)/b_k`
assumes widely separated *real* poles and NMC's are a complex pair. Perfect
algebra plus an unchecked approximation still yields a wrong design; only the
exact-transfer-function check catches it.

De-correlated to one independent observation per run, the live LLM rate is 78%
(7/9), 95% interval 45–94% — unambiguous as an effect, imprecise as a number.

This does not depend on the model's prior knowledge, the prompt, or on LLMs
being sloppy, and a more capable model does not erode it.

---

## Quick start

```bash
python -m venv .venv && .venv/Scripts/pip install -r requirements.txt

# regenerate EVERY number above into reports/results_<stamp>.md
python reproduce.py             # --quick skips the slow solver controls

# or individually
python whiteop_mode.py          # scores stored run logs; no API calls
python control_textbook.py      # three models, guard on and off (MZC)
python control_topologies.py    # three topologies, engine-built models

# the loop
python run_loop.py --proposer replay      # recorded proposal, no API key needed
python run_loop.py --proposer openai --prompt neutral      # live

# regressions and checks
python -m pytest -q             # 76 tests
python check_mzc.py             # derivation vs published coefficients
python demo_mzc.py              # predicate checker vs real failed/fixed iterations
python tolerance_sweep.py       # step-3 tolerance sensitivity
python feedback_diagnostics.py  # does step-3 feedback localize the missing condition?
```

Live runs need `LLM_API_KEY` (optionally `LLM_BASE_URL`, `LLM_MODEL`).

---

## How the loop works

```
derive exact TF (ground truth, Lcapy/SymPy)
  → LLM proposes a simplification, predicates and metric formulas
  → VERIFY the simplification against exact, inside the regime the predicates claim
  → GEKKO multi-start solve
  → check predicates at the solution; specs judged on the EXACT TF
  → promote one violated predicate, re-solve
  → if predicates hold but the exact TF still misses spec, send the ledger back
```

The LLM appears in exactly one place, `proposer.propose_approximations`. It never
derives or factors the transfer function, and since the fidelity fix it does not
write predicate algebra either — it references engine-derived named quantities
(`b_1`, `w_p2`, `w_GBW`, …) and the engine substitutes its own expressions.

Design rules that matter, and why, are in [BUILD_NOTES.md](BUILD_NOTES.md):
monotonic in claims but not in margins, one promotion at a time, enforcement
starting relaxed and escalating only on persistence, and a strict separation
between solver failure, predicate violation, over-constraint, and harness bugs.

---

## Verification

- `check_mzc.py` — engine derivation matches White-Op's published MZC
  coefficients: ratio `1.000000000`, max deviation `3.4e-15`
- `derive.py` cross-validated against a second, independently written derivation
  across all nine `tcasi2000` netlists — exact symbolic agreement
- 76 tests, including positive **and** negative controls for the acceptance
  criterion so it cannot pass vacuously

Two traps are handled and pinned by tests: Lcapy's VCCS sign is inverted
relative to SPICE, and SPICE expression precedence is strictly left-to-right
(`G_2/6.28*5n` is `(G_2/6.28)*5n`).

---

## Status

**Established.** The headline result and its control. The derivation is correct
and cross-validated. The loop reaches spec-meeting designs (4 of 10 live runs)
and never reports a design as good that the exact TF says is bad.

**Weak.** The acceptance test — "does the loop discover a constraint separating
|p₂| from GBW" — is largely satisfied by the model's prior knowledge: 6 of 10
live runs found it, but only **1** after loop feedback. Miller compensation is
textbook, so this measures training rather than architecture.

**Open.** No run has converged in the strict sense (specs met *and* all
predicates holding). The live rate rests on 9 independent runs, so the interval
is wide. Everything is behavioral-level; transistor level is untouched. Full
list at the end of [BUILD_NOTES.md](BUILD_NOTES.md).

Every figure quoted here is regenerated by `python reproduce.py`, which records
the commit it came from — so nothing rests on a summary written by hand.

---

## Layout

| path | |
|---|---|
| `netlist.py`, `derive.py` | HSPICE netlist → Lcapy → exact symbolic TF |
| `quantities.py` | engine-derived named quantities predicates are written over |
| `predicate.py` | `Predicate` and `Ledger` — accumulation, conflicts, promotion |
| `proposer.py` | the single LLM call; OpenAI-compatible and replay backends |
| `verify_simp.py` | step 3, and sampling the claimed regime |
| `program.py` | GEKKO/IPOPT sizing, adapted from White-Op's step-7 program |
| `loop.py`, `run_loop.py` | orchestration and entry point |
| `acceptance.py` | the acceptance criterion, graded behaviourally |
| `whiteop_mode.py`, `control_textbook.py`, `control_topologies.py` | the headline result and its controls |
| `reproduce.py` | regenerates every number into a timestamped report |
| `src/wotrack/` | earlier engine + decision-log work; still used by cross-validation |
| `examples/`, `replay/`, `runs/` | stored run logs, recorded proposals, output |
