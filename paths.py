"""Locate the White-Op assets without hardcoding an absolute path.

The original scripts carried `/home/claude/whiteop/...` from another machine.
Resolution order: $WHITEOP_REPO, a sibling clone, then the vendored netlists.
"""

import os
from pathlib import Path

HERE = Path(__file__).resolve().parent

_CANDIDATES = [
    Path(os.environ["WHITEOP_REPO"]) if os.environ.get("WHITEOP_REPO") else None,
    HERE.parent / "whiteop",
    HERE / "external" / "whiteop",
]


def whiteop_repo() -> Path | None:
    for c in _CANDIDATES:
        if c and (c / "white_op" / "examples" / "tcasi2000").is_dir():
            return c
    return None


def netlist(name: str = "MZC") -> Path:
    """Path to a benchmark netlist, preferring the upstream clone."""
    repo = whiteop_repo()
    if repo:
        p = repo / "white_op" / "examples" / "tcasi2000" / f"{name}.sp"
        if p.is_file():
            return p
    p = HERE / "external" / "whiteop_examples" / f"{name}.sp"
    if p.is_file():
        return p
    raise FileNotFoundError(
        f"netlist {name}.sp not found; set WHITEOP_REPO to your whiteop clone"
    )


def experiment_params(iteration: str) -> Path:
    """Path to a released ground-truth `param` file ('01' or '02')."""
    repo = whiteop_repo()
    if repo is None:
        raise FileNotFoundError(
            "White-Op repo not found; set WHITEOP_REPO to your clone "
            "(needed for the released iteration params)"
        )
    return (
        repo / "white_op" / "experiments" / "MZC_design_example"
        / f"iteration_{iteration}" / "param"
    )


RUNS = HERE / "runs"
