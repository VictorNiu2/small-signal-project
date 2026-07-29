"""wotrack - LLM-guided symbolic op-amp design with tracked reasoning."""

from .spice import Element, Netlist, parse_netlist, parse_spice_expr
from .engine import TransferFunction, derive_transfer_function, to_lcapy_netlist
from .conditions import Condition, ConditionResult, parse_condition
from .decisions import (
    Attribution,
    Decision,
    DecisionLog,
    DecisionStatus,
    DecisionType,
    attribute_failure,
)
from .verify import Metrics, compare_at_point, extract_metrics, log_uniform_sampler, sweep

__all__ = [
    # netlist + engine
    "Element",
    "Netlist",
    "parse_netlist",
    "parse_spice_expr",
    "TransferFunction",
    "derive_transfer_function",
    "to_lcapy_netlist",
    # tracked decisions
    "Condition",
    "ConditionResult",
    "parse_condition",
    "Decision",
    "DecisionLog",
    "DecisionStatus",
    "DecisionType",
    "Attribution",
    "attribute_failure",
    # verification
    "Metrics",
    "extract_metrics",
    "compare_at_point",
    "sweep",
    "log_uniform_sampler",
]
