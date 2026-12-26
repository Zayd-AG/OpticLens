"""Classical OLS environmental association with explicit uncertainty."""

from __future__ import annotations

from dataclasses import dataclass
from math import isfinite, sqrt

from .distributions import t_critical, t_two_sided_p


@dataclass(frozen=True)
class RegressionResult:
    terms: tuple[str, ...]
    coefficients: tuple[float, ...]
    standard_errors: tuple[float, ...]
    ci95: tuple[tuple[float, float], ...]
    p_values: tuple[float | None, ...]
    residual_df: int
    r_squared: float


def _solve(a: list[list[float]], b: list[float]) -> list[float]:
    n = len(b)
    m = [row[:] + [b[i]] for i, row in enumerate(a)]
    for j in range(n):
        pivot = max(range(j, n), key=lambda i: abs(m[i][j]))
        if abs(m[pivot][j]) < 1e-12:
            raise ValueError("design matrix is rank deficient")
        m[j], m[pivot] = m[pivot], m[j]
        scale = m[j][j]
        m[j] = [v / scale for v in m[j]]
        for i in range(n):
            if i != j:
                factor = m[i][j]
                m[i] = [u - factor * v for u, v in zip(m[i], m[j])]
    return [row[-1] for row in m]


def regress(y: list[float], factors: dict[str, list[float]]) -> RegressionResult:
    names = tuple(sorted(factors))
    if not names or len(y) <= len(names) + 2 or any(len(v) != len(y) for v in factors.values()):
        raise ValueError("insufficient aligned observations or factors")
    if not all(isfinite(v) for v in y) or not all(isfinite(v) for a in factors.values() for v in a):
        raise ValueError("finite observations required")
    x = [[1.0] + [factors[name][i] for name in names] for i in range(len(y))]
    k = len(names) + 1
    gram = [[sum(row[i] * row[j] for row in x) for j in range(k)] for i in range(k)]
    xy = [sum(row[j] * value for row, value in zip(x, y)) for j in range(k)]
    beta = _solve(gram, xy)
    residuals = [value - sum(c * v for c, v in zip(beta, row)) for value, row in zip(y, x)]
    df = len(y) - k
    mse = sum(r * r for r in residuals) / df
    inverse = [_solve(gram, [float(i == j) for i in range(k)]) for j in range(k)]
    se = [sqrt(max(0.0, mse * inverse[i][i])) for i in range(k)]
    critical = t_critical(df)
    total = sum((v - sum(y) / len(y)) ** 2 for v in y)
    return RegressionResult(("intercept", *names), tuple(beta), tuple(se),
                            tuple((v - critical * s, v + critical * s) for v, s in zip(beta, se)),
                            tuple(t_two_sided_p(v / s, df) if s > 0 else None for v, s in zip(beta, se)),
                            df, 1 - sum(r * r for r in residuals) / total if total else 0.0)

