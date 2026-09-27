# Frozen live evaluation and behavioral validation (updated 2026-09-27)

## Scope and interruption

The live loop ran from commit `f28af24919f6637f04827b55f0261bf3305a537b`
with `gpt-5.5`, the neutral prompt, five iterations, 12 GEKKO starts, 200
verification points, and tolerance 0.34. Seeds 0–29 were attempted. The first
credit cutoff left 12 completed runs; a funded retry completed 12 more before
credits ran out again. **Twenty-four runs completed; seeds 24–29 remain
credit-interrupted** and are excluded from every outcome denominator. Seed 24
has partial model responses. The incomplete cohort may be biased by the credit
cutoffs.

The integer seed fixes local verifier and solver draws. It does not fix the
model's generation. [The current manifest](evidence/live_frozen_f28af24_2026-09-27/manifest.json),
logs, acceptance records, and parsed proposals are tracked under
`evidence/live_frozen_f28af24_2026-09-27/`. Complete prompts, raw model
responses, and driver output are preserved in two archives there, each with a
SHA-256 digest in the manifest. A credential-pattern scan found no saved API
key. The [earlier 12-run snapshot](evidence/live_frozen_f28af24_2026-09-24/manifest.json)
is retained unchanged.

## Completed-run results

| Measure | Count | Wilson 95% interval |
|---|---:|---:|
| Converged: exact specs and retained predicates satisfied | 8/24 | 18–53% |
| Exact-spec design found at any iteration, including later-invalidated predicates | 15/24 | 43–79% |
| Verified coefficient-ratio separation by a retained predicate or their conjunction | 10/24 | 24–61% |
| Joint guard from all retained predicates | 6/24 | 12–45% |
| Guard credited to loop feedback | 8/24 | 18–53% |
| Converged and retained a guard | 2/24 | 2–26% |

The proposer's formulas called a design good in 18 completed runs. For the
first such design in each run, the exact behavioral response disagreed in
**13/18** (Wilson 95% interval 49–88%). Across all 39 solved points, the
disagreement was 13/39; those points are correlated within runs. These are
measurements of the completed subset, not a full 30-run estimate.

| Seed | Final outcome | Guard | Joint guard | Exact-spec design found | Predicates violated at best design |
|---:|---|:---:|:---:|:---:|---:|
| 0 | converged | no | no | yes | 0 |
| 1 | iteration cap | yes | no | yes | 2 |
| 2 | iteration cap | no | no | no | — |
| 3 | converged | no | no | yes | 0 |
| 4 | solver failed | yes | no | yes | 1 |
| 5 | converged | no | no | yes | 0 |
| 6 | iteration cap | no | no | yes | 1 |
| 7 | iteration cap | no | no | no | — |
| 8 | iteration cap | yes | yes | yes | 1 |
| 9 | converged | no | no | yes | 0 |
| 10 | iteration cap | no | no | no | — |
| 11 | iteration cap | no | no | no | — |
| 12 | iteration cap | yes | yes | yes | 1 |
| 13 | iteration cap | yes | no | yes | 1 |
| 14 | iteration cap | yes | yes | no | — |
| 15 | converged | yes | yes | yes | 0 |
| 16 | iteration cap | no | no | no | — |
| 17 | converged | no | no | yes | 0 |
| 18 | iteration cap | yes | yes | no | — |
| 19 | iteration cap | no | no | no | — |
| 20 | converged | yes | yes | yes | 0 |
| 21 | iteration cap | yes | no | no | — |
| 22 | converged | no | no | yes | 0 |
| 23 | solver failed | no | no | yes | 1 |

`Guard` is a sampled separation of the **engine's coefficient-ratio estimates**.
It is an approximation-domain diagnostic. The acceptance report also grades
all retained predicates together and reports the exact pole/unity ratio among
sampled stable designs that meet the exact specifications. Six runs retained
a joint guard. These finite-sample results are not global guarantees or
transistor-level measurements.

Recompute the completed-run results with:

```bash
python scripts/summarize_live_cohort.py evidence/live_frozen_f28af24_2026-09-27/completed --expect 24
python whiteop_mode.py --runs-dir evidence/live_frozen_f28af24_2026-09-27/completed --expect-live-runs 24 --expect-replay-runs 0
```

## Independent AC simulation

`scripts/crosscheck_ngspice.py` builds a numeric SPICE deck directly from the
vendored behavioral netlist and runs ngspice 47. The symbolic path uses Lcapy
and SymPy. Across White-Op's published failed and accepted designs and an
optimized replay, the maximum relative **complex** response error was
`1.1e-8`; the largest phase-margin difference was 0.030°. The full values are
in [the simulator record](evidence/ngspice_crosscheck_2026-09-24.txt). A new
live optimized design from seed 0 [also matched](evidence/ngspice_live_seed0_2026-09-24.json)
to `9.0e-9` maximum complex response error, 12 Hz in unity frequency, and
0.001° in phase margin.

The independent check now covers **all 15** completed runs that saved an
exact-spec design. All 15 matched ngspice: maximum complex response error
`1.06e-8`, maximum relative unity-frequency difference `2.43e-6`, and maximum
phase-margin difference `0.0051°`. These are checks of the behavioral circuit
at the saved designs, not transistor-level validation. The per-design values
are in [the current live audit](evidence/live_frozen_f28af24_2026-09-27/ngspice.json).

```bash
python scripts/crosscheck_ngspice.py  # requires ngspice
python scripts/audit_live_ngspice.py evidence/live_frozen_f28af24_2026-09-27/completed --expect 15
```

## Resuming the interrupted cohort

Seeds 24–29 still require funded API credits. To keep their results
comparable, run them from the original frozen commit `f28af24` with the same
model and settings, using a fresh ignored output directory. Seed 24 has cached
prompt, model, and response files in the second raw-record archive; copy
those files into its new run directory to reuse responses already obtained.
The frozen driver skips any directory that still has an `acceptance.json`,
including a billing-interrupted one, so start the retry without that file
while preserving the earlier record separately. Merge only fully completed
records into the cohort report and leave all credit failures out of outcome
denominators.

The current driver recognizes the structured `credit_balance_exhausted` code,
archives interrupted records when given `--retry-credit-interrupted`, and
stops launching new seeds after a fresh billing error. These driver changes
apply to future cohorts; they do not change the frozen experimental revision.

## Verifier stress checks

`scripts/stress_verify.py` rechecked the saved replay and the completed live
seed-15 proposal on three independent 300-point holdout draws each and local
perturbations near a saved design or a selectable point. Both passed all
holdouts. Their maximum selectable formula errors were 0.019 and 0.213,
respectively, under the 0.34 limit. Among 2,339 formula-selected perturbations
for the saved replay, **one** was a real specification flip: predicted unity
frequency 500,365 Hz versus root-refined exact 499,827 Hz, just below the
500,000 Hz floor. Nine other apparent flips disappeared when the coarse grid
was replaced by the root-refined metric evaluator. The live seed-15 local
sample had no flip among 158 formula-selected designs. This shows why the
loop's final exact specification check is necessary even after formula
verification. The search can still miss narrow bad regions; it is not a proof
over the continuous design space. The detailed [saved replay](evidence/stress_saved_replay.json)
and [live seed-15](evidence/stress_live_seed15.json) audit outputs are tracked.

```bash
python scripts/stress_verify.py
python scripts/stress_verify.py --proposal evidence/live_frozen_f28af24_2026-09-24/completed/seed_15/iter01_proposal_raw.json --design evidence/live_frozen_f28af24_2026-09-24/completed/seed_15/acceptance.json
```

## Physical validation boundary

The repository supplies only behavioral R/C/VCCS netlists. It has no
transistor-level MZC netlist, device models, or process design kit, so the AC
comparison validates the behavioral derivation and metric extraction only.
Transistor-level gain, phase margin, power, loading, and process/voltage/
temperature or mismatch behavior cannot be measured from these files. Those
checks require the actual circuit, models, parameter mapping, and operating
conditions.

The original historical 30-run archive remains unavailable. Its 76% and 7/9
figures are separate historical claims and cannot be audited here.
