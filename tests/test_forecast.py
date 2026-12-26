from datetime import datetime, timedelta, timezone

from services.analysis.forecast import ReferencePoint, forecast


def points(values):
    start = datetime(2025, 1, 1, tzinfo=timezone.utc)
    return [ReferencePoint(start + timedelta(days=i), float(v)) for i, v in enumerate(values)]


def test_rolling_forecast_starts_after_origin_and_reports_baselines():
    result = forecast(points([i * 0.1 for i in range(25)]), 3.0)
    assert result.status == "available"
    assert result.selected_method == "linear"
    assert abs(result.predictions[0] - 2.5) < 1e-10
    assert set(result.backtest["test"]) == {"last", "mean", "linear", "smooth"}
    assert result.backtest["test"]["linear"]["1"]["mae"] < result.backtest["test"]["last"]["1"]["mae"]


def test_abstains_for_sparse_or_irregular_reference_history():
    assert forecast(points([0] * 8), 1).status == "insufficient_history"
    samples = points([0] * 25)
    samples[-1] = ReferencePoint(samples[-1].at + timedelta(days=20), 0)
    assert forecast(samples, 1).status == "irregular_cadence"


def test_simple_baseline_can_win():
    result = forecast(points([0.2] * 25), 1.0)
    assert result.selected_method in {"last", "mean"}
    assert not result.warning


def test_abrupt_shift_abstains():
    result = forecast(points([0.01 * (i % 3) for i in range(20)] + [0.8]*20), 1.0)
    assert result.status == "abrupt_change"


def test_observed_breach_is_not_labeled_as_forecast_warning():
    result = forecast(points([0.02*i for i in range(30)]),0.5)
    assert result.status == 'observed_tolerance_breach'
    assert not result.warning and result.crossing_step is None
