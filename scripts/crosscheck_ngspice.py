"""Cross-check the behavioral MZC transfer against an independent AC solver.

Requires the ``ngspice`` executable.  The generated deck contains only numeric
R, C, and VCCS elements from the vendored netlist; no symbolic transfer
function or Lcapy code is used to construct the simulated response.
"""

from __future__ import annotations

import json
import math
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
import sympy as sp

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from derive import raw_tf  # noqa: E402
from loop import exact_metrics  # noqa: E402
from paths import netlist  # noqa: E402
from src.wotrack.mzc_whiteop import (  # noqa: E402
    ITERATION_01_PARAMS, ITERATION_02_PARAMS,
)
from src.wotrack.spice import parse_netlist  # noqa: E402


def _deck(params: dict[str, float], data_path: Path) -> str:
    circuit = parse_netlist(netlist("MZC"))
    values = {sp.Symbol(k): v for k, v in params.items()}
    lines = ["MZC independent AC cross-check", "Vinput NodeInput 0 DC 0 AC 1"]
    for el in circuit.elements:
        value = float(el.value.subs(values))
        if not math.isfinite(value) or (el.kind != "G" and value <= 0):
            raise ValueError(f"invalid numeric value for {el.name}: {value}")
        nodes = ["0" if node == circuit.ground else node for node in el.nodes]
        lines.append(f"{el.name} {' '.join(nodes)} {value:.17g}")
    lines += [
        ".control", "set wr_singlescale", "set wr_vecnames",
        "ac dec 300 0.1 1e10", f"wrdata {data_path} v(NodeOutput)",
        "quit", ".endc", ".end", "",
    ]
    return "\n".join(lines)


def simulate(params: dict[str, float]) -> tuple[np.ndarray, np.ndarray]:
    if shutil.which("ngspice") is None:
        raise RuntimeError("ngspice executable is required")
    with tempfile.TemporaryDirectory(prefix="mzc-ngspice-") as tmp:
        folder = Path(tmp)
        data = folder / "ac.dat"
        deck = folder / "mzc.cir"
        deck.write_text(_deck(params, data))
        completed = subprocess.run(
            ["ngspice", "-b", str(deck)], capture_output=True, text=True,
            timeout=90,
        )
        if completed.returncode or not data.exists():
            raise RuntimeError(completed.stdout + completed.stderr)
        rows = np.loadtxt(data, skiprows=1)
    if rows.ndim != 2 or rows.shape[1] != 3:
        raise RuntimeError(f"unexpected ngspice wrdata shape: {rows.shape}")
    return rows[:, 0], rows[:, 1] + 1j * rows[:, 2]


def compare(params: dict[str, float]) -> dict[str, float]:
    freqs, simulated = simulate(params)
    num, den, s, _ = raw_tf(netlist("MZC"))
    expr = sp.cancel(num / den)
    substitutions = {sp.Symbol(k): v for k, v in params.items()}
    substitutions.update({sp.Symbol("C_L"): 10e-12, sp.Symbol("R_L"): 10e6})
    fn = sp.lambdify(s, expr.subs(substitutions), modules="numpy")
    symbolic = np.asarray(fn(2j * np.pi * freqs), dtype=complex)
    relative = np.abs(simulated - symbolic) / np.maximum(np.abs(symbolic), 1e-300)
    exact = exact_metrics(expr, {**params, "C_L": 10e-12, "R_L": 10e6})

    magnitude = np.abs(simulated)
    crossing = np.flatnonzero(magnitude < 1)
    if not len(crossing) or crossing[0] == 0:
        raise RuntimeError("ngspice AC sweep did not bracket unity gain")
    i = crossing[0]
    log_freq = np.log(freqs[i - 1 : i + 1])
    log_mag = np.log(magnitude[i - 1 : i + 1])
    unity = float(np.exp(np.interp(0.0, log_mag[::-1], log_freq[::-1])))
    phase = np.unwrap(np.angle(simulated)) - np.angle(simulated[0])
    pm = 180 + math.degrees(float(np.interp(math.log(unity), log_freq, phase[i - 1 : i + 1])))
    return {
        "max_complex_response_relative_error": float(np.max(relative)),
        "sim_gain_db": float(20 * np.log10(abs(simulated[0]))),
        "symbolic_gain_db": exact["Gain_dB"],
        "sim_unity_hz": unity,
        "symbolic_unity_hz": exact["GBW_Hz"],
        "sim_pm_deg": pm,
        "symbolic_pm_deg": exact["PM_deg"],
    }


def main() -> None:
    cases = {
        "published_failed": ITERATION_01_PARAMS,
        "published_accepted": ITERATION_02_PARAMS,
    }
    saved = ROOT / "evidence" / "ngspice_optimized_replay.json"
    cases["optimized_replay"] = json.loads(saved.read_text())["params"]
    for name, params in cases.items():
        result = compare(params)
        print(name, json.dumps(result, sort_keys=True))
        assert result["max_complex_response_relative_error"] < 1e-7
        assert abs(result["sim_gain_db"] - result["symbolic_gain_db"]) < 0.02
        assert abs(result["sim_unity_hz"] / result["symbolic_unity_hz"] - 1) < 0.002
        assert abs(result["sim_pm_deg"] - result["symbolic_pm_deg"]) < 0.15


if __name__ == "__main__":
    main()
