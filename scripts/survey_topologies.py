"""Derive the exact transfer function for every topology in the library.

This is the Stage-1 deliverable: a derivation step that does not depend on the
LLM, exercised across the whole candidate library rather than just MZC.

    python scripts/survey_topologies.py [--out reports/topology_survey.md]
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

import sympy as sp

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from wotrack import derive_transfer_function, parse_netlist  # noqa: E402

EXAMPLES = ROOT / "external" / "whiteop_examples"

# Leung & Mok (TCAS-I 2001) multistage op-amps, in the paper's order.
ORDER = ["SMC", "SMCNR", "MZC", "NMC", "NMCNR", "MNMC", "NGCC", "NMCF", "DFCFC"]


def survey(names: list[str]) -> list[dict]:
    rows = []
    for name in names:
        path = EXAMPLES / f"{name}.sp"
        nl = parse_netlist(path)
        t0 = time.perf_counter()
        tf = derive_transfer_function(nl)
        elapsed = time.perf_counter() - t0
        rows.append(
            {
                "name": name,
                "netlist": nl,
                "tf": tf,
                "seconds": elapsed,
                "n_stages": len(nl.of_kind("G")),
                "n_nodes": len([n for n in nl.nodes if n != nl.ground]),
                "design_vars": nl.design_variables(),
                "headline": nl.comments[-1] if nl.comments else "",
            }
        )
    return rows


def render(rows: list[dict]) -> str:
    out: list[str] = []
    out.append("# Exact symbolic transfer functions — engine-derived\n")
    out.append(
        "Derived by `wotrack.engine` (Lcapy/SymPy) straight from the White-Op "
        "behavioral netlists in `external/whiteop_examples/`. No approximations "
        "are applied and no step depends on a language model.\n"
    )

    out.append("## Summary\n")
    out.append("| Topology | Poles | Zeros | gm stages | Internal nodes | Design variables | Derivation |")
    out.append("|---|---|---|---|---|---|---|")
    for r in rows:
        dv = ", ".join(f"`{v}`" for v in r["design_vars"])
        out.append(
            f"| **{r['name']}** | {r['tf'].order} | {r['tf'].n_zeros} | {r['n_stages']} "
            f"| {r['n_nodes']} | {dv} | {r['seconds']:.2f} s |"
        )
    out.append("")

    for r in rows:
        tf = r["tf"]
        out.append(f"## {r['name']}\n")
        out.append(f"Order {tf.order}, {tf.n_zeros} zero(s).\n")
        out.append("**DC gain**\n")
        out.append("```")
        out.append(sp.pretty(sp.cancel(tf.dc_gain()), use_unicode=False))
        out.append("```\n")
        out.append("**Numerator coefficients** (`a_k`, coefficient of `s**k`)\n")
        out.append("```")
        for k, c in sorted(tf.numer_coeffs().items(), reverse=True):
            out.append(f"a_{k} = {sp.factor(c)}")
        out.append("```\n")
        out.append("**Denominator coefficients** (`b_k`)\n")
        out.append("```")
        for k, c in sorted(tf.denom_coeffs().items(), reverse=True):
            out.append(f"b_{k} = {sp.factor(c)}")
        out.append("```\n")
        out.append("<details><summary>Lcapy netlist as translated</summary>\n")
        out.append("```")
        out.append(tf.lcapy_netlist.rstrip())
        out.append("```\n")
        out.append("</details>\n")

    return "\n".join(out)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", type=Path, default=ROOT / "reports" / "topology_survey.md")
    ap.add_argument("--only", nargs="*", default=ORDER, help="subset of topologies")
    args = ap.parse_args()

    rows = survey(args.only)

    print(f"{'topology':10s} {'poles':>6s} {'zeros':>6s} {'stages':>7s} {'time':>8s}")
    for r in rows:
        print(
            f"{r['name']:10s} {r['tf'].order:6d} {r['tf'].n_zeros:6d} "
            f"{r['n_stages']:7d} {r['seconds']:7.2f}s"
        )

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(render(rows), encoding="utf-8")
    print(f"\nwrote {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
