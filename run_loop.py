"""Run the approximation-tracking design loop on MZC.

    python run_loop.py                      # auto: LLM if a key is set, else replay
    python run_loop.py --proposer openai    # force the LLM
    python run_loop.py --proposer replay    # force the recorded proposal

Environment for the LLM backend:
    LLM_API_KEY   (or OPENAI_API_KEY)
    LLM_BASE_URL  default https://api.openai.com/v1
    LLM_MODEL     default gpt-4o
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

import warnings

warnings.filterwarnings("ignore")

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from loop import run_loop  # noqa: E402
from program import Spec  # noqa: E402
from proposer import make_proposer  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--proposer", default="auto", choices=["auto", "openai", "replay"])
    ap.add_argument("--replay", type=Path, default=None,
                    help="recorded proposal to replay (default: White-Op's iteration-1 set)")
    ap.add_argument("--prompt", default="neutral",
                    choices=["neutral", "hinted", "whiteop"],
                    help="prompt arm; 'neutral' says nothing about which conditions "
                         "matter, 'whiteop' hands over |p_2| > 2xGBW verbatim")
    ap.add_argument("--topology", default="MZC")
    ap.add_argument("--max-iterations", type=int, default=5)
    ap.add_argument("--starts", type=int, default=12)
    ap.add_argument("--verify-points", type=int, default=200)
    # 0.34 is the geometric midpoint of the seed-robust separation band
    # (0.218, 0.538) measured by tolerance_sweep.py. 0.10 was too tight: a
    # two-pole approximation carries 10-20% error even where it is valid.
    ap.add_argument("--verify-tolerance", type=float, default=0.34)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--load-pf", type=float, default=10.0,
                    help="load capacitance in pF (default: 10)")
    ap.add_argument("--load-mohm", type=float, default=10.0,
                    help="load resistance in MOhm (default: 10)")
    ap.add_argument("--out", type=Path, default=None)
    args = ap.parse_args()
    if args.load_pf <= 0 or args.load_mohm <= 0:
        ap.error("load capacitance and resistance must be positive")

    stamp = time.strftime("%Y%m%d_%H%M%S")
    run_dir = args.out or (HERE / "runs" / f"{args.topology}_{stamp}")
    run_dir.mkdir(parents=True, exist_ok=True)

    have_key = bool(os.environ.get("LLM_API_KEY") or os.environ.get("OPENAI_API_KEY"))
    print(f"run directory: {run_dir}")
    print(f"LLM credentials present: {have_key}")

    proposer = make_proposer(args.proposer, log_dir=run_dir,
                             replay_path=args.replay, variant=args.prompt)
    print(f"proposer backend: {proposer.name}\n")

    # White-Op's specs, unchanged.
    spec = Spec(gain_db_min=60.0, gbw_hz_min=0.5e6,
                pm_deg_min=45.0, pm_deg_max=90.0,
                power_uw_max=250.0, c_l=args.load_pf * 1e-12,
                r_l=args.load_mohm * 1e6)

    result = run_loop(
        proposer,
        spec=spec,
        topology=args.topology,
        max_iterations=args.max_iterations,
        n_starts=args.starts,
        verify_tolerance=args.verify_tolerance,
        verify_points=args.verify_points,
        seed=args.seed,
        log_dir=run_dir,
    )

    result.write(run_dir / "run_log.txt")
    (run_dir / "acceptance.json").write_text(
        json.dumps(
            {
                "topology": args.topology,
                "proposer": proposer.name,
                "prompt_variant": args.prompt,
                "seed": args.seed,
                "outcome": result.outcome,
                "iterations": result.iterations,
                "acceptance": result.acceptance,
                "params": result.params,
                "exact_metrics": result.exact,
                "approx_metrics": result.approx,
                "best_design": {
                    "params": result.best_params,
                    "exact_metrics": result.best_exact,
                    "iteration": result.best_iteration,
                    "predicates_violated_there": result.best_violations,
                },
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    print(f"\nwrote {run_dir / 'run_log.txt'}")
    print(f"wrote {run_dir / 'acceptance.json'}")

    return 0 if result.outcome == "converged" and result.acceptance.get("passed") else 1


if __name__ == "__main__":
    raise SystemExit(main())
