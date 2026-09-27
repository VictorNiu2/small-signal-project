"""Run a recorded live cohort against one frozen revision of the loop.

Requires LLM_API_KEY and LLM_MODEL in the environment. Raw prompts/responses
stay under the ignored reports directory; no credential is written to disk.
"""

from __future__ import annotations

import argparse
import concurrent.futures
import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

from cohort_status import is_credit_interrupted

ROOT = Path(__file__).resolve().parents[1]


def _git(*args: str) -> str:
    return subprocess.check_output(["git", *args], cwd=ROOT, text=True).strip()


def _record_status(path: Path) -> str | None:
    if not path.exists():
        return None
    data = json.loads(path.read_text())
    if is_credit_interrupted(data):
        return "credit_interrupted"
    return "recorded"


def _archive_credit_interruption(path: Path) -> None:
    """Keep the prior billing failure before a retry overwrites run output."""
    attempts = path / "attempts"
    attempts.mkdir(exist_ok=True)
    number = 1
    while (attempts / f"credit_interrupted_{number:03d}").exists():
        number += 1
    previous = attempts / f"credit_interrupted_{number:03d}"
    previous.mkdir()
    for name in ("acceptance.json", "run_log.txt", "driver_stdout.txt"):
        source = path / name
        if source.exists():
            source.rename(previous / name)


def run_one(seed: int, folder: Path, retry_credit_interrupted: bool = False) -> dict:
    path = folder / f"seed_{seed}"
    existing = _record_status(path / "acceptance.json")
    if existing == "credit_interrupted" and retry_credit_interrupted:
        _archive_credit_interruption(path)
    elif existing is not None:
        return {"seed": seed, "status": "already_" + existing}
    path.mkdir(parents=True, exist_ok=True)
    cmd = [sys.executable, str(ROOT / "run_loop.py"), "--proposer", "openai",
           "--prompt", "neutral", "--seed", str(seed), "--max-iterations", "5",
           "--starts", "12", "--verify-points", "200", "--out", str(path)]
    try:
        with (path / "driver_stdout.txt").open("w") as out:
            completed = subprocess.run(cmd, cwd=ROOT, stdout=out, stderr=subprocess.STDOUT,
                                       timeout=1800)
    except subprocess.TimeoutExpired:
        return {"seed": seed, "status": "timed_out_without_record"}
    return {"seed": seed, "status": (_record_status(path / "acceptance.json")
            or "failed_without_record"), "returncode": completed.returncode}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--seeds", type=int, nargs="+", required=True)
    ap.add_argument("--workers", type=int, default=2)
    ap.add_argument("--retry-credit-interrupted", action="store_true",
                    help="retry billing-interrupted records and archive their prior logs")
    args = ap.parse_args()
    if args.workers < 1:
        ap.error("--workers must be positive")
    if len(args.seeds) != len(set(args.seeds)):
        ap.error("--seeds must not contain duplicates")
    if not os.environ.get("LLM_API_KEY") and not os.environ.get("OPENAI_API_KEY"):
        ap.error("LLM_API_KEY or OPENAI_API_KEY must be set")
    if not os.environ.get("LLM_MODEL"):
        ap.error("set LLM_MODEL explicitly to freeze the cohort configuration")
    if _git("status", "--porcelain"):
        ap.error("commit all code changes before running a measured cohort")
    folder = args.out.resolve()
    folder.mkdir(parents=True, exist_ok=True)
    manifest = folder / "manifest.json"
    if manifest.exists():
        metadata = json.loads(manifest.read_text())
        if metadata["commit"] != _git("rev-parse", "HEAD"):
            ap.error("existing cohort has a different frozen commit")
        if metadata["model"] != os.environ["LLM_MODEL"]:
            ap.error("existing cohort has a different frozen model")
    else:
        metadata = {"commit": _git("rev-parse", "HEAD"),
                    "branch": _git("branch", "--show-current"),
                    "started_utc": datetime.now(timezone.utc).isoformat(),
                    "model": os.environ["LLM_MODEL"], "prompt": "neutral",
                    "seeds": args.seeds, "max_iterations": 5, "starts": 12,
                    "verify_points": 200, "verify_tolerance": 0.34,
                    "key_present": True}
        manifest.write_text(json.dumps(metadata, indent=2) + "\n")
    # Submit at most ``workers`` at a time. A billing failure stops new API
    # calls; runs already in flight may still complete and remain recorded.
    seeds = iter(args.seeds)
    with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as pool:
        futures = {}

        def submit_next() -> bool:
            try:
                seed = next(seeds)
            except StopIteration:
                return False
            future = pool.submit(run_one, seed, folder, args.retry_credit_interrupted)
            futures[future] = seed
            return True

        for _ in range(args.workers):
            if not submit_next():
                break
        stop_for_credit = False
        while futures:
            done, _ = concurrent.futures.wait(
                futures, return_when=concurrent.futures.FIRST_COMPLETED)
            for future in done:
                del futures[future]
                result = future.result()
                print(json.dumps(result), flush=True)
                if result["status"] == "credit_interrupted":
                    stop_for_credit = True
            if not stop_for_credit:
                for _ in done:
                    submit_next()


if __name__ == "__main__":
    main()
