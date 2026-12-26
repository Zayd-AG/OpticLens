"""Matched-part instrument agreement; no claim from correlation alone."""

from __future__ import annotations

from dataclasses import dataclass
from math import isfinite, sqrt
from statistics import mean, stdev

from .distributions import t_critical, t_two_sided_p


@dataclass(frozen=True)
class AgreementResult:
    n: int
    pearson_r: float | None
    mean_difference: float
    difference_ci95: tuple[float, float]
    bland_altman_limits: tuple[float, float]
    paired_t: float | None
    paired_p: float | None


def matched_agreement(pairs: list[tuple[float, float]]) -> AgreementResult:
    if len(pairs) < 3 or not all(isfinite(x) and isfinite(y) for x, y in pairs):
        raise ValueError("at least three finite matched pairs required")
    xs, ys = zip(*pairs)
    diffs = [x - y for x, y in pairs]
    n = len(diffs)
    md, sd = mean(diffs), stdev(diffs)
    sx, sy = stdev(xs), stdev(ys)
    r = None if sx == 0 or sy == 0 else sum((x - mean(xs)) * (y - mean(ys)) for x, y in pairs) / ((n - 1) * sx * sy)
    t = None if sd == 0 else md / (sd / sqrt(n))
    p = None if t is None else t_two_sided_p(t, n - 1)
    margin = t_critical(n - 1) * sd / sqrt(n)
    return AgreementResult(n, r, md, (md - margin, md + margin),
                           (md - 1.96 * sd, md + 1.96 * sd), t, p)

