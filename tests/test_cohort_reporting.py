"""API billing failures are censored, never scored as pipeline failures."""

import json
import subprocess
import sys
from pathlib import Path


def test_credit_interrupted_run_is_excluded_from_rate_denominator(tmp_path):
    complete = tmp_path / "seed_0"
    interrupted = tmp_path / "seed_1"
    complete.mkdir()
    interrupted.mkdir()
    (complete / "acceptance.json").write_text(json.dumps({
        "seed": 0, "outcome": "converged", "acceptance": {
            "passed": True, "credit": "loop_feedback", "stalled_because": "",
        }, "best_design": {"params": {"G_1": 1e-5},
                            "predicates_violated_there": 0},
    }))
    (interrupted / "acceptance.json").write_text(json.dumps({
        "seed": 1, "outcome": "verification_failed", "acceptance": {
            "passed": False, "credit": "none",
            "stalled_because": "429: You have no credits remaining.",
        }, "best_design": {"params": None,
                            "predicates_violated_there": None},
    }))
    script = Path(__file__).resolve().parents[1] / "scripts" / "summarize_live_cohort.py"
    result = subprocess.run([sys.executable, str(script), str(tmp_path), "--expect", "1"],
                            check=True, capture_output=True, text=True)
    report = json.loads(result.stdout)
    assert report["runs"] == 1
    assert report["credit_interrupted_seeds"] == [1]
    assert report["counts"]["converged"]["count"] == 1
    assert report["counts"]["converged"]["total"] == 1
