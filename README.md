# wotrack — LLM-guided symbolic op-amp design with tracked reasoning

> **The approximation-tracking design loop is built** — see
> [BUILD_NOTES.md](BUILD_NOTES.md) for how to run it, the acceptance-test verdict,
> and findings. Entry point: `python run_loop.py`.
>
> **Headline result.** Scored by the LLM's own metric formulas instead of the
> engine, **76% of accepted designs actually miss spec** (26/34 live points) —
> with **zero** errors in the safe direction, because the optimizer seeks out
> where the approximation is optimistic.
>
> The control shows this is *not* about LLMs: the same optimizer against a
> **textbook hand-derived** two-stage Miller model fails **100%** of the time,
> while a **careful hand derivation with an enforced, correct validity guard**
> fails **0%**. Any closed-form model gets exploited unless its validity
> conditions are both right and enforced — which is what the engine exists to
> detect.
>
> `python whiteop_mode.py` and `python control_textbook.py` reproduce both.


Prototype for the thesis in `whiteop_prototype_brief.md`: the **symbolic engine owns
the mechanical derivation**, the **LLM owns the judgment**, and every judgment is
recorded as a revisable object with a checkable validity condition.

Stages 1 and 2 of the brief are implemented and tested, plus the verification
sweep. Stage 0 (reproducing White-Op's LLM run end-to-end) is blocked on
credentials — see [Blockers](#blockers).

```bash
python -m venv .venv && .venv/Scripts/pip install -r requirements.txt
.venv/Scripts/python -m pytest -q                      # 46 tests
.venv/Scripts/python scripts/survey_topologies.py      # all 9 exact transfer functions
.venv/Scripts/python scripts/demo_mzc_attribution.py   # the headline result
```

---

## Headline result

**White-Op's iteration-1 MZC design has a true phase margin of ~6°, while its own
analytic model reported 64.42°. The condition that would have caught this was
stated in step 6 and then never became an optimizer constraint.**

| | White-Op's analytic model | Exact (engine-derived) |
|---|---|---|
| GBW | 377.613 MHz | 8.51 MHz |
| Phase margin | 64.42° | **6.14°** |

Every number above is reproducible from files shipped in the White-Op repo. The
`377.613116 MHz` in their `iter01_..._perf.txt` is exactly `G_1/(2π·C_m)` — the
single-pole formula, evaluated at a point where it no longer holds.

**The mechanism.** Step 6 derives `GBW = G_1/(2πC_m)` and
`|p_2| = G_2·C_m/(C_L·(C_m+C_prs1))`, and states the guard `|p_2| > 2×GBW`. The
step-7 GEKKO model then constrains gain, GBW, power, PM, and three "extra
constraints" (A2, B1, C1) — but **not** that guard. So the optimizer drove `C_m`
down to exactly its A2 lower bound `G_1·C_L/(G_2·A_1)` = 1.0e-14 F, where:

- `C_m / C_prs1 = 0.042` — the Miller cap is 24× *smaller* than the parasitic it
  was supposed to dominate;
- `|p_2| / (2·ω_GBW) = 2.5e-4` — the guard is violated by a factor of ~4000.

The PM constraint that *was* enforced is built from the same broken `w_p2`, so it
was satisfiable and physically meaningless at the same time. **The model and its
own check were the same artifact.** That is the failure this project exists to
make impossible.

---

## What was built

### Stage 1 — engine-owned derivation (`src/wotrack/spice.py`, `engine.py`)

HSPICE behavioral netlist → exact symbolic transfer function, with no LLM in the
path. Replaces White-Op steps 2–3 (KCL in prose, then Cramer's rule in prose).

The headline check, `tests/test_engine.py`:

```
H_engine - H_paper == 0
```

against the `<raw_hs>` block White-Op published for MZC — exact, not numeric.
Coefficients are also compared term-by-term up to a common scale factor.

All nine Leung & Mok topologies derive, in under 7 s each:

| Topology | Poles | Zeros | | Topology | Poles | Zeros |
|---|---|---|---|---|---|---|
| SMC | 2 | 1 | | MNMC | 3 | 2 |
| SMCNR | 3 | 1 | | NGCC | 3 | 2 |
| MZC | 2 | 1 | | NMCF | 3 | 2 |
| NMC | 3 | 2 | | DFCFC | 4 | 3 |
| NMCNR | 4 | 2 | | | | |

Full coefficient listings: `reports/topology_survey.md`.

### Stage 2 — the decision log (`decisions.py`, `conditions.py`)

Each topology choice and approximation is a first-class object
`{id, type, choice, reasoning, validity_condition, status, history}`, persisted
to JSON/Markdown. Two rules are enforced in code:

- **An approximation without a validity condition is rejected at construction.**
  An untracked approximation is exactly what the log exists to prevent.
- **Conditions are gradable, not boolean.** `A >> B` holds when `|A|/|B| ≥ margin`
  (default 10), and `slack = ratio/margin` says *how comfortably*. A condition
  sitting at slack 1.05 is the one to worry about.

`Condition.as_optimizer_constraint()` turns `p_2 >> GBW` into `p_2 >= 10*(GBW)` —
the step that was missing in White-Op.

**Failure attribution** (`attribute_failure`) implements the brief's
disambiguation rule, and the ordering is the whole point: a violated
approximation means the derivation handed to the optimizer did not describe that
design point, so *nothing can yet be concluded about the topology*. Only when
every condition holds **and** the solve converged **and** specs still miss is the
topology itself implicated.

### Verification sweep (`verify.py`)

Simplified-vs-exact symbolic comparison across a log-uniform parameter sweep — no
simulator, so any disagreement is approximation error and nothing else. A point
where the simplified model diverges **and no tracked condition is violated** is a
validity condition the LLM failed to state; the report calls these `unexplained`.

**The detector is validated by ablation** rather than by assertion. With
White-Op's full stated condition set, 275 of 276 diverged points are explained.
Drop the one unenforced condition (`p_2 > 2·ω_GBW`) and unexplained jumps
**1 → 115**. The detector fires when and only when something is genuinely absent.

Independent validation of the numerics: our exact-TF metrics reproduce White-Op's
separately-reported iteration-2 results — gain 67.24 dB, GBW 0.94 MHz,
PM 67.02° — to within 0.5°, by a completely different numerical path.

---

## Corrections to the brief

Four claims in `whiteop_prototype_brief.md` do not survive contact with the repo.
Three of them make the work *easier*.

1. **All nine netlists ship, not just MZC.** `white_op/examples/tcasi2000/`
   contains SMC, SMCNR, MZC, NMC, NMCNR, MNMC, NGCC, NMCF and DFCFC. The brief's
   risk "netlists for the non-MZC topologies must be built from the Leung-Mok
   paper" is void, and the listed first-prototype target (MZC + one 3rd-order
   topology) can be the full library instead.

2. **There is no LangGraph orchestration.** `langgraph` and `langchain-openai`
   are in `requirements.txt` but imported nowhere; `grep` for them across all
   `*.py` returns zero hits. `p2m/pipeline.py` is a hand-rolled `requests` loop.
   State is a linear chat transcript (`self.messages`) plus tagged extractions
   (`<raw_eq>`, `<raw_hs>`, …) written to disk — which is *why* it re-reasons
   each iteration instead of keeping decisions as objects. Good news for us: the
   decision log slots in as a side-channel plus prompt injection, not a graph
   rewrite.

3. **The MZC failure mode is subtler than "a missing validity condition".** The
   brief says `|p2| > GBW` "held at the nominal design but broke once the
   optimizer pushed `Cm` to its bound, and nothing enforced it." The second half
   is exactly right and now has receipts. The first half is not: the condition
   was **stated**, and step 6 explicitly reasoned its way *out* of enforcing it,
   calling the heuristic "too conservative or inaccurate when an LHP zero is
   present" and substituting an arctangent PM formula built on the same
   approximate `w_p2`. So the gap is **enforcement, not statement** — which
   argues the highest-value part of the architecture is the mechanical
   condition→constraint path, not better prompting for condition discovery.

4. **A sign-convention trap that would silently corrupt every derivation.**
   Lcapy's VCCS is the *opposite* sign to SPICE: `G1 out 0 in 0 gm` sinks current
   in SPICE (inverting) and sources it in Lcapy. Translated naively, MZC's
   pole-splitting term comes out `−G_2·C_m` instead of `+G_2·C_m` — a
   plausible-looking transfer function describing an unstable amplifier. Every
   transconductance is negated on translation, pinned by
   `test_vccs_sign_matches_spice_not_lcapy` and
   `test_miller_term_sign_in_denominator`. Worth flagging because it is precisely
   the class of error an engine is supposed to rule out by construction, and it
   is invisible without a reference to check against.

A fifth, smaller item: Lcapy returns symbols carrying SymPy assumptions, so its
`s` is not `sympy.Symbol('s')`. Left alone, every `Poly(expr, s)` silently sees a
constant and reports degree 0. `engine.canonicalise()` strips assumptions by name.

---

## Blockers

**Stage 0 (reproduce White-Op's MZC run end-to-end) cannot run here.** It needs:

- an **OpenAI-compatible API key and endpoint** (`--base-url`, `--api-key`,
  `--model`) — none configured in this environment;
- **HSPICE** for step 8 (`--hspice-path`) — not installed.

Neither is something I can supply. Note the workaround this project already
provides: steps 2–3 and the approximation check no longer *need* either, which is
why Stages 1–2 were completed first and validated against White-Op's shipped
logs instead of against a live run.

Also out of reach until then: transistor-level mapping (`gmid_map/`) additionally
requires Cadence Spectre and PDK/LUT paths.

---

## Layout

```
src/wotrack/
  spice.py         HSPICE behavioral netlist parser (SPICE suffixes, value expressions)
  engine.py        Lcapy/SymPy exact transfer function; SPICE<->Lcapy sign handling
  conditions.py    checkable validity conditions; condition -> optimizer constraint
  decisions.py     the decision log, revision, and failure attribution
  verify.py        simplified-vs-exact metrics, comparison and sweep detector
  mzc_whiteop.py   White-Op's own MZC model + stated conditions, transcribed
scripts/
  survey_topologies.py     exact TF for all nine topologies -> reports/
  demo_mzc_attribution.py  the headline result, end to end
tests/                     46 tests
external/whiteop_examples/ the nine netlists, vendored
reports/                   generated output
```

Upstream White-Op is cloned separately at `../whiteop` (commit `2a4c9b21`) and is
not modified.

---

## Next steps

1. **Wire the revision loop (Stage 3).** The pieces exist —
   `attribute_failure` names the cause, `as_optimizer_constraint()` renders the
   fix — but nothing yet adds a constraint and re-solves. Needs the lazy-addition
   rule from the brief plus the stopping rule (max iterations / no new violation),
   and a numerical solver. GEKKO is White-Op's choice; `scipy.optimize` would
   avoid a dependency for the prototype.
2. **Escalate to a topology change on a 3rd-order topology.** NMC or NMCF, to
   demonstrate the outer loop and produce the brief's "correctly attributed
   failure" deliverable. The engine already handles all nine.
3. **Unblock Stage 0** once an API key is available, then compare convergence and
   attribution against the baseline.
4. **Reduce condition over-conservatism.** The sweep reports ~70/400 points where
   a condition fires although the approximation actually held. Harmless for
   correctness, but it costs the optimizer feasible design space.
