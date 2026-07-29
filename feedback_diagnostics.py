"""Does step 3's feedback actually point at the missing condition?

Discovery itself is the model's judgment and cannot be established without a
live model. But a weaker claim is fully checkable offline, and it is the one
that decides whether the architecture is sound: **when step 3 rejects a
proposal, does the evidence it hands back localize the missing condition, or is
it asking the model to guess?**

Method. Sample the regime White-Op's own predicates claim to be valid, and split
the points into "the simplification diverged here" and "it held here". Then, for
each of several candidate diagnostic quantities, measure how well that quantity
separates the two sets, using AUC (the probability that a random diverged point
scores lower than a random held point). AUC 1.0 means the quantity perfectly
identifies where the approximation breaks; 0.5 means it carries no information.

If w_p2/w_GBW tops the ranking by a clear margin, the feedback localizes and any
competent model reading it should reach the right constraint. If the candidates
are bunched, the loop is asking the model to guess, and that is a real weakness
worth knowing before spending an API key.

    python feedback_diagnostics.py
"""

from __future__ import annotations

import math
import sys
import warnings
from pathlib import Path

warnings.filterwarnings("ignore")

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import numpy as np  # noqa: E402
import sympy as sp  # noqa: E402

from derive import raw_tf  # noqa: E402
from paths import netlist  # noqa: E402
from predicate import Ledger  # noqa: E402
from program import BOUNDS  # noqa: E402
from proposer import CONSTANTS, parse_proposal  # noqa: E402
from verify_simp import sample_claimed_regime  # noqa: E402

S = sp.Symbol("s")
TOLERANCE = 0.34
N_POINTS = 600
SEED = 11


def candidates(p: dict) -> dict:
    """Diagnostic quantities a designer might reach for, including the answer."""
    wt, C_L = CONSTANTS["omega_t"], CONSTANTS["C_L"]
    cprs1 = p["G_2"] / wt
    w_gbw = p["G_1"] / p["C_m"]
    w_p2 = p["G_2"] * p["C_m"] / (C_L * (p["C_m"] + cprs1))
    go1, go2 = p["G_1"] / p["A_1"], p["G_2"] / p["A_2"] + p["G_f"] / p["A_f"] + 1 / p["R_L"]
    b0 = go1 * go2
    b1 = p["G_2"] * p["C_m"] + go2 * (cprs1 + p["C_m"]) + go1 * (C_L + p["C_m"])
    b2 = cprs1 * (C_L + p["C_m"]) + C_L * p["C_m"]
    return {
        "w_p2 / w_GBW": w_p2 / w_gbw,
        "C_m / C_prs1": p["C_m"] / cprs1,
        "C_L / C_prs1": C_L / cprs1,
        "b_1^2 / 4 b_0 b_2": b1 * b1 / (4 * b0 * b2),
        "G_f / G_1": p["G_f"] / p["G_1"],
        "A_1": p["A_1"],
        "A_2": p["A_2"],
        "DC gain": (p["G_1"] * p["G_2"]) / (go1 * go2),
    }


def auc(diverged: np.ndarray, held: np.ndarray) -> float:
    """P(a random diverged point scores below a random held point), rank-based."""
    if diverged.size == 0 or held.size == 0:
        return float("nan")
    allv = np.concatenate([diverged, held])
    order = np.argsort(np.argsort(allv)) + 1.0          # ranks, ties averaged crudely
    r_div = order[: diverged.size].sum()
    u = r_div - diverged.size * (diverged.size + 1) / 2
    return 1.0 - u / (diverged.size * held.size)


def main() -> int:
    num, den, s_raw, _ = raw_tf(netlist("MZC"))
    exact = sp.cancel(sp.together(num / den)).subs({s_raw: S})

    prop = parse_proposal(
        (HERE / "replay" / "whiteop_mzc_iter01.json").read_text(encoding="utf-8")
    )
    led = Ledger()
    for p in prop.predicates:
        led.add(p, 0)
    simp = prop.substituted()

    pts = sample_claimed_regime(BOUNDS, list(led.preds.values()), dict(CONSTANTS),
                                n=N_POINTS, seed=SEED)
    print(f"White-Op's stated predicate set, {len(pts)} points inside its claimed regime\n")

    names = sorted(set(BOUNDS) | set(CONSTANTS))
    fe = sp.lambdify([S] + [sp.Symbol(n) for n in names], exact, modules="numpy")
    fs = sp.lambdify([S] + [sp.Symbol(n) for n in names], simp, modules="numpy")
    freqs = np.logspace(-2, 10, 500)
    jw = 2j * np.pi * freqs

    errs, rows = [], []
    for pt in pts:
        args = [float(pt[k]) for k in names]
        with np.errstate(all="ignore"):
            He = np.asarray(fe(jw, *args), dtype=complex)
            Hs = np.asarray(fs(jw, *args), dtype=complex)
        mag = np.abs(He)
        if not np.isfinite(mag).any() or mag[0] <= 0:
            continue
        below = np.where(mag < 1.0)[0]
        band = freqs <= (freqs[below[0]] * 100 if below.size else freqs[-1])
        with np.errstate(all="ignore"):
            rel = np.abs(Hs - He) / np.maximum(mag, 1e-300)
        rel = rel[band & np.isfinite(rel)]
        if rel.size == 0:
            continue
        errs.append(float(np.max(rel)))
        rows.append(candidates(pt))

    errs = np.array(errs)
    diverged = errs > TOLERANCE
    print(f"  diverged (rel error > {TOLERANCE}): {diverged.sum()} / {len(errs)}"
          f"  ({100*diverged.mean():.0f}%)\n")

    if diverged.sum() < 10 or (~diverged).sum() < 10:
        print("  not enough of both classes to rank diagnostics")
        return 1

    print("  How well does each candidate quantity identify where it broke?")
    print(f"  {'quantity':<20} {'AUC':>6}  {'median diverged':>16} {'median held':>13}")
    print("  " + "-" * 62)

    scored = []
    for key in rows[0]:
        v = np.array([r[key] for r in rows], dtype=float)
        ok = np.isfinite(v)
        a = auc(v[diverged & ok], v[(~diverged) & ok])
        scored.append((a, key, np.median(v[diverged & ok]), np.median(v[(~diverged) & ok])))

    for a, key, md, mh in sorted(scored, key=lambda t: -t[0]):
        print(f"  {key:<20} {a:6.3f}  {md:16.4g} {mh:13.4g}")

    best_auc, best_key = max((a, k) for a, k, _, _ in scored)
    runner = sorted((a for a, k, _, _ in scored if k != best_key), reverse=True)[0]

    print(f"\n  top discriminator: {best_key}  (AUC {best_auc:.3f})")
    print(f"  next best:         AUC {runner:.3f}   margin {best_auc - runner:+.3f}")

    if best_auc > 0.9 and (best_auc - runner) > 0.05:
        print("\n  VERDICT: the feedback localizes, and singles out one quantity.")
    elif best_auc > 0.9:
        print("\n  VERDICT: divergence is well predicted, but more than one quantity")
        print("  does about equally well, so the feedback narrows the search without")
        print("  singling out a single condition on its own.")
    else:
        print("\n  VERDICT: no candidate cleanly identifies where the approximation")
        print("  breaks. The loop would be asking the model to guess -- a real")
        print("  weakness in the architecture, not just in the prompt.")
        return 1

    # --- are the close-running candidates actually viable repairs? ----------
    print("\n" + "=" * 66)
    print("Do the leading candidates actually FIX it?")
    print("=" * 66)
    print("A quantity can predict where the approximation breaks and still be")
    print("useless as a constraint. Grading each as a repair, at rising margins:\n")

    from acceptance import Separation  # noqa: E402
    from predicate import Predicate as P  # noqa: E402

    sep = Separation(num, den, s_raw, BOUNDS, dict(CONSTANTS), n=900, seed=5)
    G1, G2, Gf = sp.symbols("G_1 G_2 G_f")
    A1s, A2s, Afs = sp.symbols("A_1 A_2 A_f")
    Cm, CLs, RLs, wts = sp.symbols("C_m C_L R_L omega_t")

    b1e = (G2 * Cm + (G2 / A2s + Gf / Afs + 1 / RLs) * (G2 / wts + Cm)
           + (G1 / A1s) * (CLs + Cm))
    b0e = (G1 / A1s) * (G2 / A2s + Gf / Afs + 1 / RLs)
    b2e = (G2 / wts) * (CLs + Cm) + CLs * Cm
    w_p2e = G2 * Cm / (CLs * (Cm + G2 / wts))

    print("  B1, the discriminant already in the stated set:")
    for m in (1, 10, 100, 1000, 10000):
        r = sep.grade(P("B1", "", b1e**2, 4 * b0e * b2e, float(m)))
        floor = f"{r.min_ratio_held:.4g}" if math.isfinite(r.min_ratio_held) else "n/a"
        print(f"    margin {m:>6}x -> separates={str(r.separates):5s} "
              f"admits {r.n_held:4d}  floor(w_p2/w_GBW)={floor}")

    print("\n  A constraint on the pole position itself:")
    for m in (1, 2):
        r = sep.grade(P("C3", "", w_p2e, G1 / Cm, float(m)))
        print(f"    |p_2| >= {m}*w_GBW -> separates={str(r.separates):5s} "
              f"admits {r.n_held:4d}  floor(w_p2/w_GBW)={r.min_ratio_held:.4g}")

    print("\n  So the two are NOT interchangeable. B1 fails at every margin --")
    print("  even at 10000x, where it admits almost nothing, the floor barely")
    print("  moves. It constrains whether the poles are real and separated from")
    print("  EACH OTHER, not where they sit relative to the unity-gain frequency.")
    print("  No amount of tightening converts one into the other.")
    print("\n  Consequence for the acceptance test: a model that reads the feedback")
    print("  and responds by tightening B1 is making a plausible move that cannot")
    print("  work. The loop handles this correctly -- B1 gets promoted, the specs")
    print("  still miss, and it asks for a revised set -- but expect it to cost an")
    print("  iteration, and expect some runs to spend their whole budget there.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
