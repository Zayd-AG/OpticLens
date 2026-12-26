"""Deterministic certification and scheduling rules."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any


def certification_status(calibrations: list[dict[str, Any]],
                         certificates: list[dict[str, Any]],
                         at: datetime, alert_days: int = 30,
                         metric_code: str | None = None) -> dict[str, Any]:
    if at.tzinfo is None or not (0 <= alert_days <= 365):
        raise ValueError("timezone-aware time and bounded alert days required")
    metrics = sorted({c["metric_code"] for c in certificates if c.get("metric_code")})
    if metric_code is None and len(metrics) > 1:
        by_metric = {metric: certification_status(calibrations, certificates, at, alert_days, metric)
                     for metric in metrics}
        return {"status": "certified" if all(x["status"] == "certified" for x in by_metric.values())
                else "uncertified_or_expired", "metrics": by_metric,
                "expiration_alert": any(x["expiration_alert"] for x in by_metric.values()),
                "calibration_id": None, "certificate_id": None,
                "certificate_expires_at": None,
                "evaluated_at": at.astimezone(timezone.utc).isoformat()}
    eligible_ids = {str(c["id"]) for c in certificates
                    if metric_code is None or c.get("metric_code") == metric_code}
    signed = sorted((c for c in calibrations if c.get("signed_off_at")
                     and str(c.get("reference_id")) in eligible_ids),
                    key=lambda c: c["performed_at"], reverse=True)
    latest = signed[0] if signed else None
    cert = next((c for c in certificates
                 if latest and str(c["id"]) == str(latest["reference_id"])), None)
    valid = bool(latest and latest["result"] in {"pass", "adjusted"} and cert and
                 cert["valid_from"] <= at < cert["valid_to"] and
                 latest["performed_at"] <= at)
    expires = cert["valid_to"] if cert else None
    status = "certified" if valid else ("failed_calibration" if latest and latest["result"] == "fail"
                                          else "uncertified_or_expired")
    return {"status": status, "metric_code": metric_code or (metrics[0] if len(metrics) == 1 else None),
            "calibration_id": str(latest["id"]) if latest else None,
            "certificate_id": str(cert["id"]) if cert else None,
            "certificate_expires_at": expires.isoformat() if expires else None,
            "expiration_alert": bool(valid and expires <= at + timedelta(days=alert_days)),
            "evaluated_at": at.astimezone(timezone.utc).isoformat()}


def aggregate_certification(calibrations: list[dict[str, Any]],
                            certificates: list[dict[str, Any]],
                            required_metrics: set[str], at: datetime,
                            alert_days: int = 30) -> dict[str, Any]:
    """An unrelated pass cannot clear a failed or absent required metric."""
    metrics = sorted(required_metrics | {c["metric_code"] for c in certificates
                                         if c.get("metric_code")})
    states = {metric: certification_status(calibrations, certificates, at,
                                            alert_days, metric) for metric in metrics}
    if states and all(x["status"] == "certified" for x in states.values()):
        status = "certified"
    elif any(x["status"] == "failed_calibration" for x in states.values()):
        status = "failed_calibration"
    else:
        status = "uncertified_or_expired"
    expiries = [x["certificate_expires_at"] for x in states.values()
                if x["certificate_expires_at"]]
    latest = sorted((c for c in calibrations if c.get("signed_off_at")),
                    key=lambda c: c["performed_at"], reverse=True)
    return {"status": status, "metrics": states,
            "calibration_id": str(latest[0]["id"]) if latest else None,
            "certificate_id": None,
            "certificate_expires_at": min(expiries) if expiries else None,
            "expiration_alert": any(x["expiration_alert"] for x in states.values()),
            "evaluated_at": at.astimezone(timezone.utc).isoformat()}


def validate_schedule(start: datetime, end: datetime, due: datetime | None) -> None:
    if start.tzinfo is None or end.tzinfo is None or not start < end:
        raise ValueError("ordered timezone-aware schedule required")
    if end - start > timedelta(hours=12):
        raise ValueError("single appointment exceeds twelve hours")
    if due is not None and end > due:
        raise ValueError("appointment ends after task due date")
