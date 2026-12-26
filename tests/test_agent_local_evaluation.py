"""Local evaluation failure accounting without requiring a running model."""

from urllib.error import URLError

import pytest

from services.agent.evaluate import _snapshot
from services.agent.evaluate_local import _one, _score
from services.agent.providers import ModelConfig, OllamaProvider, from_environment
from services.analysis.warehouse_fixture import make_case


@pytest.mark.parametrize("failure", [URLError("local service unavailable"),
                                      TimeoutError("local inference timed out")])
def test_provider_outage_is_recorded_and_scores_as_an_abstention(monkeypatch, failure):
    snapshot = _snapshot("outage-test", make_case(6101, 3, 2, 0.25, 1,
                                                  "instrument_drift"))

    def outage(*_):
        raise failure

    monkeypatch.setattr("services.agent.evaluate_local.http_transport", outage)
    provider = OllamaProvider(ModelConfig("ollama", "qwen3:14b",
        "http://127.0.0.1:11434/api/chat"))
    result = _one(snapshot, "fixed_summary_llm", provider)
    assert result["status"] == "provider_or_infrastructure_failure"
    assert result["prediction"] == "insufficient_evidence"
    assert result["provider_calls"][0]["status"] == "error"
    row = {"case_id": "outage-test", "case_index": 0,
           "truth": "instrument_drift", "method": "fixed_summary_llm", **result}
    score = _score([row], 1)["fixed_summary_llm"]
    assert score["completion_rate"] == 0
    assert score["abstention_rate"] == 1
    assert score["failure_counts"]["provider_or_infrastructure_failure"] == 1


def test_frozen_case_iterator_has_162_distinct_cases():
    from services.agent.evaluate_local import _case_iterator

    cases = list(_case_iterator("final"))
    assert len(cases) == 162
    assert len({row[1] for row in cases}) == 162
    assert {row[2] for row in cases} == {
        "instrument_drift", "instrument_bias", "measurement_noise",
        "manufacturing_batch", "environmental_effect", "operator_bias",
        "combined_faults", "no_signal", "insufficient_evidence"}


def test_ollama_endpoint_must_remain_local(monkeypatch):
    monkeypatch.setenv("OPTITRACE_MODEL_PROVIDER", "ollama")
    monkeypatch.setenv("OPTITRACE_MODEL_ENDPOINT", "http://0.0.0.0:11434/api/chat")
    with pytest.raises(ValueError, match="must be local"):
        from_environment()
    monkeypatch.setenv("OPTITRACE_MODEL_ENDPOINT", "http://host.docker.internal:11434/api/chat")
    assert from_environment().config.endpoint == "http://host.docker.internal:11434/api/chat"
