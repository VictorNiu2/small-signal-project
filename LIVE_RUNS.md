# Live neutral-prompt rerun (2026-09-24)

**Historical debugging snapshot:** these runs predate the phase-quadrant fix,
scaled promoted constraints, solver warm starts, and boundary probes now in the
code. Accepted formulas using `atan2(y, x)` could be mistranslated when `x < 0`,
causing false solver failures. These rates should not be pooled with or used as
an estimate for the corrected pipeline; the records below remain unchanged evidence
of the earlier run. The corrected-pipeline subset and its API-credit cutoff are
documented in [LIVE_COHORT.md](LIVE_COHORT.md).

Ten separate `gpt-5.5` API runs used `run_loop.py --proposer openai --prompt
neutral --seed N` for N = 0–9. Each run allowed five iterations, 12 GEKKO
starts per solve, 200 verification points, and the current 0.34 verification
tolerance. The gate also required at least 20 spec-selectable points for the
submitted metric formulas. These are new runs under the current verification
contract; they do not reconstruct the missing historical 30-run archive or its
76% false-success statistic.

| Seed | Final outcome | Verified separating guard | Credit | Exact-spec design found |
|---:|---|---|---|---|
| 0 | iteration cap | yes | loop feedback | no |
| 1 | iteration cap | yes | loop feedback | no |
| 2 | iteration cap | yes | loop feedback | yes, with 2 predicates violated |
| 3 | iteration cap | no | none | no |
| 4 | iteration cap | yes | loop feedback | no |
| 5 | converged | no | none | yes, with 0 predicates violated |
| 6 | iteration cap | no | none | no |
| 7 | iteration cap | no | none | no |
| 8 | iteration cap | no | none | no |
| 9 | iteration cap | yes | loop feedback | no |

The loop found a verified separating guard after feedback in **5/10** runs.
It converged to a design meeting the exact specifications in **1/10** runs.
No run did both. Seed 2 also found a design meeting the exact specifications,
but two retained predicates failed there, so it was not a converged result.
The seed 5 exact design measured 60.00 dB gain, 5.093 MHz unity-gain frequency,
51.74° phase margin, and 4.446 µW power.

Re-scoring these ten logs in White-Op mode finds five solved design points.
The model's formulas call all five good; the exact response disagrees on three
(3/5 false successes). Only three runs reached a self-declared success, and
the first such design was wrong in all three (3/3). This is a very small,
selected sample under the new gate, so it does not replace the historical
76% or 7/9 estimates. Recalculate it with:

```bash
python whiteop_mode.py --runs-dir evidence/live_neutral_2026-09-24 --expect-live-runs 10 --expect-replay-runs 0
```

`acceptance.passed` means the accepted predicate set includes a behaviorally
separating pole guard. It does not imply a feasible final optimization result.
Conversely, seed 5 met every exact specification without a predicate that
passes this particular guard-discovery criterion. These are separate outcomes.

The ten `acceptance.json` and `run_log.txt` pairs are tracked under
`evidence/live_neutral_2026-09-24/`. The complete local records, including
prompts and raw model responses, are under ignored
`reports/live_calibration_fixed/seed_0` through `seed_9`. No API key was found
in the saved records. The summary was checked against every final
`acceptance.json` after replaying saved responses through the finalized code.
API output can vary on a fresh run; the integer seed controls the local
verification and solver draws, not the model's generation.

## Offline regression with the corrected optimizer

The final accepted seed-0 proposal is saved as
`replay/live_seed0_phase_quadrant.json`. Replaying that one proposal from the
start, without an API call, now converges in five iterations with all 12 solver
starts converging on each solve. The exact response of the final design is
61.37 dB gain, 6.384 MHz unity frequency, 77.01° phase margin, and 15.02 µW
power. The coefficient-ratio guard criterion also passes. Reproduce it with:

```bash
python run_loop.py --proposer replay --replay replay/live_seed0_phase_quadrant.json \
  --seed 4 --max-iterations 5 --starts 12 --verify-points 200
```

This replays one saved proposal as iteration 1; it does not reconstruct the
original ten-run sequence or establish a new cohort success rate.
The replay is also a full-pipeline regression test in
`tests/test_pipeline_validation.py`.
