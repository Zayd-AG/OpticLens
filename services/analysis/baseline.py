"""Deterministic, evidence-gated root-cause screening.

Callers supply independent reference and matched-part evidence. No truth labels
are accepted here. This is a screening baseline, never a causal proof.
"""

from __future__ import annotations

from dataclasses import dataclass
from math import isfinite
from statistics import mean, stdev

from .ewma import ewma


CAUSES = ("instrument_drift", "instrument_bias", "increased_noise",
          "defective_batch", "environmental_effect", "operator_bias",
          "combined_faults", "insufficient_evidence", "normal_control")


@dataclass(frozen=True)
class Evidence:
    baseline_reference: tuple[float, ...]
    current_reference: tuple[float, ...]
    reference_sessions_baseline: int
    reference_sessions_current: int
    reference_time_ordered: bool
    matched_peer_differences: tuple[float, ...] = ()
    batch_peer_differences: tuple[float, ...] = ()
    environmental_slope: float | None = None
    environmental_se: float | None = None
    operator_differences: tuple[float, ...] = ()
    certificate_valid: bool = False
    practical_shift: float = 0.1


@dataclass(frozen=True)
class ScreeningResult:
    cause: str
    signals: tuple[str, ...]
    limitations: tuple[str, ...]


def investigate(e: Evidence) -> ScreeningResult:
    if e.practical_shift <= 0 or not isfinite(e.practical_shift):
        raise ValueError("positive finite practical shift required")
    if not e.certificate_valid or len(e.baseline_reference) < 30 or len(e.current_reference) < 8 or (
        e.reference_sessions_baseline < 5 or e.reference_sessions_current < 3 or not e.reference_time_ordered
    ):
        return ScreeningResult("insufficient_evidence", (), ("independent_reference_gate_failed",))
    baseline = e.baseline_reference
    current = e.current_reference
    if not all(isfinite(x) for x in (*baseline, *current, *e.matched_peer_differences,
                                     *e.batch_peer_differences, *e.operator_differences)):
        raise ValueError("finite evidence required")
    base_mean = mean(baseline)
    base_sd = stdev(baseline)
    if base_sd <= 0:
        return ScreeningResult("insufficient_evidence", (), ("zero_reference_scale",))
    signals = []
    # Reference readings are pre-aggregated into independent sessions by caller.
    current_mean = mean(current)
    shift = current_mean - base_mean
    n = len(current)
    x_center = (n - 1) / 2
    sxx = sum((i - x_center) ** 2 for i in range(n))
    slope = sum((i - x_center) * (v - current_mean) for i, v in enumerate(current)) / sxx
    intercept = current_mean - slope * x_center
    residual = sum((v - intercept - slope * i) ** 2 for i, v in enumerate(current))
    slope_se = (residual / (n - 2) / sxx) ** 0.5
    if abs(slope) * (n - 1) >= e.practical_shift and abs(slope) > 2.5 * slope_se:
        signals.append("instrument_drift")
    elif abs(shift) >= max(e.practical_shift, 3 * base_sd / n ** 0.5):
        signals.append("instrument_bias")
    elif any(p.alarm for p in ewma(list(current), base_mean, base_sd)):
        signals.append("reference_ewma_candidate")
    if stdev(current) > 2 * base_sd and abs(shift) < e.practical_shift:
        signals.append("increased_noise")
    if len(e.matched_peer_differences) >= 8 and abs(mean(e.matched_peer_differences)) >= e.practical_shift:
        signals.append("matched_peer_shift")
    if len(e.batch_peer_differences) >= 8 and abs(mean(e.batch_peer_differences)) >= e.practical_shift:
        signals.append("defective_batch")
    if e.environmental_slope is not None and e.environmental_se is not None:
        if e.environmental_se <= 0 or not all(isfinite(x) for x in (e.environmental_slope, e.environmental_se)):
            raise ValueError("invalid environmental coefficient uncertainty")
        if abs(e.environmental_slope) > 3 * e.environmental_se:
            signals.append("environmental_effect")
    if len(e.operator_differences) >= 8 and abs(mean(e.operator_differences)) >= e.practical_shift:
        signals.append("operator_bias")
    primary = [s for s in signals if s in CAUSES and s not in ("normal_control", "insufficient_evidence")]
    # An instrument trend/offset needs an independent matched-peer production
    # shift to support attribution. A simultaneous batch shift remains combined
    # evidence and is not suppressed by this rule.
    if "matched_peer_shift" not in signals and "defective_batch" not in signals:
        primary = [s for s in primary if s not in ("instrument_drift", "instrument_bias")]
    # A reference shift with a batch shift is not safely attributable.
    if len(primary) > 1:
        cause = "combined_faults"
    elif primary:
        cause = primary[0]
    elif signals:
        cause = "insufficient_evidence"
    else:
        cause = "normal_control"
    limitations = ("screening_not_causal_proof",)
    if "matched_peer_shift" in signals and not any(s.startswith("instrument_") for s in signals):
        limitations += ("peer_shift_without_reference_confirmation",)
    return ScreeningResult(cause, tuple(signals), limitations)

