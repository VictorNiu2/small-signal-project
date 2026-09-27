# Frozen live evaluation and behavioral validation (2026-09-24)

## Scope and interruption

The live loop ran from commit `f28af24919f6637f04827b55f0261bf3305a537b`
with `gpt-5.5`, the neutral prompt, five iterations, 12 GEKKO starts, 200
verification points, and tolerance 0.34. Seeds 0–29 were attempted. **Only 12
runs completed.** The other 18 received the API message `no credits remaining`;
seeds 7 and 14 had partial responses before that error. The interrupted runs
are retained as evidence but excluded from all outcome denominators. This is
an incomplete cohort and may be biased by the credit cutoff.

The integer seed fixes local verifier and solver draws. It does not fix the
model's generation. [The manifest](evidence/live_frozen_f28af24_2026-09-24/manifest.json),
logs, acceptance records, and parsed proposals are tracked under
`evidence/live_frozen_f28af24_2026-09-24/`. Complete prompts, raw model
responses, and driver output are preserved in its `raw_records.tar.gz` archive;
the manifest records its SHA-256 digest. A credential-pattern scan found no
saved API key.

## Completed-run results

| Measure | Count | Wilson 95% interval |
|---|---:|---:|
| Converged: exact specs and retained predicates satisfied | 4/12 | 14–61% |
| Exact-spec design found at any iteration, including later-invalidated predicates | 9/12 | 47–91% |
| Verified coefficient-ratio separation by a retained predicate or their conjunction | 5/12 | 19–68% |
| Guard credited to loop feedback | 3/12 | 9–53% |
| Converged and retained a guard | 1/12 | 1–35% |

The proposer's formulas called a design good in nine completed runs. For the
first such design in each run, the exact behavioral response disagreed in **6/9**
(Wilson 95% interval 35–88%). Across all 24 solved points, the disagreement
was 6/24; those points are correlated within runs. These measurements describe
only the completed subset. They do not supersede a full 30-run estimate.

| Seed | Final outcome | Guard | Joint guard | Exact-spec design found | Predicates violated at best design |
|---:|---|:---:|:---:|:---:|---:|
| 0 | converged | no | no | yes | 0 |
| 1 | iteration cap | yes | no | yes | 2 |
| 2 | iteration cap | no | no | no | — |
| 3 | converged | no | no | yes | 0 |
| 4 | solver failed | yes | no | yes | 1 |
| 5 | converged | no | no | yes | 0 |
| 6 | iteration cap | no | no | yes | 1 |
| 10 | iteration cap | no | no | no | — |
| 11 | iteration cap | no | no | no | — |
| 12 | iteration cap | yes | yes | yes | 1 |
| 13 | iteration cap | yes | no | yes | 1 |
| 15 | converged | yes | yes | yes | 0 |

`Guard` is a sampled separation of the **engine's coefficient-ratio estimates**.
It is an approximation-domain diagnostic. The acceptance report also grades
all retained predicates together and reports the exact pole/unity ratio among
sampled stable designs that meet the exact specifications. The joint guard
passed in seeds 12 and 15; their sampled physical-ratio floors in that subset
were 2.15 and 1.47, respectively. These finite-sample floors are not global
guarantees or transistor-level measurements.

Recompute the completed-run results with:

```bash
python scripts/summarize_live_cohort.py evidence/live_frozen_f28af24_2026-09-24/completed --expect 12
python whiteop_mode.py --runs-dir evidence/live_frozen_f28af24_2026-09-24/completed --expect-live-runs 12 --expect-replay-runs 0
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

The independent check now covers **all nine** completed runs that saved an
exact-spec design. All nine matched ngspice: maximum complex response error
`1.02e-8`, maximum relative unity-frequency difference `2.43e-6`, and maximum
phase-margin difference `0.0011°`. These are checks of the behavioral circuit
at the saved designs, not transistor-level validation. The per-design values
are in [the full live audit](evidence/ngspice_live_all_best_2026-09-27.json).

```bash
python scripts/crosscheck_ngspice.py  # requires ngspice
python scripts/audit_live_ngspice.py evidence/live_frozen_f28af24_2026-09-24/completed --expect 9
```

## Resuming the interrupted cohort

The 18 interrupted seeds require funded API credits. To keep their results
comparable, run them from the original frozen commit `f28af24` with the same
model and settings, using a fresh ignored output directory. Seed 7 and 14
have cached prompt, model, and response files in the raw-record archive;
copy those files into the corresponding new run directories to reuse responses
already obtained. The frozen driver skips any directory that still has an
`acceptance.json`, including a billing-interrupted one, so start the retry
without that file while preserving the earlier record separately. Merge only
fully completed records into the cohort report and leave all credit failures
out of outcome denominators.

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
