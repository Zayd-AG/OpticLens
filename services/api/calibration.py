"""Deterministic certification and scheduling rules."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any


def certification_status(calibrations: list[dict[str, Any]],
                         certificates: list[dict[str, Any]],
                         at: datetime, alert_days: int = 30) -> dict[str, Any]:
    if at.tzinfo is None or not (0 <= alert_days <= 365):
        raise ValueError("timezone-aware time and bounded alert days required")
    signed = sorted((c for c in calibrations if c.get("signed_off_at")),
                    key=lambda c: c["performed_at"], reverse=True)
    latest = signed[0] if signed else None
    cert = next((c for c in certificates
                 if latest and str(c["id"]) == str(latest["reference_id"])), None)
    valid = bool(latest and latest["result"] in {"pass", "adjusted"} and cert and
                 cert["valid_from"] <= at < cert["valid_to"] and
                 latest["performed_at"] <= at)
    expires = cert["valid_to"] if cert else None
    return {"status": "certified" if valid else "uncertified_or_expired",
            "calibration_id": str(latest["id"]) if latest else None,
            "certificate_id": str(cert["id"]) if cert else None,
            "certificate_expires_at": expires.isoformat() if expires else None,
            "expiration_alert": bool(valid and expires <= at + timedelta(days=alert_days)),
            "evaluated_at": at.astimezone(timezone.utc).isoformat()}


def validate_schedule(start: datetime, end: datetime, due: datetime | None) -> None:
    if start.tzinfo is None or end.tzinfo is None or not start < end:
        raise ValueError("ordered timezone-aware schedule required")
    if end - start > timedelta(hours=12):
        raise ValueError("single appointment exceeds twelve hours")
    if due is not None and end > due:
        raise ValueError("appointment ends after task due date")
