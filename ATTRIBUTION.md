# Attribution

This project builds on **White-Op** — <https://github.com/zhchenfdu/whiteop>,
arXiv 2601.21321 — which is MIT licensed.

## Material derived from White-Op

| Here | Origin |
|---|---|
| `external/whiteop_examples/*.sp` | the nine `white_op/examples/tcasi2000` behavioral netlists, vendored unmodified |
| `program.py` | adapted from `iteration_01/python_codes/..._code1.py`: the scaled variable set, bounds, FoM objective and multi-start pattern |
| `replay/whiteop_mzc_iter01.json` | transcribed from the released steps 4–6 of `experiments/MZC_design_example/iteration_01` |
| `replay/whiteop_mzc_patched.json` | the same set plus the guard White-Op's authors added by hand after the iteration-1 failure |
| `proposer.py` `PROMPT_VARIANTS["whiteop"]` | near-verbatim from `prompts/step6_*.md` |
| `tests/reference_mzc.py` | the `<raw_hs>` coefficients published in the step-3 log |

Design specifications (Gain > 60 dB, GBW > 0.5 MHz, PM ∈ [45°, 90°],
Power < 250 µW, C_L = 10 pF, R_L = 10 MΩ) and the power model
`P_µW = 0.09·(G_1+G_2+G_f)·1e6` are White-Op's, used unchanged.

The topology library is from Leung & Mok, *TCAS-I* 2001 (White-Op's ref [35]).

## Original starting files

`netlist.py`, `derive.py`, `predicate.py`, `check_mzc.py` and `demo_mzc.py` were
supplied at the start of this build. `netlist.py` and `derive.py` are unchanged
apart from replacing hardcoded `/home/claude/...` paths with `paths.py`.
`predicate.py` keeps the original `Predicate` class; `Ledger` was extended with
monotonic accumulation, conflict surfacing and promotion.

## Licensing

Not yet chosen. White-Op is MIT, so a permissive licence is compatible; the
vendored netlists and adapted solver program should keep the notice above
whatever you pick.
