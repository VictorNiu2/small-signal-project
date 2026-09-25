# Approximation-tracking design loop — build notes

> **Current evidence (2026-09-24).** See [LIVE_COHORT.md](LIVE_COHORT.md) for
> the frozen corrected pipeline, 12 completed live runs, independent ngspice
> AC cross-check, and verifier stress results. Eighteen further live attempts
> ended when the API key ran out of credits. The 76% and 7/9 numbers in the
> chronological notes below are unauditable historical claims, and the earlier
> 5/10 and 1/10 figures predate the optimizer correction.

> **Pipeline validation update (2026-09-24).** The optimizer now preserves the
> phase quadrant for `atan2`, scales promoted inequalities, and distinguishes
> failed numerical searches from proved constant-formula infeasibility. The
> verifier rejects unevaluable predicates, and the final unity crossing is
> refined numerically. The saved seed-0 proposal converges in a full offline
> replay; see [LIVE_RUNS.md](LIVE_RUNS.md). The ten-run rates below were measured
> before the optimizer correction and need a fresh live run.

> **Review update (2026-09-24).** The verification gate now checks submitted
> metric formulas against the simplified transfer function's response at designs
> its own formulas call spec-feasible, requires enough usable samples, and
> evaluates predicate inequalities with their written signs. Formula error
> elsewhere is diagnostic; at the optimizer's chosen design it is checked again
> once all predicates hold. The patched replay converges at iteration 4 under
> this gate. Historical live-loop outcomes below predate these checks. The
> original 30-run archive is unavailable, so the live-run percentages remain a
> historical snapshot rather than a recalculation from raw records in this
> checkout. `reproduce.py` now exits nonzero when that archive or another
> required input is missing. A new ten-run neutral-prompt experiment under the
> current gate is reported in [LIVE_RUNS.md](LIVE_RUNS.md): 5/10 discovered a
> verified separating guard after feedback, 1/10 converged, and none did both.

> **How to read this.** The document is roughly chronological, so several
> conclusions here were later revised. That trail is deliberate — the record of
> what was proposed and why it failed is part of the deliverable — but it means
> section order is not authority order. Current findings first, superseded ones
> kept and labelled.
>
> | | section |
> |---|---|
> | **Current measured subset** | [LIVE_COHORT.md](LIVE_COHORT.md) |
> | **Historical result and controls** | [THE RESULT, with its control](#the-result-with-its-control) |
> | **Current — secondary** | [the model already knows the constraint](#secondary-the-model-already-knows-the-constraint-the-loop-rarely-adds-anything) |
> | **Current — how it behaves** | [design rules](#design-rules-as-implemented), [bugs found](#bugs-found-and-fixed-during-the-build), [feedback localization](#does-the-feedback-localize-the-missing-condition) |
> | **Current — verification** | [both traps held](#both-traps-held), [corrections to the brief](#findings) |
> | **Superseded** | [48% framing](#superseded-framing-without-the-engine-check-48-of-accepted-designs-are-wrong), [earlier multi-seed](#earlier-multi-seed-result-discovery-is-not-reliable), [acceptance-run history](#first-acceptance-run-not-passed--with-a-specific-useful-reason), [blocked-on-key status](#earlier-status-blocked-on-an-api-key) |
> | **Open** | [Open](#open) |
>
> Conclusions that changed during the build, each with the evidence that moved
> them: the step-3 scoring metric (max was the wrong aggregator, not the
> metric); the acceptance criterion's reference quantity (three attempts); the
> predicate-fidelity fix (removed one failure mode, induced a worse one); and
> the headline claim itself (from "LLM algebra is untrustworthy" to
> "any unenforced approximation gets exploited").

Scope as specified: **MZC only, behavioral level, inner loop only.** No topology
selection or modification was built.

```bash
python run_loop.py                                              # auto backend
python run_loop.py --proposer replay                            # White-Op's actual iteration-1 set
python run_loop.py --proposer replay --replay replay/whiteop_mzc_patched.json
python tolerance_sweep.py                                       # step-3 tolerance sensitivity
python -m pytest -q                                             # regression suite
python check_mzc.py && python demo_mzc.py                       # the two named regressions
```

---

## THE RESULT, with its control

`python whiteop_mode.py` (scores stored run logs) and
`python control_textbook.py` (runs the same optimizer against hand-written
models). Neither needs new API calls beyond what is already stored.

### 1. Without the engine check, most accepted designs are wrong

Specs are judged against the engine-derived exact transfer function. Asking what
would have happened *without* that check — scoring each solved design by the
LLM's own metric formulas, as White-Op does:

| | points | false-success | PM error, median |
|---|---|---|---|
| **live gpt-5.5 runs** | 34 | **76%** (26/34) | 19.7° |
| replay-fixture runs | 20 | 0% (0/20) | 2.9° |
| combined | 54 | 48% | 11.2° |

**Historical interpretation only.** The 76% figure cannot be recalculated
without the original archive. The combined 48% included replay runs dominated
by the hand-*patched* fixture, whose validity guard was enforced.

**Zero errors in the safe direction, anywhere.** The approximations are never
pessimistic. The optimizer maximises FoM *subject to the approximate model*, so
it actively seeks where that model is most wrong. One design claims
`PM = 45.0°`, exactly the spec floor, against an actual 23.7°.

### 2. The control: this is not about LLMs

The mechanism above has nothing to do with who wrote the model, so the same
optimizer was run against two models no LLM touched:

**MZC, three models × guard on/off** (`control_textbook.py`), false-success with
median PM error:

| model | no guard | guard enforced |
|---|---|---|
| textbook two-stage Miller (`w_p2 = G_2/C_L`) | **100%** (21.3°) | **100%** (24.0°) |
| careful hand derivation | **100%** (14.6°) | **0%** (2.9°) |
| engine pole-ratio, exact coefficients | **100%** (39.3°) | **0%** (2.0°) |

The third model is built by the engine, not by hand: take the *exact*
coefficients and apply the one approximation every textbook makes — widely
separated poles, `p_k = b_(k-1)/b_k`. Nothing in it can be a transcription
mistake of mine, which matters because a hand-written control risks measuring
the author's error rather than the phenomenon.

Two things fall straight out of that table:

1. **Unenforced, every closed-form model fails 100% of the time** — however it
   was derived, including from exact coefficients. The optimizer will find the
   corner of any approximation it is not stopped from reaching.
2. **Enforcement fixes it only when the guard is written over an accurate
   quantity.** The textbook model's guard uses `w_p2 = G_2/C_L`, ignoring
   `C_prs1`; enforcing it changes nothing (100% either way) because the
   optimizer is steered by a constraint pointing the wrong way.

### Generality: three topologies (`control_topologies.py`)

Both models here are engine-built, so no hand derivation is involved:
*accurate* is the pole-ratio approximation on the exact coefficients;
*parasitic-blind* is the same approximation on coefficients derived from the
netlist with the `Cprs_*` elements deleted — mechanically what the textbook
model did by hand. Guard enforced in both, scored against the full exact TF:

| topology | order | non-dominant poles | accurate | parasitic-blind |
|---|---|---|---|---|
| MZC | 2 | real | 17% (2.1°) | **100%** (45.8°) |
| NMC | 3 | **complex pair** | **100%** (125.6°) | **100%** (130.6°) |
| NMCF | 3 | **complex pair** | 0% (26.1°) | **100%** (124.0°) |

**Parasitic-blind fails 100% on all three.** The finding is not
topology-specific.

**And exact algebra does not save you.** The NMC *accurate* model is built from
exact coefficients — no derivation error is possible in it — and still fails
every time, by 125°. The reason is that `p_k = b_(k-1)/b_k` assumes widely
separated *real* poles, and NMC's non-dominant poles are a complex conjugate
pair (verified: MZC has 0 complex roots, NMC and NMCF have 2 each). The
approximation is invalid there and nothing in the model says so. This is
precisely the case White-Op's own step-5 prompt warns about — *"complex
conjugate pole pairs are common and should be expressed in appropriate form. Do
not assume poles are always real"* — and it is the strongest form of the claim:
perfect algebra plus an unchecked approximation still produces a design that is
wrong by 125°, and only a check against the exact transfer function catches it.

NMCF's 0% is **not** evidence its model is trustworthy: the median PM error is
still 26°. It errs in a direction that happens to leave the design inside spec.
Low false-success and a faithful model are different properties.

So the finding is **not** "LLM-derived algebra is untrustworthy". A textbook
hand-derived model fails *every single time* — worse than the LLM — while both a
careful hand derivation and the engine's own best-case model never fail.

With three models the separating variable is visible, and it is narrower than
"correct and enforced":

> **The validity condition must be expressed in a quantity that is itself
> accurate. Enforcing a guard written over a bad pole estimate is worse than
> useless.**

All three models had a guard enforced at the same 2× margin. The two whose
`w_p2` is accurate scored 0%. The one whose `w_p2 = G_2/C_L` ignores `C_prs1`
scored 100% — worse than the LLM's 76%, because the optimizer is *steered* by a
constraint that points the wrong way. That is the same failure the first live
run diagnosed in its own words: *"the ideal non-dominant pole `G_2/C_L` is
optimistic"*. The LLM runs land at 76% because their models frequently use
exactly that optimistic estimate.

The live LLM runs at 76% sit between the two controls, which is what one would
expect: the models were often reasonable, the guards frequently absent or
enforced on a quantity that did not bear the weight.

**The defensible claim is therefore broader than the original thesis and
supports it more strongly:** any closed-form model — human or machine — gets
exploited by an optimizer unless its validity conditions are both correct and
enforced. An engine that can check the design against the exact transfer
function is what makes that failure detectable at all. That claim does not
depend on the model's prior knowledge, the acceptance criterion, the prompt arm,
or on LLMs being sloppy, and a more capable model does not erode it.

### Resolved: the "unexplained" no-guard rows were my bug

Earlier drafts recorded that the no-guard configurations produced *no design the
model itself accepted*, and guessed at a numerical cause. That was wrong, and the
guess was lazy. The cause is a strict comparison: the optimizer drives to the
boundary of whatever constrains it, so a spec-limited design comes back at
`PM = 45` minus a rounding error, and `45.0 <= 44.9999…` is false. The model's
own optimum was being rejected as not meeting the model's own spec.

Exactly the same class of bug as the one fixed for predicates (`SOLVER_TOL`); I
simply never applied it here. With a tolerance, those rows populate — and they
turn out to carry the single most important result in the table, that *every*
model fails 100% unenforced. Guessing "probably numerical" and moving on nearly
cost the main finding.

### Independence check

Points within a run are correlated (same approximation set, re-solved), so the
34-point figure overstates the sample. White-Op mode stops at the first design
its own formulas call good, so that point, once per run, is the independent
unit:

| | |
|---|---|
| live runs reaching a self-declared success | 9 |
| ...of which the exact TF says MISS | **7** |
| false-success rate | **78%** (7/9) |
| 95% interval (Wilson) | **45% – 94%** |

The point estimate is unchanged by de-correlating (78% vs 76%), so correlation
was not inflating it. But n = 9 makes the interval wide: the effect is
unambiguous — the lower bound is still 45% — while the precision is poor. Quote
it as "most", not as a number.

### Constraint conditioning — historical finding, fixed in the current solver

The following paragraphs describe the pre-fix solver. The current solver
normalizes each promoted inequality by a positive scale from the initial
design point and checks it again at the returned design.

`program.py`'s docstring claimed promoted predicates entered in "scale-free
ratio form" `lhs/rhs >= margin`. They do not; the code has always used
`lhs >= margin*rhs`. Algebraically equivalent for positive `rhs`, numerically
not — the product form hands IPOPT both sides at native magnitude, and a
condition like `(G_2*C_m)**2 >= 4*g_o1*g_o2*C_L*(C_m+C_prs1)` sits near 1e-32
on both sides.

The documentation is now corrected to describe what the code does. The results
are unaffected in the sense that solves converged and enforced guards worked
(0% against 100%), but **some runs reported as `infeasible` and attributed to
over-constraint may partly be conditioning** — a constraint at 1e-32 is exactly
what makes IPOPT report no solution. Switching to the ratio form and re-running
would separate the two explanations. Not done.

Worth noting how this was found: it only surfaced because a question about the
enforcement mechanism prompted reading the code rather than the docstring. A
comment asserting a numerical property is not evidence the property exists.

### Remaining caveats

- The live LLM rate rests on 9 independent runs (95% interval 45–94%). The
  effect is unambiguous; the number is not precise.
- Controls are 12–14 solver seeds per configuration.
- NMCF's 0% for the accurate model is not evidence of a faithful model: its
  median PM error is still 26°, it simply errs in a safe direction.
- All of this is behavioral-level. Transistor level is untouched.

Historically these figures were regenerated by `python reproduce.py`. The
original 30-run archive is unavailable in this checkout, so that command now
reports an incomplete reproduction until the records are recovered.

## Superseded framing: without the engine check, 48% of accepted designs are wrong

`python whiteop_mode.py` — no API calls; every run log already records both sets
of metrics at every solved point.

The loop judges specs against the engine-derived exact transfer function. That,
not step 3, is what stops a bad design being reported as good — step 3 only
saves the optimizer from wasting time on an invalid model. So the experiment
that tests the division-of-labour claim is to ask what would have happened
*without* that check: at each design the optimizer produced, compare the verdict
from the LLM's own metric formulas ("White-Op mode") against the exact one.

Over **65 solved design points across 30 runs** (live gpt-5.5 runs and
replay-fixture runs together):

| | |
|---|---|
| the LLM's own formulas call the design GOOD | 54 |
| …and the exact transfer function agrees | 28 |
| …and the exact transfer function disagrees | **26** |
| approximate says bad, exact says good | **0** |

**False-success rate in White-Op mode: 48% (26 of 54).** Those are designs that
would have been reported as meeting spec had the loop trusted the LLM's formulas
instead of the engine.

Two things make this more than a curiosity:

**The error is entirely one-directional.** Zero false negatives. The
approximations are never pessimistic, always optimistic. That is not chance — the
optimizer maximises FoM *subject to the approximate model*, so it actively seeks
the region where that model is most wrong. The worst case has
`PM_deg claimed 45.0` — exactly the spec floor — against an actual 23.7°. The
optimizer parks on the constraint boundary, which is precisely where the
approximation is least trustworthy.

**The magnitudes are large.** Across all 65 points: PM error median 11.2°, p90
21.3°, max 21.3°. GBW relative error median 1.88 (i.e. 188%), p90 316x, max 337x.

For scale, White-Op's published MZC iteration 1 claimed PM 64.42° and GBW
377.6 MHz where the exact values are 6.14° and 8.51 MHz. Their failure is not an
outlier or an unlucky run. It is the *typical* outcome of trusting an
LLM-derived metric formula at an optimizer's chosen design point, and it happens
in roughly half of all such points here.

This is the division-of-labour thesis, measured. It does not depend on the
model's prior knowledge, on the acceptance criterion, or on which prompt arm was
used — and unlike the discovery metric below, a more capable model would not
erode it, because the failure is created by the optimizer exploiting the
approximation, not by the model forgetting anything.

### Caveat

The 30 runs mix live gpt-5.5 runs with replay-fixture runs (the fixtures being
White-Op's own released approximation sets). The finding holds across both, but
the sample is not 30 independent live trials.

## Secondary: the model already knows the constraint; the loop rarely adds anything

Ten live runs on the **neutral** prompt with gpt-5.5 (no hint about poles versus
the unity-gain frequency). Counting *where* the separating constraint came from:

| | runs | |
|---|---|---|
| separating constraint found | **6 / 10** | |
| ...on proposal #1, no loop feedback | **5** | the model's own prior knowledge |
| ...after loop feedback | **1** | the loop actually contributing |
| not found at all | 4 | |
| converged (specs met *and* all predicates hold) | **0** | |
| produced a spec-meeting design | 4 | kept only via best-design retention |

**This is the result that matters, and it is not the flattering one.** A capable
model mostly supplies the |p_2|-vs-GBW condition unprompted, because Miller
compensation is textbook. The loop's feedback drove the discovery in 1 run out
of 10. The acceptance test as written ("the loop independently discovers a
constraint separating |p_2| from GBW") is largely being satisfied by the model's
training, not by the architecture.

`credit` in `acceptance.json` now distinguishes three cases rather than two:

- `loop_feedback` — arrived after the loop had something to say. The claim.
- `model_prior` — neutral prompt, first proposal. Nothing hinted, nothing fed
  back; the model just knew. Previously mislabelled `prompt`, which read as
  though the prompt had leaked the answer.
- `prompt` — hinted/whiteop arms, first proposal. The prompt handed it over.

Run-to-run variance is very high: 0 of 3 in one batch, 5 of 6 in the next, same
prompt and model. Any rate quoted from fewer than ~20 runs per arm is noise.

### What that implies for the research question

Testing whether the loop can *rediscover* a textbook condition is close to
untestable with a frontier model, because the model already has it. Sharper
alternatives, none attempted:

- Use a topology whose validity conditions are not textbook (NMCNR, DFCFC),
  where prior knowledge helps less.
- Measure something the model cannot supply from memory: whether the loop
  catches a condition that is *wrong at this design point* regardless of where
  it came from. The engine can check that; training data cannot.
- Compare against an ablated loop with step 3 disabled — if outcomes are the
  same, the verification step is not earning its place.

The third is the cheapest and most direct test of the thesis.

## Earlier multi-seed result: discovery is not reliable

Four live runs on the neutral prompt with gpt-5.5 (`runs/guard_neutral_s1`,
`runs/clean_n_s{1,2,3}`). **`--seed` does not control the LLM** — the model runs
at temperature 1, which it requires — so these are four independent samples.

| run | outcome | separating predicate found | spec-meeting design |
|---|---|---|---|
| guard s1 | iteration cap | **yes** (`p2_not_below_gbw`, iter 3) | iter 4: PM 60.33° |
| clean s1 | infeasible | no | iter 3: PM 48.65° |
| clean s2 | infeasible | no | none |
| clean s3 | iteration cap | no | none |

**Discovery: 1 of 4.** The run that found the constraint does not reproduce. On
the evidence available, the loop *can* drive a capable model to the right
condition, but does not do so dependably. One success is an anecdote, and this
is the measurement that says so.

Two spec-meeting designs were produced (2 of 4), both surviving only because of
best-design retention below.

### The dominant failure mode has moved

Two of four now end `infeasible` **with promoted constraints active** — the
genuine over-constraint path. Lazily promoting one predicate at a time still
accumulates until the feasible region closes, which is the risk the paper flags
and which one-at-a-time promotion only slows rather than prevents. Candidate
responses, none implemented: retire a promoted constraint when it and a newer
one are jointly infeasible, or promote with a relaxed margin first and tighten
only if the violation persists.

### Best-design retention

The loop keeps iterating while a predicate is violated even once the specs are
met, because a violated predicate means the model that produced the design is
not trustworthy. It used to discard the design when it then wandered — one run
met every spec at iteration 4 and reported nothing. `LoopResult` now carries
`best_params` / `best_exact` / `best_iteration`, reported and written to
`acceptance.json` whatever the outcome. That is what preserved clean-s1's
72.60 dB / 2.39 MHz / PM 48.65° / 16.79 µW design from a run that ended
`infeasible`.

## Third live run: the loop met spec, and found the constraint

`runs/guard_neutral_s1`, `examples/run_log_live_gpt55_with_guards.txt`
(gpt-5.5, neutral prompt, seed 1 — same conditions as the two runs below).

Trajectory: propose → PM 25.3° → promote `a1_rhp_zero` → promote
`b2_loadcap_dominant` → promote **`p2_not_below_gbw`** (`w_p2 >= 1.5*w_GBW`) →

**iteration 4: specs (exact) MET.** Gain 63.13 dB, GBW 1.06 MHz, PM 60.33°,
Power 12.51 µW — the first spec-meeting design any live run has produced, with
the pole-separation constraint promoted and holding.

The model proposed `p2_not_below_gbw` at iteration 3, after loop feedback, on the
**neutral** prompt. Its text: *"the nondominant pole should not lie below the
approximate unity-gain frequency"*. That is the acceptance condition, discovered
rather than supplied.

The margin brake fired exactly where predicted:
`declined to change [p2_not_below_gbw] margin 1.5x -> 5x`.

### The criterion was wrong again, and I changed it after the run

Be suspicious of this, so here is the full account. The run originally scored
**NOT PASSED**: the criterion graded containment on the dominant-pole *model*
quantities, while the model wrote its constraint over the engine's *exact* ones.
Measured over 8000 designs:

| constraint | admits | floor, model ratio | floor, engine ratio |
|---|---|---|---|
| `w_p2 >= 1.5*w_GBW` (what the model wrote) | 9.5% | 7.2e-06 ✗ | **1.50** ✓ |
| `w_p2m >= 2*w_gbwm` (canonical answer) | 6.1% | 2.00 ✓ | **2.08** ✓ |

Grading on engine quantities credits *both* forms; the model criterion credits
only one. It is a strict improvement, not a threshold nudged until something
passed, and the positive control, negative control and White-Op's five all still
grade as before (`tests/test_acceptance.py`).

Note why the model criterion fails here: the engine-form constraint leaves the
model ratio at its unconstrained floor, i.e. `G_2*C_m/(C_L*(C_m+C_prs1))` can be
tiny while the true `b_1/b_2` pole sits well above GBW. That formula is
unreliable — which is exactly what the first live run told us. The criterion had
been built on the quantity the model correctly distrusted.

**What does not depend on the criterion at all:** the design at iteration 4 meets
every spec, measured against the exact transfer function.

### Still not a clean pass

The run ended `NOT PASSED` at the 5-iteration cap, because after meeting spec at
iteration 4 one predicate (`a1_rhp_zero`) was still violated, so the loop kept
going, re-proposed, and hit an empty regime at iteration 5. Two things follow:

- The loop discards a spec-meeting design when it keeps iterating. It should
  retain the best design found and report it even if it later wanders.
- Re-grading the stored predicates under the corrected criterion credits
  `p2_not_below_gbw` (floor 1.50, 102 designs) and `p2_far_for_unity_crossing`
  (floor 5.11). The verdict would now be PASS with `credit: loop_feedback`, but
  that is a re-grade of a stored run, not a fresh result. A clean run under the
  corrected criterion has not been done.

## Predicate-fidelity fix: targeted bug gone, net outcome worse

`quantities.py` now derives named quantities (`a_k`, `b_k`, `w_pk`, `w_zk`,
`w_GBW`, `DC_gain`, `discriminant`, `C_prs1`) and the LLM writes predicates over
those names; the engine substitutes its own algebra. Mechanically it works —
predicates came back as `b_1**2`, `4*b_0*b_2`, `w_p2`, `w_GBW`, and the
scale-error class is gone by construction.

**It made runs worse, and the second live run's `PASS` is spurious.** Do not read
that verdict as a result.

What happened (gpt-5.5, neutral, seed 1, `runs/fix_neutral_s1`): every one of the
5 iterations reported *"no sampled point satisfied all predicates; the claimed
regime may be empty"*, with verification error `nan`. Step 3 never verified
anything, the solver was never reached, no design was produced. 32 predicates
retained, 5 of them unjudgeable.

Root cause is an interaction, not a bug in either part:

1. Given *exact* named quantities, the model stops writing physical conditions
   and starts writing **residual-domination** conditions — "the retained `b_1`
   term exceeds the exact `b_1` residual by 30x". These are individually
   reasonable and jointly crushing.
2. `Ledger.add` keeps the stronger margin when a claim is re-proposed. The model
   escalated on each re-prompt and the margin ratcheted **900x -> 1225x**.
   Monotonic accumulation is doing exactly what it was designed to do, and the
   claimed regime collapses to empty.

Empty regime means step 3 cannot verify, which forces a re-prompt, which invites
another escalation. The loop cannot recover from this on its own.

Why the `PASS` is hollow: the credited predicate is `b1_coeff_residual_30x`, a
coefficient-domination condition that only *incidentally* forces
`w_p2/w_GBW >= 1`. It admits ~1.7% of sampled designs — just over the
`n_held >= 20` floor in `acceptance.py`, which is too permissive at 1200 samples.
Separation is not measurable on 20 points.

**The pre-fix run was better**: it produced designs and reached PM 44.6 deg
against a 45 deg floor. This one produced nothing.

### Open design questions this raises

- Margin ratcheting needs a brake. Options: cap the margin, require the model to
  justify a tightening, or drop monotonicity for margins while keeping it for
  claims. The last is probably right — accumulating *claims* is what prevents
  oscillation; accumulating *margins* is not.
- An empty claimed regime should be diagnosed as over-constraint and fed back as
  such, rather than presented as "your simplification is wrong".
- `acceptance.py` should require a meaningful admitted fraction, not 20 points.
  Tightening it makes passing harder, which is the safe direction to err.
- Exposing exact quantities may need limiting to *structural* ones (poles, GBW,
  coefficients) while withholding "exact residual" framings that invite
  domination conditions.

None of these are implemented. The change is committed because the fidelity
argument stands and the vectorisation is a clear win, but it is **not yet a net
improvement** and should not be treated as one.

## First acceptance run: NOT PASSED — with a specific, useful reason

First live run: `gpt-5.5`, `--prompt neutral`, seed 1
(`examples/run_log_live_gpt55_neutral_seed1.txt`).

**What went right.** The loop drove the model to the correct diagnosis, unaided.
Its second proposal opens:

> "The missing validity condition was the use of the ideal non-dominant pole
> `G_2/C_L` in the GBW/PM model. At the failed point, the full `b_2` term makes
> the effective second pole `d_1/d_2` much lower than `G_2/C_L`, so the phase lag
> at crossover was severely underestimated."

That is exactly right, it arrived on proposal #2 after loop feedback rather than
from the prompt, and the accompanying simplified transfer function verified at
**0.0004** relative error against exact. Trajectory: PM 23.7° → 44.6° against a
45° floor, missing by 0.43° when the 5-iteration cap hit.

**Why it still fails.** The predicate it wrote does not implement the condition
its own text describes. `M_full_p2_above_unity` reads `b_1/b_2 >= 3*(G_1/C_m)`,
but the `b_2` factor it wrote expands to
`0.00796*C_m*G_2 + 1e-4*C_m + 7.96e-14*G_2`, while the real `b_2` is
`7.96e-10*G_2*C_m + 1e-11*C_m + 7.96e-21*G_2`. Orders of magnitude out, so the
comparison against `G_1/C_m` is not a frequency comparison at all. Measured over
20 000 designs:

| | admits | floor of `w_p2/w_GBW` | floor of exact `\|p_2\|/f_unity` |
|---|---|---|---|
| unconstrained | 20000 | 7.16e-06 | 0.0363 |
| `M_full_p2_above_unity` | 1120 | **7.16e-06** (unchanged) | 0.0694 |

Sample scarcity was not the cause — 1120 designs is ample. The predicate simply
does not raise the floor. **The NOT PASSED verdict is correct, not a criterion
artifact.** I checked this specifically because the temptation to retro-fit the
criterion around a near-miss was obvious, and the check refuted the excuse.

### The architectural gap this exposes

The thesis is that the engine owns the algebra and the LLM owns the judgment.
Predicates violate that split: their *text* is judgment, but their *expression*
is algebra, and the model wrote it wrong. Worse, nothing in the loop can catch
it — predicates are checked for **satisfaction**, never for **fidelity to their
own stated claim**. A predicate that says one thing and encodes another passes
every check the loop performs.

Two candidate fixes, neither implemented:

1. Have the engine construct predicate expressions from named quantities it
   derives itself (`p_2`, `GBW`, `b_1`), letting the LLM choose *which* quantities
   to relate and with what margin, but never write the algebra.
2. Add a fidelity check: for each predicate, confirm it actually constrains the
   quantity its text names, the way `acceptance.py` already does behaviourally.

Option 1 is more in keeping with the rest of the design.

### Still outstanding

One run is an anecdote. Discovery rate over ~10 seeds per prompt arm is the
result worth reporting, and the 5-iteration cap deserves revisiting given the
0.43° near-miss.

## Earlier status: blocked on an API key

**Pass condition:** the loop independently discovers a constraint separating
|p₂| from GBW.

The loop cannot reach that condition here, because discovery necessarily runs
through the one LLM call in the architecture and **no API key is configured in
this environment** (no `LLM_API_KEY`, no `OPENAI_API_KEY`, no `.env`).

Where it stalls, and why that is the correct place:

| Step | Result with White-Op's actual iteration-1 approximation set |
|---|---|
| 1. Exact TF | derived in 0.5 s, order 2 / 1 zero, cross-validated (below) |
| 2. Propose | replayed from White-Op's released steps 4–6 |
| **3. Verify simplified vs exact** | **REJECTED** — max relative error **0.51** vs 0.10 tolerance, inside the regime its own predicates claim |
| 4–6 | not reached |
| Re-prompt | loop demands a revised approximation set → **stalls: needs LLM** |

This is the loop working. Step 3 detected that White-Op's stated conditions do
not bound its own simplification, and asked for a revision — which is exactly
the discovery path. It just cannot take the next step without a model.

I did not hardcode the answer to make this pass. The constraint being looked for
is already known from analysis, so writing it in would make the test meaningless.

### To run the real acceptance test

```bash
export LLM_API_KEY=...            # LLM_BASE_URL, LLM_MODEL optional
python run_loop.py --proposer openai --prompt neutral --seed 1
```

Exit code is 0 on pass, 1 otherwise; `runs/<stamp>/acceptance.json` carries the
verdict and `run_log.txt` the full narrative. Prompts and raw responses are
written per turn.

### Read the verdict with the `credit` field, not just `passed`

A pass only says something about the *loop* if the separating constraint arrived
**after** the loop had given feedback. If it appears on the first proposal, the
prompt supplied it. `acceptance.json` records this:

```json
"credit": "loop_feedback" | "prompt" | "none",
"discovery": {"proposal_index": 2, "before_any_feedback": false, ...}
```

`credit: "prompt"` should be read as *not* demonstrating discovery.

### Prompt arms (`--prompt`)

My original prompt told the model to give predicates for "where the non-dominant
poles sit relative to the unity-gain frequency" — close enough to naming the
answer that a first-turn pass would have proved little. Three arms now separate
prompt from loop:

| arm | what it says about which conditions matter |
|---|---|
| `neutral` *(default)* | nothing — states the task only |
| `hinted` | names the concept, not the inequality (my original wording) |
| `whiteop` | White-Op's own step-6 wording, which gives `\|p_2\| > 2 x GBW` verbatim |

`whiteop` is a ceiling control and is independently interesting: their model was
handed the inequality as a worked example and still declined to use it.

Because this is a stochastic judgment step, the result worth reporting is the
**discovery rate over ~10 seeds per arm**, not a single run.

---

## Evidence the rest of the loop works

Steps 4–6 are never exercised on the run above, so they were verified separately
against `replay/whiteop_mzc_patched.json` — White-Op's iteration-1 set **plus the
guard its authors added by hand** after seeing the failure. That fixture is
documented history, clearly labelled, and is *not* the loop discovering anything.

**Iteration 1** (no promoted constraints) reproduced White-Op's failure exactly:

- optimizer drove `C_m` to its 1e-14 F lower bound, as theirs did
- its own formulas claimed GBW 15.9 GHz; the exact TF gives **50.3 MHz** (317×)
- claimed PM 45.0°; exact PM **28.7°**
- predicate C3 violated by **179 478×** → promoted, one predicate only

**Iteration 3** converged, all predicates holding and specs met on the exact TF:

| | This loop | White-Op's shipped iteration 2 |
|---|---|---|
| Gain | 71.42 dB | 67.24 dB |
| GBW | 935.3 kHz | 940 kHz |
| Phase margin | 66.98° | 67.02° |
| Power | 14.62 µW | 14.72 µW |

Arriving within ~1% of their published design by an independent route is good
corroboration of both the derivation and the metric extraction.

These runs reproduce across seeds 1–3 (`runs/patched_s*`), converging at
iteration 3 every time.

### Correction: an earlier number here was a single-seed artifact

I previously reported that adding C3 dropped step-3 error from **0.51 → 0.048**.
The 0.048 came from one seed at 80 sample points and does not hold up. Measured
across five seeds at 120 points (`tolerance_sweep.py`):

| approximation set | max relative error, per seed | verdict |
|---|---|---|
| White-Op's actual | 0.538, 0.541, 0.574, 0.759, 1.354 | always reject |
| + the `\|p_2\| >= 2*GBW` guard | 0.104, 0.140, 0.142, 0.212, 0.218 | should accept |

The guard still separates the two sets cleanly, so the conclusion stands — but
the margin is ~2.5×, not ~10×.

---

## Both traps held

Verified, not assumed:

- **VCCS direction** — `check_mzc.py` reports ratio `+1.000000000`, max deviation
  `3.36e-15`. Coefficients with an odd transconductance count match, so the sign
  convention is right.
- **SPICE precedence** — `G_2/6.28*5n` parses as `(G_2/6.28)*5n`; covered by a
  test asserting `C_prs1 = G_2/ω_t`.

Additionally, `derive.py` was cross-validated against a second, independently
written derivation (`src/wotrack/engine.py`, which handles the VCCS by negating
gm rather than swapping nodes) across **all nine** `tcasi2000` netlists — exact
symbolic agreement, zero difference. Two implementations agreeing, plus the match
to published coefficients, is what licenses treating the exact TF as ground truth.

---

## Findings

**None of White-Op's five stated MZC conditions separates |p₂| from GBW.** Each
admits designs down to `w_p2/w_GBW = 1.6e-5`, the same floor as the unconstrained
design space — they do not bound the ratio at all. This is asserted as a test
(`tests/test_acceptance.py`) with both controls, so it cannot pass vacuously.

**The acceptance criterion had to be defined carefully.** My first version graded
containment on the exact transfer function's |p₂| and unity-gain frequency, and
the canonical correct constraint `|p₂| ≥ 2·ω_GBW` *failed* it (exact-ratio floor
0.165). In the regime where the dominant-pole model collapses, the exact UGF stops
tracking anything a constraint can talk about. Containment is therefore graded on
the dominant-pole model quantities — fixed functions of the design variables, not
taken from the predicate under test, so it stays a real property of its feasible
set. The exact floor is measured and reported alongside. Reasoning is in
`acceptance.py`; positive and negative controls are in the tests.

---

## Bugs found and fixed during the build

Both were caught by the loop producing a suspicious result rather than a crash,
which is worth noting given the whole point is not confusing failure causes.

1. **Solver failure conflated with a code bug.** `except Exception` around the
   GEKKO call reported an `IndexError` in my own value extraction as
   `status=infeasible` — a Python bug presented as a design conclusion. Model
   building and result reading now propagate; only failures raised by `m.solve`
   count as infeasibility (`program.SolverFailure`).

2. **The loop could never terminate.** Predicate checking used a strict
   `ratio >= 1.0`. A *promoted* predicate is an active constraint, so the
   optimizer sits exactly on its boundary and the returned point satisfies it
   only to solver tolerance (observed slack 0.9991). The loop read its own
   constraints back as violated and wrongly concluded "the approximation set is
   wrong" while holding a design that met every spec. Fixed with
   `predicate.SOLVER_TOL = 5e-3`; real violations in these runs range from 9× to
   180 000×, so nothing is masked.

---

## Design rules, as implemented

- **Verified predicates accumulate, never replaced.** A proposal rejected by
  step 3 contributes no retained claims. `Ledger.add` is idempotent on a
  re-proposed claim (keeping the margin first accepted); an id reused for a
  different claim, or a claim opposing a retained one, is filed as a conflict
  and surfaced, with the retained predicate winning.
- **One promotion at a time** — `Ledger.next_promotion` returns the single
  smallest-slack violation.
- **Failure causes kept distinct** — local minimum (re-run multi-start with
  fresh seeds), predicate violation (promote), numerical solver failure (report
  without an infeasibility claim), and a demonstrably infeasible constant metric
  formula. Harness bugs propagate rather than becoming design conclusions.

  Normal runs only ever exercise the *predicate violation* branch, so the rest
  are covered directly in `tests/test_diagnosis.py`: conflict surfacing, id
  reuse, idempotent re-proposal, empty claimed regime, infeasible solve
  end-to-end, local-minimum detection, and a regression asserting a harness bug
  propagates instead of being reported as `infeasible`.

  One thing that fell out of writing those: **an unsatisfiable predicate set is
  caught at step 3, before the solver is ever invoked** — `sample_claimed_regime`
  finds no admissible point and the proposal is rejected as unverifiable. Solver
  infeasibility is therefore reserved for specs no design can meet, which is the
  cleaner split.
- **Specs are judged only against the exact TF.** Judging an approximation by its
  own formulas is how 377 MHz gets reported for an 8.5 MHz design.
- **Iteration cap 5**, non-convergence reported rather than looped.
- **Every LLM output logged verbatim** to `runs/<stamp>/`.

## Files

| File | Role |
|---|---|
| `netlist.py`, `derive.py` | unchanged from what you supplied, except `/home/claude` paths → `paths.py` |
| `predicate.py` | `Predicate` kept; `Ledger` extended with accumulation, conflicts, promotion |
| `proposer.py` | the single LLM call; OpenAI-compatible and replay backends |
| `verify_simp.py` | step 3 |
| `program.py` | GEKKO harness adapted from White-Op's step-7 program |
| `loop.py`, `run_loop.py` | orchestration and entry point |
| `acceptance.py` | the acceptance criterion |
| `replay/` | recorded proposals |
| `runs/` | run logs |

3. **The step-3 tolerance was too tight, and would have rejected correct work.**
   The default was 0.10. The sweep shows the seed-robust separation band is
   **(0.218, 0.538)** — so 0.10 sits *below* it and rejects correctly-guarded
   approximation sets on 4 of 5 seeds. A two-pole model carries 10–20% error even
   where it is valid; 0.10 was never a reachable bar. The default is now **0.34**,
   the geometric midpoint of the measured band, and default sampling rose from
   150 to 200 points because 80 was the source of the noise. Re-verified: the
   unguarded set is rejected on every seed, the guarded set converges on every
   seed.

   This is the one parameter I set from measurement rather than from the task
   spec, so the basis is worth checking: `tolerance_sweep.py` prints the band and
   flags the default if it falls outside.

---

## Does the feedback localize the missing condition?

`python feedback_diagnostics.py`

Discovery is the model's judgment and cannot be established offline. But a
weaker question can be: **when step 3 rejects, does the evidence it returns
point at the missing condition, or is it asking the model to guess?** Measured
as AUC — how well each candidate quantity separates diverged from held points
inside White-Op's claimed regime:

| quantity | AUC | median diverged | median held |
|---|---|---|---|
| `w_p2 / w_GBW` | **0.939** | 0.0104 | 0.222 |
| `b_1² / 4b_0b_2` (B1) | 0.918 | 8.54 | 77.0 |
| `C_m / C_prs1` | 0.757 | 0.424 | 9.86 |
| `A_1`, `G_f/G_1`, `C_L/C_prs1`, DC gain, `A_2` | 0.49–0.53 | — | — |

**The feedback narrows hard but does not single out one condition.** Five of
eight candidates sit at chance, so the evidence rules them out cleanly. But the
top two are within 0.02 of each other.

### The near-miss is a trap, and it is worth knowing about

A model reading that feedback could reasonably conclude "tighten B1" rather than
"add a constraint on pole position". That move **cannot work at any margin**:

```
B1 margin    1x -> admits 900/900 designs,  floor(w_p2/w_GBW) = 1.19e-05
B1 margin 1000x -> admits  58/900 designs,  floor            = 1.54e-05
B1 margin 10000x-> admits   4/900 designs,  floor            = n/a
|p_2| >= 1*w_GBW -> admits  88/900 designs,  floor            = 1.03
```

B1 constrains whether the poles are real and separated *from each other*; it
says nothing about where they sit relative to the unity-gain frequency. No
margin converts one into the other.

The loop handles this correctly — B1 gets promoted, specs still miss, and it
requests a revised set — but expect it to cost an iteration, and expect some
runs to spend their whole 5-iteration budget there. This is the most likely way
a genuine acceptance run fails, and it is a property of the problem rather than
of the prompt.

It also confirms the acceptance criterion is doing real work: being behavioural,
it credits only what actually moves the floor, so a tightened B1 is scored as
the failure it is.

## Scoring step 3: the aggregator was the problem, not the metric

Pointwise `|H(jω)|` error is dominated by whichever single frequency is worst,
which seemed a plausible reason the separation is only 2.5×. Scoring on the
quantities the design is specified on looked like the fix. First measurement
said it was *worse* — no separating band at all. That was a wrong conclusion,
and chasing the outlier explained why.

**The outlier is real, not a detection artifact.** At the worst point the
crossing detection is clean (one unity crossing, well inside the grid) and gain
agrees to 14 digits. The entire error is GBW: exact 1.20 MHz against 1.81 MHz.
The design is `G_f/G_1 = 85` with `PM = 164°` — admitted by the predicates,
but nothing anyone would build. `max` over such a population is fragile.

| scoring | guarded max | unguarded min | separation |
|---|---|---|---|
| pointwise `\|H\|`, max | 0.218 | 0.538 | 2.46× |
| Gain/GBW/PM, max | 0.502 | 0.361 | **none** |
| Gain/GBW/PM, 95th pct | 0.055 | 0.272 | 4.97× |
| Gain/GBW/PM, max over *selectable* designs | 0.0149 | 0.0991 | **6.66×** |

"Selectable" means designs the **simplified model believes meet spec** — the
population the optimizer can actually choose from. Filtering on the *exact*
response instead scores identically here but is conceptually wrong: it would
discard White-Op's own failure, whose exact PM was 6°. The 95th-percentile
variant also works, but it discards the worst 5% by construction, and a corner
is exactly what this is hunting.

Implemented as `score="selectable"` (25–46 of 120 samples survive the filter;
at tolerance 0.05 the guarded set scores 0.011–0.015 and the unguarded
0.099–0.297 across seeds).

**Default remains `score="response"`.** The evidence is 2.7× better separation,
consistent across five seeds — but it comes from one topology and two
hand-made fixtures. Changing the load-bearing criterion on that basis would be
over-reaching. Recommend switching once it has been checked against real model
proposals, or against a second topology.

## Open

- **The original 30-run archive is missing.** The historical 76% and 7/9
  false-success figures cannot be recalculated from this checkout.
- **Discovery and convergence remain separate.** In the completed corrected
  subset, 5/12 retained a guard, 4/12 converged, and 1/12 did both. The other
  18 intended runs were credit-interrupted. See [LIVE_COHORT.md](LIVE_COHORT.md).
- **The other prompt arms have not been rerun under the current gate.** The
  neutral arm is the only corrected live batch in this review.
- **The separation margin is ~2.5×, not large.** If a future proposal lands
  between 0.22 and 0.54 the verdict becomes genuinely ambiguous rather than
  merely seed-sensitive. Worth revisiting if that happens, rather than widening
  the tolerance to make it go away.
