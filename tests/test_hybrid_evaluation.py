from dataclasses import asdict

from services.agent.evaluate_hybrid import SPLITS, _cases, _quality
from services.agent.investigate import deterministic


def test_fresh_hybrid_split_is_disjoint_and_complete():
    assert set(SPLITS["development"]).isdisjoint(SPLITS["final"])
    assert set(SPLITS["final"]).isdisjoint({8101, 8207, 8309})
    cases = list(_cases("final"))
    assert len(cases) == 162
    assert len({case_id for _, case_id, _, _ in cases}) == 162


def test_quality_scorer_counts_locked_classification_and_recommendations():
    _, case_id, truth, snapshot = next(_cases("development"))
    baseline = deterministic(snapshot)
    row = {"case_index": 0, "case_id": case_id, "truth": truth,
           "prediction": baseline.ranked_hypotheses[0]["cause_code"],
           "status": "completed", "report": asdict(baseline),
           "deterministic_report": asdict(baseline), "latency_ms": 1.0,
           "tool_call_count": 10, "input_tokens": 0, "output_tokens": 0,
           "peak_gpu_memory_mib": None, "model_calls": 0, "explanation": []}
    a = dict(row, method="deterministic_report")
    b = dict(row, method="hybrid_report", status="output_rejected", model_calls=1)
    result = _quality([a, b])
    assert result["deterministic_report"]["accuracy"] == result["hybrid_report"]["accuracy"]
    assert result["hybrid_report"]["unsupported_annotation_count"] == 1
    assert result["hybrid_report"]["annotation_acceptance_rate"] == 0
