"""Interpretable forecasts of certified-reference residuals only.

Rolling origins use observations strictly before each target. No statistical
prediction interval is claimed: small, sparse synthetic cohorts do not support
calibrated interval coverage.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timedelta
from math import isfinite, sqrt
from statistics import mean, median


@dataclass(frozen=True)
class ReferencePoint:
    at: datetime
    residual: float


@dataclass(frozen=True)
class ForecastResult:
    status: str
    n: int
    selected_method: str | None
    horizon_steps: int
    cadence_days: float | None
    predictions: tuple[float, ...]
    forecast_times: tuple[str, ...]
    tolerance: float
    crossing_step: int | None
    warning: bool
    backtest: dict
    reason: str | None
    method_version: str = "reference_residual_rolling_v1"

    def asdict(self) -> dict:
        return asdict(self)


def _predict(values: list[float], method: str, horizon: int) -> float:
    if method == "last":
        return values[-1]
    if method == "mean":
        return mean(values)
    if method == "linear":
        n = len(values)
        center = (n - 1) / 2
        avg = mean(values)
        slope = sum((i - center) * (x - avg) for i, x in enumerate(values)) / sum((i - center)**2 for i in range(n))
        return avg + slope * ((n - 1) / 2 + horizon)
    if method == "smooth":
        level = values[0]
        for value in values[1:]:
            level = 0.3 * value + 0.7 * level
        return level
    raise ValueError("unknown forecast method")


def forecast(points: list[ReferencePoint], tolerance: float, *, horizon_steps: int = 5,
             minimum_history: int = 12) -> ForecastResult:
    if not isfinite(tolerance) or tolerance <= 0 or not 1 <= horizon_steps <= 30:
        raise ValueError("positive tolerance and horizon 1..30 required")
    points = sorted(points, key=lambda p: p.at)
    n = len(points)
    empty = dict(n=n, selected_method=None, horizon_steps=horizon_steps,
                 cadence_days=None, predictions=(), forecast_times=(), tolerance=tolerance,
                 crossing_step=None, warning=False, backtest={})
    if n < minimum_history + 12:
        return ForecastResult("insufficient_history", **empty,
                              reason=f"at least {minimum_history + 12} valid reference readings required for train, selection and test")
    if any(p.at.tzinfo is None or not isfinite(p.residual) for p in points):
        raise ValueError("aware timestamps and finite residuals required")
    intervals = [(b.at - a.at).total_seconds() / 86400 for a, b in zip(points, points[1:])]
    if any(x <= 0 for x in intervals):
        return ForecastResult("invalid_cadence", **empty, reason="duplicate or reversed reference times")
    cadence = median(intervals)
    if max(intervals) > 3 * cadence or min(intervals) < cadence / 3:
        return ForecastResult("irregular_cadence", **empty, reason="reference cadence varies by more than threefold")
    values = [p.residual for p in points]
    if abs(values[-1]) >= tolerance:
        return ForecastResult("observed_tolerance_breach", **empty,
                              reason="latest measured residual already reaches tolerance; investigate the observation")
    early = values[:minimum_history]
    center = median(early)
    scale = max(median(abs(x-center) for x in early)*1.4826,1e-9)
    if any(abs(b-a) > 6*scale for a,b in zip(values,values[1:])):
        return ForecastResult("abrupt_change", **empty, reason="abrupt residual step violates trend forecast assumptions")
    methods = ("last", "mean", "linear", "smooth")
    # The final horizon is evaluated only when at least two origins exist.
    split = max(minimum_history + 7, int(n*0.75))
    horizons = tuple(h for h in (1, 3, 5) if h <= horizon_steps and
                     split-minimum_history >= h+1 and n-split >= h+1)
    if not horizons:
        return ForecastResult("insufficient_backtest", **empty, reason="insufficient origins for chronological backtesting")
    metrics = {}
    selection = {}
    for method in methods:
        by_horizon = {}
        select_horizon = {}
        for h in horizons:
            for section,origins,target in (("selection",range(minimum_history,split-h+1),select_horizon),
                                           ("test",range(split,n-h+1),by_horizon)):
                errors = []
                false_warnings = hits = misses = 0
                for origin in origins:
                    predicted = _predict(values[:origin], method, h)
                    actual = values[origin + h - 1]
                    errors.append(predicted - actual)
                    warned = abs(predicted) >= tolerance
                    crossed = abs(actual) >= tolerance
                    false_warnings += warned and not crossed
                    hits += warned and crossed
                    misses += crossed and not warned
                target[str(h)] = {"n":len(errors),"mae":mean(abs(x) for x in errors),
                    "rmse":sqrt(mean(x*x for x in errors)),"false_warnings":false_warnings,
                    "crossing_hits":hits,"crossing_misses":misses}
        metrics[method] = by_horizon
        selection[method] = select_horizon
    # Selection uses one-step backtests; multistep scores are reported, not used
    # to peek at future test observations. Require a material improvement over
    # the best simple baseline before claiming trend/smoothing value.
    base = min(("last", "mean"), key=lambda m: selection[m]["1"]["mae"])
    candidate = min(methods, key=lambda m: selection[m]["1"]["mae"])
    chosen = candidate if (candidate in ("last", "mean") or
                           selection[candidate]["1"]["mae"] < 0.95 * selection[base]["1"]["mae"]) else base
    predictions = tuple(_predict(values, chosen, h) for h in range(1, horizon_steps + 1))
    times = tuple((points[-1].at + timedelta(days=cadence*h)).isoformat() for h in range(1, horizon_steps + 1))
    crossing = next((i for i, value in enumerate(predictions, 1) if abs(value) >= tolerance), None)
    # Forecast warnings are advisory only. They never create maintenance tasks.
    return ForecastResult("available", n, chosen, horizon_steps, cadence,
                          predictions, times, tolerance, crossing, crossing is not None,
                          {"selection":selection,"test":metrics,"split_index":split}, None)
