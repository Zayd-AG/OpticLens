"""Deterministic, side-effect-free Phase 4 workflow rules."""

from __future__ import annotations

from typing import Any

INVESTIGATION_TRANSITIONS = {
    "draft": {"open"},
    "open": {"resolved"},
    "resolved": {"open", "closed"},
    "closed": set(),
}
TASK_TRANSITIONS = {
    "proposed": {"approved", "cancelled"},
    "approved": {"in_progress", "cancelled"},
    "in_progress": {"completed", "cancelled"},
    "completed": set(),
    "cancelled": set(),
}


class InvalidTransition(ValueError):
    pass


def transition(kind: str, current: str, requested: str) -> None:
    graph = INVESTIGATION_TRANSITIONS if kind == "investigation" else TASK_TRANSITIONS
    if current not in graph or requested not in graph[current]:
        raise InvalidTransition(f"{kind}: {current} -> {requested} is not allowed")


def validate_evidence(references: list[str], available: set[str]) -> None:
    if len(references) > 100 or any(not isinstance(x, str) or x not in available for x in references):
        raise ValueError("unknown or excessive evidence references")


def deterministic_draft(report: dict[str, Any]) -> dict[str, Any]:
    """Produce a bounded investigation starting point without model judgment."""
    evidence = report.get("evidence_json") or {}
    ids = evidence.get("evidence_ids", []) if isinstance(evidence, dict) else []
    ids = [x for x in ids if isinstance(x, str)][:100]
    classification = report["classification"]
    cause = {
        "instrument_suspected": "instrument_undetermined",
        "product_suspected": "product_undetermined",
        "process_suspected": "process_undetermined",
    }.get(classification, "insufficient_evidence")
    return {
        "source": "deterministic",
        "report_id": str(report["id"]),
        "classification": classification,
        "hypotheses": [{"rank": 1, "cause_code": cause,
                        "supporting_evidence": ids, "contradicting_evidence": [],
                        "confidence": "unassessed"}],
        "missing_evidence": [] if ids else ["no_evidence_ids_in_report"],
        "recommended_checks": ["Review independent reference and matched-part evidence",
                               "Confirm certificate validity and data freshness"],
    }
