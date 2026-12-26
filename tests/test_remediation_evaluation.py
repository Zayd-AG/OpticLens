from services.analysis.evaluate_remediation import SPLITS, _observations, evaluate
from services.analysis.improved import investigate_v2
from services.analysis.diagnose import diagnose


def test_splits_are_disjoint_and_tuning_reproducible():
    assert len(set(SPLITS["development"] + SPLITS["tuning"] + SPLITS["final"])) == 9
    first = evaluate("development")
    assert first == evaluate("development")
    assert all(item["cases"] == 2187 for item in first["variants"].values())


def test_missing_reference_yields_candidate_not_attribution():
    _, evidence, _ = _observations(3101, 0, 2, .45, 1, "instrument_drift")
    no_ref = investigate_v2(evidence, with_reference=False)
    assert no_ref.cause == "insufficient_evidence"
    assert no_ref.anomaly_detected


def test_prior_drift_diagnostics_separate_screening_and_attribution():
    result = diagnose()
    assert result["failures"] == 38
    assert result["by_category"]["no_anomaly_signal"] == 1
    assert result["by_category"]["ewma_and_peer_candidates_without_confirmation"] == 16
    assert result["by_category"]["raw_variance_trend_confounding"] == 5

