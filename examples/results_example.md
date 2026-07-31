# Results — regenerated 2026-07-30 20:54:16

- commit: `f3977fb`  **(working tree dirty)**
- python: 3.10.2 on Windows

Produced by `python reproduce.py`. Live LLM runs are not re-executed —
they are stochastic and cost money; their logs under `runs/` are the
primary record and `whiteop_mode.py` re-scores them. Everything else is
deterministic and rebuilt from scratch.

## Test suite  (151s)

```
76 passed, 17 warnings in 150.65s (0:02:30)
```

## Derivation vs White-Op's published coefficients

`python check_mzc.py`  (13s)

```
Lcapy derived MZC in 0.47s  ->  N order 1, D order 2
Paper (Key response 3) reports  ->  N order 1, D order 2

H_lcapy / H_paper over 300 random parameter draws:
  ratio          = +1.000000000 +2.31e-16j
  max deviation  = 3.36e-15  (constant ratio => same transfer function)

  VERDICT: MATCH
```

## Predicate checker against the released iterations

`python demo_mzc.py`  (2s)

```
=== iteration 1  (paper: FAILED, PM 6.1 deg) ===
    C_m = 1.000e-14
    exact poles (Hz):   5.426e+04, 4.590e+05
    theoretical GBW:    3.776e+08 Hz
    [OK  ] A3: CL >> Cp1 (drop Cp1 from b2)
           slack ratio = 4.235
    [FAIL] C3: |p2| must stay outside GBW for single-pole roll-off
           slack ratio = 0.0005079  <- violated by 1969x

=== iteration 2  (paper: accepted) ===
    C_m = 1.502e-12
    exact poles (Hz):   4.444e+02, 2.175e+06
    theoretical GBW:    1.060e+06 Hz
    [OK  ] A3: CL >> Cp1 (drop Cp1 from b2)
           slack ratio = 8.764
    [OK  ] C3: |p2| must stay outside GBW for single-pole roll-off
           slack ratio = 2
```

## Headline: scoring designs by the LLM's own formulas

`python whiteop_mode.py`  (1s)

```
65 solved design point(s) across 30 run(s)
  live LLM runs: 12   replay-fixture runs: 18

=== LIVE LLM RUNS ONLY (all points, correlated within a run): 35 solved design point(s) ===
  LLM's own formulas call GOOD  : 34
    exact TF agrees             : 8
    exact TF disagrees          : 26
  approximate bad, exact good   : 0
  FALSE-SUCCESS RATE            : 76%  (26/34)
  PM error (deg): median 19.72  max 21.33

=== replay-fixture runs: 30 solved design point(s) ===
  LLM's own formulas call GOOD  : 20
    exact TF agrees             : 20
    exact TF disagrees          : 0
  approximate bad, exact good   : 0
  FALSE-SUCCESS RATE            : 0%  (0/20)
  PM error (deg): median 2.87  max 16.31

=== all runs combined: 65 solved design point(s) ===
  LLM's own formulas call GOOD  : 54
    exact TF agrees             : 28
    exact TF disagrees          : 26
  approximate bad, exact good   : 0
  FALSE-SUCCESS RATE            : 48%  (26/54)
  PM error (deg): median 11.22  max 21.33

=== LIVE, ONE POINT PER RUN (independent) ===
  runs that reached a self-declared success: 9
  ...of which the exact TF says MISS       : 7
  FALSE-SUCCESS RATE                       : 78%  (7/9)
  95% interval (Wilson)                    : 45% - 94%

  worst case:
    run acc_neutral_s1
    Gain_dB   claimed        71.6526   actual         71.654
    GBW_Hz    claimed    1.56003e+07   actual    5.08866e+06
    PM_deg    claimed             45   actual        23.6689
    Power_uW  claimed           91.8   actual           91.8

    For comparison, White-Op's published MZC iteration 1 claimed
    PM 64.42 deg and GBW 377.6 MHz; the exact values are 6.14 deg
    and 8.51 MHz.

  approximate-vs-exact error over all 65 points:
    PM  (deg): median 11.22   p90 21.33   max 21.33
    GBW (rel): median 1.882   p90 315.628   max 337.123
```

## Step-3 tolerance sensitivity

`python tolerance_sweep.py`  (3s)

```
Step-3 verification error across 5 sampling seeds, 120 points each

White-Op's actual set (no p2/GBW guard)
  pointwise |H|      : 0.5738, 1.355, 0.7587, 0.5379, 0.5405
  Gain/GBW/PM        : 0.371, 0.4033, 0.3855, 0.3983, 0.3614

same set + the hand-added |p2| >= 2*GBW guard
  pointwise |H|      : 0.2184, 0.1044, 0.1396, 0.142, 0.2119
  Gain/GBW/PM        : 0.5018, 0.1159, 0.06754, 0.1047, 0.05011

Verdict as a function of tolerance (A = accept, R = reject):

  tolerance    0.02    0.05    0.10    0.20    0.50
  -------------------------------------------------
  iter01          R       R       R       R       R
  patched         R       R       R       ?       A
  '?' means the verdict depends on the sampling seed.

==============================================================
Which error metric separates the fixtures better?
==============================================================
  pointwise |H|   band (0.2184, 0.5379)   separation 2.46x   midpoint 0.343
  Gain/GBW/PM     NO separating band (guarded reaches 0.5018, unguarded dips to 0.3614)

  A wider ratio means the verdict depends less on sampling noise and
  on exactly where the tolerance is set.

  Seed-robust separation band (pointwise |H|): (0.2184, 0.5379).
  Any tolerance in that range rejects White-Op's actual set on every
  seed and accepts the guarded one on every seed.

  WARNING: the loop's default of 0.1 is too tight -- it falls
  outside the band, so it does not reliably separate the two sets.
  A two-pole approximation carries ~10-20% error even where it is
  valid, so 0.1 rejects correctly-guarded sets.
  Recommended: 0.34 (geometric midpoint of the band).
```

## Does step-3 feedback localize the condition?

`python feedback_diagnostics.py`  (2s)

```
White-Op's stated predicate set, 600 points inside its claimed regime

  diverged (rel error > 0.34): 92 / 600  (15%)

  How well does each candidate quantity identify where it broke?
  quantity                AUC   median diverged   median held
  --------------------------------------------------------------
  w_p2 / w_GBW          0.939           0.01036         0.222
  b_1^2 / 4 b_0 b_2     0.918             8.538         77.01
  C_m / C_prs1          0.757            0.4238         9.864
  A_1                   0.532             55.45         57.52
  G_f / G_1             0.525             3.845         4.814
  C_L / C_prs1          0.510             68.62         79.81
  DC gain               0.504              1191          1222
  A_2                   0.494             55.95         57.55

  top discriminator: w_p2 / w_GBW  (AUC 0.939)
  next best:         AUC 0.918   margin +0.020

  VERDICT: divergence is well predicted, but more than one quantity
  does about equally well, so the feedback narrows the search without
  singling out a single condition on its own.

==================================================================
Do the leading candidates actually FIX it?
==================================================================
A quantity can predict where the approximation breaks and still be
useless as a constraint. Grading each as a repair, at rising margins:

  B1, the discriminant already in the stated set:
    margin      1x -> separates=False admits  900  floor(w_p2/w_GBW)=0.001951
    margin     10x -> separates=False admits  696  floor(w_p2/w_GBW)=0.009472
    margin    100x -> separates=False admits  245  floor(w_p2/w_GBW)=0.1083
    margin   1000x -> separates=True  admits   58  floor(w_p2/w_GBW)=1.075
    margin  10000x -> separates=False admits    4  floor(w_p2/w_GBW)=n/a

  A constraint on the pole position itself:
    |p_2| >= 1*w_GBW -> separates=True  admits   88  floor(w_p2/w_GBW)=1.066
    |p_2| >= 2*w_GBW -> separates=True  admits   52  floor(w_p2/w_GBW)=2.137

  So the two are NOT interchangeable. B1 fails at every margin --
  even at 10000x, where it admits almost nothing, the floor barely
  moves. It constrains whether the poles are real and separated from
  EACH OTHER, not where they sit relative to the unity-gain frequency.
  No amount of tightening converts one into the other.

  Consequence for the acceptance test: a model that reads the feedback
  and responds by tightening B1 is making a plausible move that cannot
  work. The loop handles this correctly -- B1 gets promoted, the specs
  still miss, and it asks for a revised set -- but expect it to cost an
  iteration, and expect some runs to spend their whole budget there.
```

## Control: three models, guard on and off (MZC)

`python control_textbook.py`  (73s)

```
Same optimizer, same specs, same scoring as whiteop_mode.py.
For reference, live LLM runs scored 76% false-success (26/34),
or 78% (7/9) counting one independent point per run.

  textbook two-stage Miller    no guard        false-success 100% (14/14)   PM err median  21.3 deg
  textbook two-stage Miller    guard ENFORCED  false-success 100% (14/14)   PM err median  24.0 deg
  careful hand derivation      no guard        false-success 100% (14/14)   PM err median  14.6 deg
  careful hand derivation      guard ENFORCED  false-success   0% (0/14)   PM err median   2.9 deg
  engine pole-ratio (best case) no guard        false-success 100% (14/14)   PM err median  39.3 deg
  engine pole-ratio (best case) guard ENFORCED  false-success   0% (0/14)   PM err median   2.0 deg

  A high rate WITHOUT the guard and a low rate WITH it means the
  finding is about enforcing validity conditions, not about who
  derived the model.
```

## Control: three topologies, engine-built models

`python control_topologies.py`  (145s)

```
MZC: order 2, variables A_1, A_2, A_f, C_m, G_1, G_2, G_f
    accurate           false-success  17% (2/12)   PM err median   2.1 deg
    parasitic-blind    false-success 100% (12/12)   PM err median  45.8 deg

NMC: order 3, variables A_1, A_2, A_3, C_m1, C_m2, G_1, G_2, G_3
    accurate           false-success 100% (12/12)   PM err median 125.6 deg
    parasitic-blind    false-success 100% (12/12)   PM err median 130.6 deg

NMCF: order 3, variables A_1, A_2, A_3, A_f2, C_m1, C_m2, G_1, G_2, G_3, G_f2
    accurate           false-success   0% (0/12)   PM err median  26.1 deg
    parasitic-blind    false-success 100% (12/12)   PM err median 124.0 deg

  Scored against the FULL exact transfer function in every case.
  If 'accurate' stays near 0% and 'parasitic-blind' stays high on a
  3rd-order topology too, the MZC finding is not topology-specific.
```
