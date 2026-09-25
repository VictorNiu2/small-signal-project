"""Regenerate the results into one timestamped report when the run archive exists.

Each figure quoted in the write-up should be traceable to a rerun rather than to
a summary written by hand. This runs the analyses in order, captures their
output verbatim, and records the commit and environment they came from.

    python reproduce.py --runs-dir /path/to/original/runs
    python reproduce.py --quick         # skip the slow solver controls

The LLM runs are not re-executed: they cost money and are stochastic. Their
original logs are required to re-score the historical headline. The command
marks the report incomplete and exits nonzero if they are unavailable.
"""

from __future__ import annotations

import argparse
import platform
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
PY = sys.executable

# (script, heading, slow?)
STEPS = [
    ("check_mzc.py", "Derivation vs White-Op's published coefficients", False),
    ("demo_mzc.py", "Predicate checker against the released iterations", False),
    ("whiteop_mode.py", "Headline: scoring designs by the LLM's own formulas", False),
    ("tolerance_sweep.py", "Step-3 tolerance sensitivity", False),
    ("feedback_diagnostics.py", "Does step-3 feedback localize the condition?", False),
    ("control_textbook.py", "Control: three models, guard on and off (MZC)", True),
    ("control_topologies.py", "Control: three topologies, engine-built models", True),
]


def run(cmd, timeout=5400):
    t0 = time.time()
    p = subprocess.run(cmd, cwd=HERE, capture_output=True, text=True, timeout=timeout)
    return p.returncode, (p.stdout or "") + (p.stderr or ""), time.time() - t0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--quick", action="store_true", help="skip the slow solver controls")
    ap.add_argument("--no-tests", action="store_true")
    ap.add_argument("--runs-dir", type=Path, default=HERE / "runs",
                    help="original run archive for whiteop_mode.py")
    args = ap.parse_args()

    stamp = time.strftime("%Y%m%d_%H%M%S")
    out_path = HERE / "reports" / f"results_{stamp}.md"
    out_path.parent.mkdir(parents=True, exist_ok=True)

    try:
        commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=HERE,
                                capture_output=True, text=True).stdout.strip()
        dirty = bool(subprocess.run(["git", "status", "--porcelain"], cwd=HERE,
                                    capture_output=True, text=True).stdout.strip())
    except Exception:
        commit, dirty = "unknown", False

    lines = [
        f"# Results — regenerated {time.strftime('%Y-%m-%d %H:%M:%S')}",
        "",
        f"- commit: `{commit}`{'  **(working tree dirty)**' if dirty else ''}",
        f"- python: {platform.python_version()} on {platform.system()}",
        "",
        "Produced by `python reproduce.py`. Live LLM runs are not re-executed —",
        f"they are stochastic and cost money; their logs under `{args.runs_dir}` are the",
        "primary record and `whiteop_mode.py` re-scores them. Everything else is",
        "deterministic and rebuilt from scratch.",
        "",
    ]

    failures = []
    if not args.no_tests:
        print("running tests ...")
        rc, out, dt = run([PY, "-m", "pytest", "-q"])
        tail = [l for l in out.strip().splitlines() if l.strip()][-1:]
        lines += [f"## Test suite  ({dt:.0f}s)", "", "```", *tail, "```", ""]
        print(f"  {tail[0] if tail else 'no output'}")
        if rc != 0:
            failures.append("pytest")

    for script, heading, slow in STEPS:
        if slow and args.quick:
            lines += [f"## {heading}", "", "_skipped (`--quick`)_", ""]
            continue
        print(f"running {script} ...")
        cmd = [PY, script]
        if script == "whiteop_mode.py":
            cmd += ["--runs-dir", str(args.runs_dir),
                    "--expect-live-runs", "12", "--expect-replay-runs", "18"]
        rc, out, dt = run(cmd)
        if rc != 0:
            failures.append(script)
        lines += [f"## {heading}", "", f"`python {script}`  ({dt:.0f}s)", "",
                  "```", out.strip(), "```", ""]
        print(f"  done in {dt:.0f}s")

    if failures:
        lines += ["## Scripts that exited non-zero", "",
                  *(f"- `{f}`" for f in failures), ""]

    status = "INCOMPLETE" if failures else ("PARTIAL" if args.quick or args.no_tests
                                            else "COMPLETE")
    lines.insert(4, f"- status: **{status}**")
    out_path.write_text("\n".join(lines), encoding="utf-8")
    print(f"\nwrote {out_path}")
    if failures:
        print(f"note: non-zero exit from {', '.join(failures)}")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
