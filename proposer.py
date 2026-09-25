"""The one place an LLM appears in this build.

    propose_approximations(exact_tf, specs, ledger) -> Proposal

Everything else in the loop is deterministic and checkable. The LLM never
derives or factors the transfer function -- Lcapy already did that, exactly --
it only proposes *which simplifications to make*, *the conditions under which
they hold*, and *approximate metric formulas*.

Backends
--------
`OpenAIProposer`  any OpenAI-compatible chat endpoint, configured by environment
                  (LLM_BASE_URL / LLM_API_KEY / LLM_MODEL, or OPENAI_API_KEY).
`ReplayProposer`  replays a recorded proposal so the loop machinery can be
                  exercised without a key. It deliberately cannot answer a
                  re-prompt: revision is the LLM's job, and faking it would make
                  the acceptance test meaningless.
"""

from __future__ import annotations

import json
import math
import os
import re
import textwrap
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional

import sympy as sp
from sympy.parsing.sympy_parser import parse_expr, standard_transformations

from predicate import Ledger, Predicate
from quantities import catalog_description

__all__ = [
    "Proposal",
    "Proposer",
    "OpenAIProposer",
    "ReplayProposer",
    "NeedsLLM",
    "ProposalError",
    "DESIGN_VARS",
    "CONSTANTS",
    "make_proposer",
]

s = sp.Symbol("s")

DESIGN_VARS = ["G_1", "G_2", "G_f", "A_1", "A_2", "A_f", "C_m"]
CONSTANTS = {"C_L": 10e-12, "R_L": 10e6, "omega_t": 6.28 / 5e-9}

_ALLOWED = {n: sp.Symbol(n) for n in DESIGN_VARS + list(CONSTANTS)}
_ALLOWED.update({"s": s, "pi": sp.pi, "sqrt": sp.sqrt, "log": sp.log,
                 "atan": sp.atan, "Abs": sp.Abs, "log10": lambda x: sp.log(x, 10)})

_METRICS = ("Gain_dB", "GBW_Hz", "PM_deg", "Power_uW")


class ProposalError(Exception):
    """The LLM returned something unusable."""


class NeedsLLM(Exception):
    """A live LLM is required to continue and none is configured."""


def _sym(text: str, extra: Optional[Dict[str, sp.Expr]] = None) -> sp.Expr:
    """Parse an LLM-supplied expression, restricted to known symbols.

    *extra* adds the engine's named quantities to the allowed vocabulary. They
    are parsed as plain symbols here; substitution happens in
    :func:`parse_proposal` so the stored predicate carries the engine's algebra.
    """
    text = str(text).strip()
    if "__" in text or "import" in text or ";" in text:
        raise ProposalError(f"refusing to parse suspicious expression: {text!r}")
    allowed = dict(_ALLOWED)
    if extra:
        allowed.update({k: sp.Symbol(k) for k in extra})
    try:
        e = parse_expr(text, local_dict=allowed, transformations=standard_transformations)
    except Exception as exc:
        raise ProposalError(f"could not parse {text!r}: {exc}") from exc
    unknown = {x.name for x in e.free_symbols} - set(allowed)
    if unknown:
        raise ProposalError(f"expression {text!r} uses unknown symbols {sorted(unknown)}")
    return e


def _require_design_expression(expr: sp.Expr, label: str) -> sp.Expr:
    """Metrics and predicates must be functions of design values, not frequency."""
    permitted = set(DESIGN_VARS) | set(CONSTANTS)
    unexpected = {symbol.name for symbol in expr.free_symbols} - permitted
    if unexpected:
        raise ProposalError(f"{label} uses non-design symbols {sorted(unexpected)}")
    return expr


@dataclass
class Proposal:
    """What the LLM returned, parsed but not yet trusted."""

    simplified_tf: sp.Expr
    predicates: List[Predicate]
    metrics: Dict[str, sp.Expr]
    reasoning: str = ""
    raw: str = ""            # verbatim model output, logged as a deliverable
    source: str = "llm"

    def substituted(self, constants: Optional[Dict[str, float]] = None) -> sp.Expr:
        return self.simplified_tf.subs(
            {sp.Symbol(k): v for k, v in (constants or CONSTANTS).items()})


# --- prompt ----------------------------------------------------------------

_SYSTEM = (
    "You are an analog IC designer doing small-signal analysis of a multistage "
    "op-amp. A symbolic algebra engine has already derived the EXACT transfer "
    "function; you must not re-derive, expand or factor it. Your job is "
    "engineering judgment: choose which terms may be dropped, state the "
    "condition under which each drop is valid, and give closed-form metric "
    "formulas. Every approximation must come with a checkable condition."
)

_TEMPLATE = """\
# Exact transfer function (ground truth, derived symbolically -- do not re-derive)

H(s) = N(s) / D(s), with coefficients in the design variables:

{coeffs}

Design variables you may use: {vars}
Fixed constants: {consts}
(C_prs1 = G_2/omega_t is the second-stage input capacitance.)

# Named quantities derived from exact coefficients (some are estimates)

Reference these by name in your predicates. Do NOT write their expansions out:
the engine substitutes its own algebra, so a name is always exactly right and a
hand-transcribed coefficient can silently be orders of magnitude wrong.

{quantities}

# Target specifications

{specs}

Power model: Power_uW = 0.09 * (G_1 + G_2 + G_f) * 1e6

{ledger_block}
# Your task

1. Propose a SIMPLIFIED transfer function obtained by dropping negligible terms.
2. For EACH simplification, give a predicate of the form  lhs >= margin * rhs
   that must hold for it to be valid.{task_hint}
   Write predicate sides using the named quantities above and the design
   variables, combined with arithmetic only -- e.g. "w_p2" or "b_1**2" or
   "4*b_0*b_2", never the expanded polynomial. Choosing which quantities to
   relate, and the margin, is your judgement; the algebra is not yours to write.
3. Give closed-form formulas for Gain_dB, GBW_Hz, PM_deg, Power_uW. These may be
   free-form: they carry your approximation choices, and they are checked
   numerically against the exact transfer function before use.

# Output format

Return ONLY a JSON object, no prose outside it:

{{
  "reasoning": "<why you made these choices>",
  "simplified_tf": "<sympy expression in s and the design variables>",
  "metrics": {{
     "Gain_dB": "<expr>", "GBW_Hz": "<expr>",
     "PM_deg": "<expr>", "Power_uW": "<expr>"
  }},
  "predicates": [
     {{"id": "<short id>", "text": "<what this assumes, in words>",
      "lhs": "<expr>", "rhs": "<expr>", "margin": <number>,
      "origin": "<which simplification it licenses>"}}
  ]
}}
"""


# --- prompt variants (the ablation) -----------------------------------------
#
# The acceptance test asks whether the LOOP discovers the |p_2|-vs-GBW
# constraint. If the prompt gestures at that constraint, a first-turn success
# shows only that the prompt did the work. These three arms separate the two.
#
#   neutral  states the task and nothing about which conditions matter.
#   hinted   names the concept (non-dominant pole vs unity-gain frequency)
#            without giving the inequality.
#   whiteop  reproduces White-Op's own step-6 wording, which hands over the
#            inequality verbatim as a worked example. Kept as a ceiling control,
#            and because it is independently interesting: their model was given
#            this and still declined to use it.

PROMPT_VARIANTS: Dict[str, str] = {
    "neutral": "",

    "hinted": (
        " Be complete: any assumption behind your metric formulas -- including "
        "which pole is dominant and where the non-dominant poles sit relative to "
        "the unity-gain frequency -- needs its own predicate. An optimizer WILL "
        "push the design to the boundary of whatever you leave unconstrained."
    ),

    "whiteop": (
        " Any approximate formula (e.g. the single-pole GBW approximation "
        "GBW = G_1/(2*pi*C_m)) carries implicit assumptions. You must introduce "
        "explicit constraints to guarantee these assumptions hold (e.g. "
        "|p_2| > 2 x GBW for the dominant pole assumption), preventing the "
        "optimizer from exploiting model gaps to produce invalid designs. "
        "Include safety margins, since the optimizer pushes designs to "
        "constraint boundaries."
    ),
}

DEFAULT_VARIANT = "neutral"


def _coeff_block(num: sp.Expr, den: sp.Expr, svar: sp.Symbol) -> str:
    N, D = sp.Poly(num, svar), sp.Poly(den, svar)
    lines = []
    for label, poly in (("a", N), ("b", D)):
        deg = poly.degree()
        for i, c in enumerate(poly.all_coeffs()):
            lines.append(f"  {label}_{deg - i} = {sp.factor(sp.expand(c))}")
    return "\n".join(lines)


def _ledger_block(ledger: Optional[Ledger]) -> str:
    if ledger is None or not ledger.preds:
        return ""
    out = ["# Predicates already retained (these MUST continue to hold)", ""]
    out.append(ledger.summary())
    if any(p.violated_at for p in ledger.preds.values()):
        out += ["", "# What went wrong last time", ""]
        for p in ledger.preds.values():
            if p.violated_at:
                out.append(f"  [{p.id}] was violated at iteration(s) {p.violated_at}: {p.text}")
    if ledger.events:
        out += ["", "# Run history", ""] + [f"  - {e}" for e in ledger.events]
    out += ["", "Revise your approximation set in light of the above. Do not "
                "restate a predicate you already gave unless you are tightening "
                "its margin.", ""]
    return "\n".join(out)


def build_prompt(num, den, svar, specs: dict, ledger: Optional[Ledger],
                 variant: str = DEFAULT_VARIANT,
                 quantities: Optional[Dict[str, sp.Expr]] = None,
                 constants: Optional[Dict[str, float]] = None) -> str:
    if variant not in PROMPT_VARIANTS:
        raise ValueError(f"unknown prompt variant {variant!r}; "
                         f"choose from {sorted(PROMPT_VARIANTS)}")
    return _TEMPLATE.format(
        coeffs=_coeff_block(num, den, svar),
        vars=", ".join(DESIGN_VARS),
        consts=", ".join(f"{k} = {v:g}" for k, v in (constants or CONSTANTS).items()),
        quantities=catalog_description(sorted(quantities or {})),
        specs="\n".join(f"  - {k}: {v}" for k, v in specs.items()),
        ledger_block=_ledger_block(ledger),
        task_hint=PROMPT_VARIANTS[variant],
    )


# --- parsing ----------------------------------------------------------------

def parse_proposal(raw: str, iteration: int = 0, source: str = "llm",
                   quantities: Optional[Dict[str, sp.Expr]] = None) -> Proposal:
    """Parse a model response into a :class:`Proposal`.

    Expressions may reference the engine's named quantities. Their algebra is
    substituted into predicates, metric formulas, and the simplified TF so the
    model need not transcribe large coefficients by hand.
    """
    text = raw.strip()
    m = re.search(r"```(?:json)?\s*(.*?)```", text, re.S)
    if m:
        text = m.group(1).strip()
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end < 0:
        raise ProposalError("no JSON object in model response")
    try:
        data = json.loads(text[start : end + 1])
    except json.JSONDecodeError as exc:
        raise ProposalError(f"invalid JSON: {exc}") from exc

    for field_ in ("simplified_tf", "metrics", "predicates"):
        if field_ not in data:
            raise ProposalError(f"response is missing {field_!r}")

    qsub = {sp.Symbol(k): v for k, v in (quantities or {}).items()}
    metrics = {}
    for k in _METRICS:
        if k not in data["metrics"]:
            raise ProposalError(f"missing metric formula {k!r}")
        formula = _sym(data["metrics"][k], quantities)
        metrics[k] = _require_design_expression(
            formula.subs(qsub) if qsub else formula, f"metric {k}")

    preds = []
    for i, p in enumerate(data["predicates"]):
        for key in ("id", "text", "lhs", "rhs"):
            if key not in p:
                raise ProposalError(f"predicate {i} missing {key!r}")
        lhs_w = _sym(p["lhs"], quantities)
        rhs_w = _sym(p["rhs"], quantities)
        try:
            margin = float(p.get("margin", 1.0))
        except (TypeError, ValueError) as exc:
            raise ProposalError(f"predicate {i} has a non-numeric margin") from exc
        if not math.isfinite(margin) or margin <= 0:
            raise ProposalError(f"predicate {i} needs a finite positive margin")
        lhs = _require_design_expression(
            sp.together(lhs_w.subs(qsub)) if qsub else lhs_w,
            f"predicate {i} lhs")
        rhs = _require_design_expression(
            sp.together(rhs_w.subs(qsub)) if qsub else rhs_w,
            f"predicate {i} rhs")
        preds.append(
            Predicate(
                id=str(p["id"]),
                text=str(p["text"]),
                lhs=lhs,
                rhs=rhs,
                margin=margin,
                origin=str(p.get("origin", "")),
                proposed_at=iteration,
                as_written=f"{lhs_w} >= {margin:g}*({rhs_w})",
            )
        )
    if not preds:
        raise ProposalError("no predicates proposed; every approximation needs a condition")

    return Proposal(
        simplified_tf=_sym(data["simplified_tf"], quantities).subs(qsub),
        predicates=preds,
        metrics=metrics,
        reasoning=str(data.get("reasoning", "")),
        raw=raw,
        source=source,
    )


# --- backends ---------------------------------------------------------------

class Proposer:
    name = "base"

    def propose(self, num, den, svar, specs, ledger, iteration: int,
                feedback: str = "", quantities: Optional[Dict[str, sp.Expr]] = None,
                constants: Optional[Dict[str, float]] = None,
                ) -> Proposal:
        raise NotImplementedError


class OpenAIProposer(Proposer):
    """Any OpenAI-compatible /chat/completions endpoint."""

    name = "openai"

    def __init__(self, base_url=None, api_key=None, model=None, temperature=None,
                 max_retries=3, log_dir: Optional[Path] = None,
                 variant: str = DEFAULT_VARIANT):
        self.base_url = (base_url or os.environ.get("LLM_BASE_URL")
                         or "https://api.openai.com/v1").rstrip("/")
        self.api_key = (api_key or os.environ.get("LLM_API_KEY")
                        or os.environ.get("OPENAI_API_KEY"))
        self.model = model or os.environ.get("LLM_MODEL", "gpt-4o")
        self.temperature = temperature
        self.max_retries = max_retries
        self.log_dir = log_dir
        self.variant = variant
        self.name = f"openai[{variant}]"
        if not self.api_key:
            raise NeedsLLM(
                "no API key: set LLM_API_KEY (and optionally LLM_BASE_URL, LLM_MODEL)"
            )

    def _call(self, messages) -> str:
        import requests

        payload = {"model": self.model, "messages": messages}
        # Newer reasoning models accept only the default temperature, so omit it
        # unless the caller asked for a specific value.
        if self.temperature is not None:
            payload["temperature"] = self.temperature

        r = requests.post(
            f"{self.base_url}/chat/completions",
            headers={"Authorization": f"Bearer {self.api_key}",
                     "Content-Type": "application/json"},
            json=payload,
            timeout=600,
        )
        if r.status_code >= 400:
            # Surface the API's own message; a bare status code is not diagnosable.
            raise ProposalError(f"{r.status_code} from {self.model}: {r.text[:500]}")
        return r.json()["choices"][0]["message"]["content"]

    def propose(self, num, den, svar, specs, ledger, iteration, feedback="",
                quantities=None, constants=None) -> Proposal:
        import requests

        prompt = build_prompt(num, den, svar, specs, ledger, self.variant,
                              quantities, constants)
        if feedback:
            prompt += f"\n# Verification feedback on your previous attempt\n\n{feedback}\n"
        messages = [{"role": "system", "content": _SYSTEM},
                    {"role": "user", "content": prompt}]

        last = None
        for attempt in range(self.max_retries):
            prompt_path = (self.log_dir / f"iter{iteration:02d}_attempt{attempt+1}_prompt.txt"
                           if self.log_dir else None)
            raw_path = (self.log_dir / f"iter{iteration:02d}_attempt{attempt+1}_raw.txt"
                        if self.log_dir else None)
            model_path = (self.log_dir / f"iter{iteration:02d}_attempt{attempt+1}_model.txt"
                          if self.log_dir else None)
            if (prompt_path and raw_path and model_path
                    and prompt_path.exists() and raw_path.exists() and model_path.exists()
                    and prompt_path.read_text(encoding="utf-8") == prompt
                    and model_path.read_text(encoding="utf-8") == self.model):
                # Resume a timed-out run from responses already paid for. The
                # cache is scoped to this run directory and exact prompt text.
                raw = raw_path.read_text(encoding="utf-8")
            else:
                for network_attempt in range(3):
                    try:
                        raw = self._call(messages)
                        break
                    except requests.RequestException as exc:
                        if network_attempt == 2:
                            raise ProposalError(
                                f"API request failed after 3 attempts: {exc}"
                            ) from exc
                if prompt_path and raw_path and model_path:
                    self.log_dir.mkdir(parents=True, exist_ok=True)
                    prompt_path.write_text(prompt, encoding="utf-8")
                    raw_path.write_text(raw, encoding="utf-8")
                    model_path.write_text(self.model, encoding="utf-8")
            try:
                return parse_proposal(
                    raw, iteration, source=f"{self.model}[{self.variant}]",
                    quantities=quantities,
                )
            except ProposalError as exc:
                last = exc
                messages += [
                    {"role": "assistant", "content": raw},
                    {"role": "user", "content":
                     f"That response could not be used: {exc}. "
                     "Return only the JSON object in the specified format."},
                ]
        raise ProposalError(f"model failed to produce a usable proposal: {last}")


class ReplayProposer(Proposer):
    """Replays one recorded proposal; cannot revise.

    Used to exercise the loop without an API key. It answers the first call and
    refuses every re-prompt, because producing a *revised* approximation set is
    exactly the judgment the acceptance test is testing.
    """

    name = "replay"

    def __init__(self, path: Path):
        self.path = Path(path)
        self.raw = self.path.read_text(encoding="utf-8")
        self.calls = 0

    def propose(self, num, den, svar, specs, ledger, iteration, feedback="",
                quantities=None, constants=None) -> Proposal:
        self.calls += 1
        if self.calls > 1:
            raise NeedsLLM(
                "the loop asked for a REVISED approximation set. That is the "
                "judgment step under test, so it cannot be replayed from a "
                "recording. Set LLM_API_KEY to run the acceptance test."
            )
        # Older fixtures spell out their algebra and need no substitutions;
        # newer recorded live proposals can use engine quantity names.
        return parse_proposal(self.raw, iteration, source=f"replay:{self.path.name}",
                              quantities=quantities)


def make_proposer(kind: str = "auto", log_dir: Optional[Path] = None,
                  replay_path: Optional[Path] = None,
                  variant: str = DEFAULT_VARIANT) -> Proposer:
    """Pick a backend. 'auto' uses the LLM when a key is present."""
    have_key = bool(os.environ.get("LLM_API_KEY") or os.environ.get("OPENAI_API_KEY"))
    if kind == "auto":
        kind = "openai" if have_key else "replay"
    if kind == "openai":
        return OpenAIProposer(log_dir=log_dir, variant=variant)
    if kind == "replay":
        p = replay_path or (Path(__file__).resolve().parent / "replay"
                            / "whiteop_mzc_iter01.json")
        return ReplayProposer(p)
    raise ValueError(f"unknown proposer {kind!r}")
