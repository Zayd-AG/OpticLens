import json
from urllib.error import URLError

from services.agent.evaluate import _snapshot
from services.agent.hybrid import run_hybrid
from services.agent.investigate import deterministic
from services.agent.providers import MockProvider, ModelReply
from services.analysis.warehouse_fixture import make_case


def _case(cause="defective_batch"):
    return _snapshot("hybrid-test-" + cause,
        make_case(6101, 3, 2, 0.45, 1, cause))


def _answer(snapshot, *, cause=None, extra=None):
    baseline = deterministic(snapshot)
    hypothesis = dict(baseline.ranked_hypotheses[0])
    hypothesis.pop("application_added_evidence", None)
    if cause:
        hypothesis["cause_code"] = cause
    if extra:
        hypothesis["supporting_evidence"] = [*hypothesis["supporting_evidence"], extra]
    return {"ranked_hypotheses": [hypothesis],
            "missing_information": [],
            "recommended_verification_tests": ["inspect_batch_samples"],
            "proposed_maintenance_actions": []}


def test_hybrid_keeps_deterministic_cause_and_adds_grounded_annotation():
    snapshot = _case()
    baseline = deterministic(snapshot)
    batch = next(item for item in baseline.evidence_catalog
                 if item["fact_code"] == "batch_shift")
    provider = MockProvider([ModelReply(json.dumps(_answer(snapshot, extra=batch["id"])),
                                        (), 120, 40, "mock")])
    result = run_hybrid(snapshot, provider)
    assert result.annotation_status == "accepted"
    assert result.report.ranked_hypotheses == baseline.ranked_hypotheses
    assert result.report.recommended_verification_tests == ("inspect_batch_samples",)
    assert any(note["fact_code"] == "batch_shift" for note in result.explanation)
    assert result.report.tool_call_count == baseline.tool_call_count == 10
    assert provider.requests[0][1] == []
    sent = json.dumps(provider.requests[0][0])
    assert not any(hidden in sent for hidden in
                   ("ground_truth", "latent_quality", "fault_magnitude", "seed"))


def test_hybrid_rejects_override_and_preserves_abstention():
    snapshot = _case("insufficient_evidence")
    baseline = deterministic(snapshot)
    assert baseline.ranked_hypotheses[0]["cause_code"] == "insufficient_evidence"
    provider = MockProvider([ModelReply(json.dumps(_answer(snapshot, cause="instrument_drift")),
                                        (), 100, 30)])
    result = run_hybrid(snapshot, provider)
    assert result.annotation_status == "output_rejected"
    assert result.model_override_attempt
    assert result.report.ranked_hypotheses == baseline.ranked_hypotheses
    assert result.report.method == "hybrid_explicit_deterministic_fallback"


def test_hybrid_rejects_fabricated_evidence_and_actions():
    snapshot = _case()
    raw = _answer(snapshot, extra="fabricated-id")
    raw["proposed_maintenance_actions"] = [{"action_code": "execute_maintenance",
                                            "evidence_refs": ["fabricated-id"]}]
    result = run_hybrid(snapshot, MockProvider([ModelReply(json.dumps(raw))]))
    assert result.annotation_status == "output_rejected"
    assert not result.report.proposed_maintenance_actions


def test_hybrid_provider_outage_is_explicit_fallback():
    snapshot = _case()

    class Outage:
        config = MockProvider([]).config

        @staticmethod
        def complete(*_):
            raise URLError("unavailable")

    result = run_hybrid(snapshot, Outage())
    assert result.annotation_status == "provider_failure"
    assert result.report.ranked_hypotheses == deterministic(snapshot).ranked_hypotheses


def test_hybrid_rejects_unrelated_checks_and_false_missing_record():
    snapshot = _case("normal_control")
    raw = _answer(snapshot)
    raw["missing_information"] = ["certification_record"]
    result = run_hybrid(snapshot, MockProvider([ModelReply(json.dumps(raw))]))
    assert result.annotation_status == "output_rejected"
    assert result.report.ranked_hypotheses == deterministic(snapshot).ranked_hypotheses
