"""Capability against engineering limits and an independently selected stable baseline.

This is descriptive analysis, not a product disposition decision. Phase 3
Individuals/moving-range limits provide the within-process scale and stability
screen. The caller must supply a previously selected reference period.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from math import isfinite

from .spc import fit_individuals, screen


@dataclass(frozen=True)
class CapabilityResult:
    status: str
    n: int
    baseline_n: int
    mean: float | None
    within_sigma: float | None
    cp: float | None
    cpk: float | None
    lower_specification: float | None
    upper_specification: float | None
    stability_signals: int
    reason: str | None
    method: str = "individuals_moving_range_d2_1_128_v1"

    def asdict(self) -> dict:
        return asdict(self)


def capability(values: list[float], baseline: list[float], *,
               lower: float | None, upper: float | None) -> CapabilityResult:
    if lower is None and upper is None:
        raise ValueError("at least one engineering specification limit is required")
    if any(x is not None and not isfinite(x) for x in (lower, upper)) or (
            lower is not None and upper is not None and lower >= upper):
        raise ValueError("invalid engineering specification limits")
    if not all(isfinite(x) for x in (*values, *baseline)):
        raise ValueError("finite observations required")
    n = len(values)
    common = dict(n=n, baseline_n=len(baseline), lower_specification=lower,
                  upper_specification=upper)
    if n < 30 or len(baseline) < 20 or len(values) < 8:
        return CapabilityResult("insufficient_data", **common, mean=None,
                                within_sigma=None, cp=None, cpk=None,
                                stability_signals=0, reason="30 observations, including 20 stable baseline readings and 8 subsequent readings, are required")
    mean = sum(values) / n
    try:
        limits = fit_individuals(baseline)
    except ValueError as exc:
        return CapabilityResult("zero_variance", **common, mean=mean,
                                within_sigma=None, cp=None, cpk=None,
                                stability_signals=0, reason=str(exc))
    flags = screen(values, limits, previous=baseline[-1])
    alarms = sum(x.shift or x.variance for x in flags)
    # A persistent change of center can evade three-sigma point limits.
    run = 0
    side = 0
    for x in values:
        current_side = 1 if x > limits.center else -1 if x < limits.center else 0
        run = run + 1 if current_side and current_side == side else 1 if current_side else 0
        side = current_side
        if run == 8:
            alarms += 1
    if alarms:
        return CapabilityResult("unstable", **common, mean=mean,
                                within_sigma=limits.sigma, cp=None, cpk=None,
                                stability_signals=alarms,
                                reason="control signal or persistent run; capability indices are unreliable")
    sigma = limits.sigma
    cp = ((upper - lower) / (6 * sigma)
          if lower is not None and upper is not None else None)
    sides = []
    if lower is not None:
        sides.append((mean - lower) / (3 * sigma))
    if upper is not None:
        sides.append((upper - mean) / (3 * sigma))
    return CapabilityResult("available", **common, mean=mean,
                            within_sigma=sigma, cp=cp, cpk=min(sides),
                            stability_signals=0, reason=None)
