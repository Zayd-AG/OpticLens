"""Two-sided EWMA using frozen, independent observation scale."""

from __future__ import annotations

from dataclasses import dataclass
from math import isfinite, sqrt


@dataclass(frozen=True)
class EWMAPoint:
    index: int
    value: float
    lower: float
    upper: float
    alarm: bool


def ewma(values: list[float], center: float, sigma: float, smoothing: float = 0.2,
         limit_width: float = 3.0) -> list[EWMAPoint]:
    if not (0 < smoothing <= 1 and limit_width > 0 and sigma > 0):
        raise ValueError("invalid EWMA parameters")
    if not all(isfinite(x) for x in [center, sigma, smoothing, limit_width, *values]):
        raise ValueError("all values must be finite")
    z = center
    result = []
    for t, x in enumerate(values, 1):
        z = smoothing * x + (1 - smoothing) * z
        sd = sigma * sqrt(smoothing / (2 - smoothing) * (1 - (1 - smoothing) ** (2 * t)))
        lower, upper = center - limit_width * sd, center + limit_width * sd
        result.append(EWMAPoint(t, z, lower, upper, z < lower or z > upper))
    return result

