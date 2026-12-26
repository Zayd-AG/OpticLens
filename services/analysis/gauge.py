"""Balanced crossed part x operator ANOVA variance components.

Each instrument is analysed separately; pooling different instruments as
"operators" would confound reproducibility with station effects.
"""

from __future__ import annotations

from dataclasses import dataclass
from collections import defaultdict
from math import isfinite


@dataclass(frozen=True)
class GaugeResult:
    parts: int
    operators: int
    repeats: int
    mean_squares: dict[str, float]
    variance: dict[str, float]
    total_gauge_variance: float
    total_variance: float


def crossed_anova(rows: list[tuple[str, str, float]]) -> GaugeResult:
    """Return method-of-moments components for balanced random effects.

    rows are (part, operator, value), with equal repeats in every cell.
    Negative component estimates are truncated independently to zero.
    """
    cells: dict[tuple[str, str], list[float]] = defaultdict(list)
    for part, operator, value in rows:
        if not part or not operator or not isfinite(value):
            raise ValueError("part, operator and finite value required")
        cells[(part, operator)].append(float(value))
    parts = sorted({p for p, _ in cells})
    operators = sorted({o for _, o in cells})
    if len(parts) < 2 or len(operators) < 2:
        raise ValueError("at least two parts and two operators required")
    if len(cells) != len(parts) * len(operators):
        raise ValueError("design must be fully crossed")
    counts = {len(v) for v in cells.values()}
    if len(counts) != 1 or min(counts) < 2:
        raise ValueError("all cells need the same number of at least two repeats")
    p, o, r = len(parts), len(operators), counts.pop()
    cell_mean = {key: sum(v) / r for key, v in cells.items()}
    part_mean = {part: sum(cell_mean[(part, op)] for op in operators) / o for part in parts}
    op_mean = {op: sum(cell_mean[(part, op)] for part in parts) / p for op in operators}
    grand = sum(cell_mean.values()) / (p * o)
    ss_part = o * r * sum((v - grand) ** 2 for v in part_mean.values())
    ss_op = p * r * sum((v - grand) ** 2 for v in op_mean.values())
    ss_inter = r * sum((cell_mean[(part, op)] - part_mean[part] - op_mean[op] + grand) ** 2
                       for part in parts for op in operators)
    ss_repeat = sum((v - cell_mean[key]) ** 2 for key, values in cells.items() for v in values)
    ms = {"part": ss_part / (p - 1), "operator": ss_op / (o - 1),
          "interaction": ss_inter / ((p - 1) * (o - 1)),
          "repeat": ss_repeat / (p * o * (r - 1))}
    variance = {
        "repeatability": ms["repeat"],
        "operator_part": max(0.0, (ms["interaction"] - ms["repeat"]) / r),
        "reproducibility": max(0.0, (ms["operator"] - ms["interaction"]) / (p * r)),
        "part_to_part": max(0.0, (ms["part"] - ms["interaction"]) / (o * r)),
    }
    gauge = sum(variance[k] for k in ("repeatability", "operator_part", "reproducibility"))
    return GaugeResult(p, o, r, ms, variance, gauge, gauge + variance["part_to_part"])

