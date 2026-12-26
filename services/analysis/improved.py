"""Reference-aware deterministic screening, with explicit abstention."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from math import isfinite, sqrt
from statistics import mean, median, stdev

from .ewma import ewma


def _time(value: str) -> datetime:
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if dt.tzinfo is None or dt.utcoffset().total_seconds() != 0:
        raise ValueError("UTC time required")
    return dt


@dataclass(frozen=True)
class ReferenceResidual:
    measurement_id: str
    instrument_id: str
    metric_code: str
    device_time: str
    residual: float
    uncertainty: float
    ambient_temp_c: float | None


def reference_residuals(events: list[dict], certificates: list[dict]) -> tuple[list[ReferenceResidual], dict[str, int]]:
    """Join observed references to certificates without using synthetic truth."""
    registry = {c["id"]: c for c in certificates}
    accepted = []
    rejected = {"missing_certificate": 0, "expired_certificate": 0, "metric_mismatch": 0}
    seen = set()
    for event in events:
        mid = event["measurement_id"]
        if mid in seen:
            raise ValueError("duplicate reference measurement ID")
        seen.add(mid)
        cert = registry.get(event.get("reference_id"))
        if cert is None:
            rejected["missing_certificate"] += 1
            continue
        if cert["metric_code"] != event["metric_code"] or cert["unit"] != event["unit"]:
            rejected["metric_mismatch"] += 1
            continue
        if not (_time(cert["valid_from"]) <= _time(event["device_time"]) < _time(cert["valid_to"])):
            rejected["expired_certificate"] += 1
            continue
        value = float(event["value_decimal"])
        nominal = float(cert["nominal_value"])
        uncertainty = float(cert["uncertainty"])
        if not all(isfinite(v) for v in (value, nominal, uncertainty)) or uncertainty < 0:
            raise ValueError("invalid reference value or uncertainty")
        ambient = event.get("ambient_temp_c")
        accepted.append(ReferenceResidual(mid, event["instrument_id"], event["metric_code"],
                                          event["device_time"], value - nominal, uncertainty,
                                          float(ambient) if ambient is not None else None))
    return accepted, rejected


@dataclass(frozen=True)
class EvidenceV2:
    baseline_reference: tuple[float, ...]
    current_reference: tuple[float, ...]
    matched_peer_baseline: tuple[float, ...]
    matched_peer_current: tuple[float, ...]
    reference_certificate_valid: bool
    reference_uncertainty: float
    batch_peer_differences: tuple[float, ...] = ()
    operator_differences: tuple[float, ...] = ()
    environmental_slope: float | None = None
    environmental_se: float | None = None
    practical_shift: float = 0.1


@dataclass(frozen=True)
class ImprovedResult:
    cause: str
    anomaly_detected: bool
    signals: tuple[str, ...]
    exclusions: tuple[str, ...]


def _robust(values: tuple[float, ...], floor: float) -> tuple[float, float]:
    center = median(values)
    mad = median(abs(v - center) for v in values)
    return center, max(1.4826 * mad, floor)


def cusum(values: tuple[float, ...], center: float, sigma: float,
          target_shift_sigma: float = 1.0, decision_interval: float = 5.0) -> list[bool]:
    """Two-sided tabular CUSUM; k=target/2 and h in sigma units."""
    if not (sigma > 0 and target_shift_sigma > 0 and decision_interval > 0):
        raise ValueError("invalid CUSUM parameters")
    upper = lower = 0.0
    flags = []
    k = target_shift_sigma / 2
    for x in values:
        if not isfinite(x):
            raise ValueError("finite CUSUM input required")
        z = (x - center) / sigma
        upper = max(0.0, upper + z - k)
        lower = max(0.0, lower - z - k)
        flags.append(upper > decision_interval or lower > decision_interval)
    return flags


def _trend(values: tuple[float, ...], practical: float) -> bool:
    n = len(values)
    xbar = (n - 1) / 2
    ybar = mean(values)
    sxx = sum((i - xbar) ** 2 for i in range(n))
    slope = sum((i - xbar) * (v - ybar) for i, v in enumerate(values)) / sxx
    intercept = ybar - slope * xbar
    residual = sum((v - intercept - slope * i) ** 2 for i, v in enumerate(values))
    se = sqrt(residual / (n - 2) / sxx)
    return abs(slope) * (n - 1) >= practical and (se == 0 or abs(slope) > 2.5 * se)


def investigate_v2(e: EvidenceV2, *, with_reference: bool) -> ImprovedResult:
    if e.practical_shift <= 0 or e.reference_uncertainty < 0 or not all(isfinite(x) for x in (
        *e.baseline_reference, *e.current_reference, *e.matched_peer_baseline,
        *e.matched_peer_current, *e.batch_peer_differences, *e.operator_differences,
        e.practical_shift, e.reference_uncertainty,
    )):
        raise ValueError("invalid evidence")
    signals = []
    exclusions = []
    # Peer comparison is a candidate without a certified reference. It is
    # centered on a frozen matched-part baseline rather than product means.
    peer_shift = False
    peer_trend = False
    if len(e.matched_peer_baseline) >= 20 and len(e.matched_peer_current) >= 8:
        peer_center, peer_scale = _robust(e.matched_peer_baseline, 0.03)
        peer_delta = mean(e.matched_peer_current) - peer_center
        peer_mean_shift = abs(peer_delta) >= max(e.practical_shift, 3 * peer_scale / sqrt(len(e.matched_peer_current)))
        peer_trend = _trend(e.matched_peer_current, e.practical_shift)
        peer_shift = peer_mean_shift or peer_trend
        if peer_shift:
            signals.append("matched_peer_trend" if peer_trend else "matched_peer_shift")
    else:
        exclusions.append("sparse_matched_peers")
    reference_ok = (with_reference and e.reference_certificate_valid and
                    len(e.baseline_reference) >= 30 and len(e.current_reference) >= 8)
    if not reference_ok:
        exclusions.append("reference_gate_failed")
        return ImprovedResult("insufficient_evidence", peer_shift, tuple(signals), tuple(exclusions))
    center, sigma = _robust(e.baseline_reference, 0.04)
    current = e.current_reference
    uncertainty = sqrt(e.reference_uncertainty ** 2 + sigma ** 2 / len(current))
    decision = max(e.practical_shift, 2 * uncertainty)
    shift = mean(current) - center
    trend = _trend(current, decision)
    ewma_alarm = any(point.alarm for point in ewma(list(current), center, sigma, 0.2, 3.0))
    cusum_alarm = any(cusum(current, center, sigma, 1.0, 5.0))
    reference_signal = abs(shift) >= max(decision, 3 * sigma / sqrt(len(current)))
    if ewma_alarm:
        signals.append("reference_ewma")
    if cusum_alarm:
        signals.append("reference_cusum")
    if (trend or (peer_trend and (ewma_alarm or cusum_alarm))) and (ewma_alarm or cusum_alarm or reference_signal):
        signals.append("instrument_drift")
    elif reference_signal:
        signals.append("instrument_bias")
    # Remove a linear trend before testing for measurement noise increase.
    # The old raw-variance test incorrectly called strong drift combined faults.
    n = len(current)
    xbar = (n - 1) / 2
    ybar = mean(current)
    sxx = sum((i - xbar) ** 2 for i in range(n))
    slope = sum((i - xbar) * (v - ybar) for i, v in enumerate(current)) / sxx
    detrended = [v - ybar - slope * (i - xbar) for i, v in enumerate(current)]
    if stdev(detrended) > 2.5 * sigma and not trend:
        signals.append("increased_noise")
    if len(e.batch_peer_differences) >= 8 and abs(mean(e.batch_peer_differences)) >= e.practical_shift:
        signals.append("defective_batch")
    if len(e.operator_differences) >= 8 and abs(mean(e.operator_differences)) >= e.practical_shift:
        signals.append("operator_bias")
    if e.environmental_slope is not None and e.environmental_se is not None:
        if e.environmental_se <= 0 or not all(isfinite(x) for x in (e.environmental_slope, e.environmental_se)):
            raise ValueError("invalid environmental regression")
        if abs(e.environmental_slope) > 3 * e.environmental_se:
            signals.append("environmental_effect")
    primary = [s for s in signals if s in ("instrument_drift", "instrument_bias", "increased_noise",
                                           "defective_batch", "operator_bias", "environmental_effect")]
    if not peer_shift and "defective_batch" not in primary:
        primary = [s for s in primary if s not in ("instrument_drift", "instrument_bias")]
    if len(primary) > 1:
        cause = "combined_faults"
    elif primary:
        cause = primary[0]
    elif signals:
        cause = "insufficient_evidence"
    else:
        cause = "normal_control"
    return ImprovedResult(cause, bool(signals), tuple(signals), tuple(exclusions))

