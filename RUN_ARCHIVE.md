# Recovering the original run archive

The historical live-run result was calculated from 30 run directories: 12 live
LLM runs and 18 replay runs. Their raw `runs/` directory was ignored by Git and
is not present in this checkout. The selected files in `examples/` and the
aggregate `examples/results_example.md` cannot replace the raw records.

To recover it from the machine or backup used for the original experiment:

1. Copy each run directory's `run_log.txt` and `acceptance.json` into a single
   archive directory, keeping one subdirectory per run. These two files contain
   the metric pairs and the `proposer` field needed to classify each run. Prompt
   and raw response files are not needed for the published rate.
2. Inspect the files for credentials or personal information before publishing
   them. Do not reconstruct missing runs from the aggregate report.
3. Run the command below to check the archive and recompute the live and
   replay rates:

   ```bash
   python whiteop_mode.py --runs-dir /path/to/archive --expect-live-runs 12 --expect-replay-runs 18
   ```
4. Run `python reproduce.py --runs-dir /path/to/archive` for the full report.
   It exits nonzero and marks its report incomplete if a required step fails.
5. Once reviewed, place the 30 directories under `evidence/runs/` and commit
   them so future checkouts can recalculate the result. Then change the default
   `--runs-dir` to that tracked location.

No original archive or downloadable copy is known at present. The historical
76% and 7/9 figures remain labelled as such until those records are restored.
