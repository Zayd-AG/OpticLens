"""Frozen baseline Individuals and moving-range control charts."""

from __future__ import annotations

from dataclasses import dataclass
from math import isfinite


@dataclass(frozen=True)
class ControlLimits:
    center: float
    sigma: float
    lower: float
    upper: float
    mr_upper: float


@dataclass(frozen=True)
class ControlSignal:
    index: int
    shift: bool
    variance: bool
    specification_breach: bool | None


def fit_individuals(baseline: list[float]) -> ControlLimits:
    if len(baseline) < 20 or not all(isfinite(v) for v in baseline):
        raise ValueError("at least 20 finite baseline observations required")
    center = sum(baseline) / len(baseline)
    moving = [abs(b - a) for a, b in zip(baseline, baseline[1:])]
    mrbar = sum(moving) / len(moving)
    if mrbar <= 0:
        raise ValueError("baseline has zero moving-range scale")
    sigma = mrbar / 1.128  # d2 for ranges of independent normal pairs
    return ControlLimits(center, sigma, center - 3 * sigma, center + 3 * sigma,
                         3.267 * mrbar)  # D4 for moving range of two


def screen(values: list[float], limits: ControlLimits,
           specification: tuple[float | None, float | None] | None = None,
           previous: float | None = None) -> list[ControlSignal]:
    if not all(isfinite(x) for x in values) or (previous is not None and not isfinite(previous)):
        raise ValueError("finite observations required")
    if specification is not None:
        lo, hi = specification
        if lo is not None and hi is not None and lo >= hi:
            raise ValueError("invalid specification")
    out = []
    last = previous
    for i, x in enumerate(values):
        breach = None
        if specification is not None:
            lo, hi = specification
            breach = (lo is not None and x < lo) or (hi is not None and x > hi)
        out.append(ControlSignal(i, x < limits.lower or x > limits.upper,
                                 last is not None and abs(x - last) > limits.mr_upper, breach))
        last = x
    return out

