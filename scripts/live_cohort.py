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

ROOT = Path(__file__).resolve().parents[1]


def _git(*args: str) -> str:
    return subprocess.check_output(["git", *args], cwd=ROOT, text=True).strip()


def _record_status(path: Path) -> str | None:
    if not path.exists():
        return None
    data = json.loads(path.read_text())
    if "no credits remaining" in data.get("acceptance", {}).get("stalled_because", ""):
        return "credit_interrupted"
    return "recorded"


def run_one(seed: int, folder: Path) -> dict:
    path = folder / f"seed_{seed}"
    existing = _record_status(path / "acceptance.json")
    if existing is not None:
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
    args = ap.parse_args()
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
    else:
        metadata = {"commit": _git("rev-parse", "HEAD"),
                    "branch": _git("branch", "--show-current"),
                    "started_utc": datetime.now(timezone.utc).isoformat(),
                    "model": os.environ["LLM_MODEL"], "prompt": "neutral",
                    "seeds": args.seeds, "max_iterations": 5, "starts": 12,
                    "verify_points": 200, "verify_tolerance": 0.34,
                    "key_present": True}
        manifest.write_text(json.dumps(metadata, indent=2) + "\n")
    with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as pool:
        futures = {pool.submit(run_one, seed, folder): seed for seed in args.seeds}
        for future in concurrent.futures.as_completed(futures):
            result = future.result()
            print(json.dumps(result), flush=True)


if __name__ == "__main__":
    main()
