# Approximation-tracking op-amp design

An iterative design loop in which an LLM proposes **approximations** and a
symbolic engine does the **algebra**. The loop sizes the circuit, checks whether
those approximations still hold at the solution, and revises when they don't —
keeping a ledger of what was tried and why it failed.

Scope: MZC topology, behavioral level, inner loop only. Built on
[White-Op](https://github.com/zhchenfdu/whiteop) (MIT) — see
[ATTRIBUTION.md](ATTRIBUTION.md).

## Reproducibility status

The live-run figures below are a **historical snapshot** from
[`examples/results_example.md`](examples/results_example.md). The original
30-run archive (12 live runs, 18 replay runs) is not in this repository and is
not currently available. The selected logs under `examples/` are illustrative;
they do not reconstruct the full sample or its run-level metadata. The 76% and
7/9 rates therefore cannot currently be recalculated from raw records.

If the original archive is recovered, put each `run_log.txt` beside its
`acceptance.json` in a separate subdirectory of `runs/`, or pass its location
with `--runs-dir`. The recovery checklist is in [RUN_ARCHIVE.md](RUN_ARCHIVE.md).
For example:

```bash
python reproduce.py --runs-dir /path/to/original/runs
```

`reproduce.py` checks for 12 live and 18 replay run records and exits nonzero
when a required step fails or the archive is missing. Review any recovered logs
for secrets before committing them. The other controls and the test suite
can run from this checkout; `demo_mzc.py` uses the published iteration
parameters already vendored in `src/wotrack/mzc_whiteop.py`.

The [ten-run live rerun](LIVE_RUNS.md) used the previous optimizer translation:
5/10 neutral-prompt runs produced a verified coefficient-ratio guard after
feedback, 1/10 converged to an exact-spec design, and none did both. The
optimizer's old `atan2` translation lost the phase quadrant for some accepted
proposals, so these rates must be rerun before they are used as accuracy
estimates. They are distinct from the historical false-success rate below.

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

The same optimizer, against three models no LLM touched:

MZC, three models against the guard being enforced or not
(`python control_textbook.py`), false-success with median PM error. These
figures are from the current macOS run (14 solver seeds per row); the older
Windows snapshot in `examples/results_example.md` differs on some rows:

| model | no guard | guard enforced |
|---|---|---|
| textbook two-stage Miller (`w_p2 = G_2/C_L`) | **100%** (19.7°) | **100%** (22.5°) |
| careful hand derivation | **100%** (0.0°) | **0%** (3.4°) |
| engine pole-ratio, exact coefficients | **100%** (39.3°) | **0%** (2.0°) |

False-success is a strict pass/fail count over all specs; PM error alone does
not explain each miss. For example, one no-guard careful-model design is just
below the exact gain and PM floors (59.76 dB and 44.994°), despite the model
claiming 64.08 dB and 45.0°. The size of the miss matters alongside the rate.

Across three topologies with the guard enforced
(`python control_topologies.py`, 12 solver seeds per row on macOS):

| topology | non-dominant poles | accurate model | parasitic-blind |
|---|---|---|---|
| MZC | real | 25% (2.2°) | **100%** (25.4°) |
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
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
python -m pip install -r requirements.txt

# once the original run archive is available, regenerate the report
python reproduce.py --runs-dir /path/to/original/runs
# --quick skips the slow solver controls

# or individually
python whiteop_mode.py --runs-dir /path/to/original/runs
python control_textbook.py      # three models, guard on and off (MZC)
python control_topologies.py    # three topologies, engine-built models

# the loop
python run_loop.py --proposer replay      # unpatched proposal, expects revision
python run_loop.py --proposer replay --replay replay/whiteop_mzc_patched.json
python run_loop.py --proposer openai --prompt neutral      # live

# regressions and checks
python -m pytest -q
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
  → VERIFY the simplification against exact across the claimed regime
  → check metric formulas where they predict a spec-feasible design
  → GEKKO multi-start solve
  → check predicates at the solution; if they hold, recheck metric formulas there
  → specs judged on the EXACT TF
  → promote one violated predicate, re-solve
  → if predicates hold but the exact TF still misses spec, send the ledger back
```

The LLM appears in exactly one place, `proposer.propose_approximations`. It never
derives or factors the transfer function, and since the fidelity fix it does not
write predicate algebra either — it references engine-derived named quantities
(`b_1`, `w_p2`, `w_GBW`, …) and the engine substitutes its own expressions.

The default verification draw is 200 usable random points in the claimed regime,
plus feasible design-boundary probes.
Predicates and metric formulas may depend only on design variables and fixed
constants; invalid or unevaluable conditions are rejected rather than skipped.
Formula fidelity must also be checked on at least 20 points that the submitted
formulas themselves say meet all four specs. Formula disagreements outside that
selectable subset are reported but do not reject the proposal. A chosen design
is checked again once its predicates hold. Selectable verification points also
seed half the solver starts. A failed numerical solve is reported separately
from a proved infeasible constant metric formula. The optimizer's translated
metric values and promoted constraints are rechecked at every returned design.
The final unity-gain crossing is refined as a root of the netlist-derived
frequency response, and phase margin is evaluated at that crossing.

The named `w_GBW = a_0/b_1` and `w_p2 = b_1/b_2` values are coefficient-ratio
estimates. The acceptance guard tests separation of these estimates and reports
the exact pole/unity ratio separately; a guard pass alone is not proof of
physical separation. For custom loads, `run_loop.py --load-pf 20 --load-mohm 5`
uses those values in the netlist derivation, prompt, verification, and solve.
The [saved phase-quadrant proposal](LIVE_RUNS.md#offline-regression-with-the-corrected-optimizer)
now converges in a deterministic offline replay that previously failed all
solver starts.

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
- tests, including positive **and** negative controls for the acceptance
  criterion so it cannot pass vacuously
- an analytic unity-crossing check and a full saved-proposal replay that exercises
  parsing, verification, sizing, predicate promotion, and the exact spec check

Two traps are handled and pinned by tests: Lcapy's VCCS sign is inverted
relative to SPICE, and SPICE expression precedence is strictly left-to-right
(`G_2/6.28*5n` is `(G_2/6.28)*5n`).

---

## Status

**Established from this checkout.** The derivation is correct and
cross-validated. The exact-transfer-function check remains the final arbiter
of specs.

**Current replay check.** At seed 0 on macOS, the unpatched White-Op proposal is
rejected at step 3. The patched replay has 61 selectable samples out of 200;
its worst formula error there is 0.121, while its worst error across all claimed
points is 1.476. With violated predicates promoted before judging the chosen
design's formulas, it converges at iteration 4 for each of seeds 0–4. At seed 0
the exact result is 74.62 dB, 0.939 MHz, 66.79°, and 14.63 µW. This replay
uses a guard added by hand and does not demonstrate discovery by the loop.

**Historical, pending raw records.** The headline live-run rate and earlier
live-loop outcomes were produced before the additional metric-formula and
sample-count checks. They are not results of the current loop. The original
run archive is needed to audit the published live-run rate.

**Recorded live check, before the optimizer fix.** In ten neutral-prompt `gpt-5.5` runs, a verified
separating guard appeared after feedback in 5/10; one run converged, without
such a guard. No run achieved both. These rates are pending a fresh run with the
corrected phase calculation. Per-run outcomes and settings are in
[LIVE_RUNS.md](LIVE_RUNS.md).

**Open.** The original 30-run archive remains unavailable. Everything is
behavioral-level; transistor level is untouched. Full historical context is
in [BUILD_NOTES.md](BUILD_NOTES.md).

`python reproduce.py` writes a commit-stamped report and marks it incomplete if
any required step fails. With the archive missing, it currently fails at
`whiteop_mode.py` rather than silently claiming to regenerate the live figures.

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
| `reproduce.py` | regenerates a report when the original run archive is supplied; reports incomplete otherwise |
| `src/wotrack/` | earlier engine + decision-log work; still used by cross-validation |
| `examples/`, `replay/`, `runs/` | selected example logs, recorded proposals, ignored run output |
