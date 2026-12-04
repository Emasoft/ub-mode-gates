"""Verdict combination and report building for the UB gates."""

import json
from typing import Any, Iterable

PASS = "PASS"
FAIL = "FAIL"
INCOMPLETE = "INCOMPLETE"
NOT_APPLICABLE = "NOT_APPLICABLE"
STATUSES = frozenset({PASS, FAIL, INCOMPLETE, NOT_APPLICABLE})
GATE_KEYS = frozenset({"g1", "g2", "g3"})
_KNOWN = tuple(STATUSES)  # tuple membership uses ==, so unhashable items do not raise


def combine(statuses: Iterable[str]) -> str:
    """Fold statuses into one: FAIL beats INCOMPLETE beats the rest."""
    items = list(statuses)
    if FAIL in items:
        return FAIL
    if not items or INCOMPLETE in items or not all(i in _KNOWN for i in items):
        return INCOMPLETE
    if set(items) == {NOT_APPLICABLE}:
        return NOT_APPLICABLE
    return PASS


def gate(status: str, reasons: Iterable[str], details: dict | None = None) -> dict:
    """Build one gate result; an unknown status raises ValueError."""
    if status not in _KNOWN:
        raise ValueError(f"unknown status: {status!r}")
    return {"status": status, "reasons": list(reasons), "details": dict(details or {})}


def report(preflight: dict, gates: dict, changed: Iterable[str],
           removed: Iterable[str], limits: Any) -> dict:
    """Build the full report; gates must hold exactly g1, g2, g3."""
    if set(gates) != GATE_KEYS:
        raise ValueError(f"gates must have exactly {sorted(GATE_KEYS)}")
    ready = preflight["status"] == PASS
    verdict = combine(gates[k]["status"] for k in sorted(GATE_KEYS)) if ready else INCOMPLETE
    return {
        "verdict": verdict,
        "preflight": {"status": preflight["status"], "reasons": list(preflight["reasons"])},
        "gates": dict(gates),
        "changed": sorted(changed),
        "removed": sorted(removed),
        "limits": limits,
    }


def to_json(report: dict) -> str:
    """Serialize a report with sorted keys and 2-space indent."""
    return json.dumps(report, sort_keys=True, indent=2)


def exit_code(verdict: str) -> int:
    """Map a verdict to a process exit code."""
    codes = {PASS: 0, NOT_APPLICABLE: 0, FAIL: 1}
    return codes.get(verdict, 2)
