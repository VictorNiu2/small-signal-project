"""Classify saved cohort records without treating API billing errors as results."""

from __future__ import annotations


def is_credit_interrupted(record: dict) -> bool:
    acceptance = record.get("acceptance") or {}
    error = str(acceptance.get("stalled_because") or "").lower()
    return ("credit_balance_exhausted" in error
            or "no credits remaining" in error
            or "insufficient_quota" in error)
