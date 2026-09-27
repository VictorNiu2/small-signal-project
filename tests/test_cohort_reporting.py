"""API billing failures are censored, never scored as pipeline failures."""

import json
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))

import live_cohort  # noqa: E402


def test_credit_interrupted_run_is_excluded_from_rate_denominator(tmp_path):
    complete = tmp_path / "seed_0"
    interrupted = tmp_path / "seed_1"
    code_only = tmp_path / "seed_2"
    complete.mkdir()
    interrupted.mkdir()
    code_only.mkdir()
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
    (code_only / "acceptance.json").write_text(json.dumps({
        "seed": 2, "outcome": "verification_failed", "acceptance": {
            "passed": False, "stalled_because":
            '{"error":{"code":"credit_balance_exhausted"}}',
        },
    }))
    script = Path(__file__).resolve().parents[1] / "scripts" / "summarize_live_cohort.py"
    result = subprocess.run([sys.executable, str(script), str(tmp_path), "--expect", "1"],
                            check=True, capture_output=True, text=True)
    report = json.loads(result.stdout)
    assert report["runs"] == 1
    assert report["credit_interrupted_seeds"] == [1, 2]
    assert report["counts"]["converged"]["count"] == 1
    assert report["counts"]["converged"]["total"] == 1


def test_retry_archives_billing_record_and_preserves_cached_response(tmp_path, monkeypatch):
    run_dir = tmp_path / "seed_7"
    run_dir.mkdir()
    previous = {"seed": 7, "acceptance": {
        "stalled_because": '{"code":"credit_balance_exhausted"}',
    }}
    (run_dir / "acceptance.json").write_text(json.dumps(previous))
    (run_dir / "run_log.txt").write_text("prior log")
    (run_dir / "driver_stdout.txt").write_text("prior stdout")
    (run_dir / "iter01_attempt1_raw.txt").write_text("cached response")

    def fake_run(cmd, **kwargs):
        (run_dir / "acceptance.json").write_text(json.dumps({
            "seed": 7, "outcome": "converged", "acceptance": {"passed": True},
        }))
        return subprocess.CompletedProcess(cmd, 0)

    monkeypatch.setattr(live_cohort.subprocess, "run", fake_run)
    assert live_cohort.run_one(7, tmp_path) == {
        "seed": 7, "status": "already_credit_interrupted"}
    result = live_cohort.run_one(7, tmp_path, retry_credit_interrupted=True)
    assert result["status"] == "recorded"
    archived = run_dir / "attempts" / "credit_interrupted_001"
    assert json.loads((archived / "acceptance.json").read_text()) == previous
    assert (archived / "run_log.txt").read_text() == "prior log"
    assert (archived / "driver_stdout.txt").read_text() == "prior stdout"
    assert (run_dir / "iter01_attempt1_raw.txt").read_text() == "cached response"


def test_cohort_stops_dispatching_after_billing_error(tmp_path, monkeypatch, capsys):
    seen = []

    def fake_run_one(seed, folder, retry_credit_interrupted=False):
        seen.append(seed)
        return {"seed": seed, "status": "credit_interrupted"}

    monkeypatch.setattr(live_cohort, "run_one", fake_run_one)
    monkeypatch.setattr(live_cohort, "_git", lambda *args:
                        "" if args == ("status", "--porcelain") else "clean-commit")
    monkeypatch.setenv("LLM_API_KEY", "test-key")
    monkeypatch.setenv("LLM_MODEL", "test-model")
    monkeypatch.setattr(sys, "argv", ["live_cohort.py", "--out", str(tmp_path),
                                     "--seeds", "1", "2", "3", "--workers", "1"])
    live_cohort.main()
    assert seen == [1]
    assert json.loads(capsys.readouterr().out)["status"] == "credit_interrupted"


def test_existing_manifest_rejects_model_change(tmp_path, monkeypatch):
    (tmp_path / "manifest.json").write_text(json.dumps({
        "commit": "clean-commit", "model": "original-model",
    }))
    monkeypatch.setattr(live_cohort, "_git", lambda *args:
                        "" if args == ("status", "--porcelain") else "clean-commit")
    monkeypatch.setenv("LLM_API_KEY", "test-key")
    monkeypatch.setenv("LLM_MODEL", "different-model")
    monkeypatch.setattr(sys, "argv", ["live_cohort.py", "--out", str(tmp_path),
                                     "--seeds", "1"])
    with pytest.raises(SystemExit):
        live_cohort.main()
