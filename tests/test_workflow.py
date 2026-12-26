import uuid

import pytest

from services.api.workflow import InvalidTransition, deterministic_draft, transition, validate_evidence


def test_investigation_and_task_transitions():
    transition("investigation", "draft", "open")
    transition("investigation", "open", "resolved")
    transition("task", "proposed", "approved")
    transition("task", "approved", "in_progress")
    with pytest.raises(InvalidTransition):
        transition("task", "proposed", "completed")
    with pytest.raises(InvalidTransition):
        transition("investigation", "closed", "open")


def test_evidence_validation_rejects_unregistered_references():
    validate_evidence(["measurement:1"], {"measurement:1"})
    with pytest.raises(ValueError):
        validate_evidence(["fabricated"], {"measurement:1"})


def test_deterministic_draft_abstains_and_only_cites_given_ids():
    report = {"id": uuid.uuid4(), "classification": "inconclusive",
              "evidence_json": {"evidence_ids": ["sample:1"]}}
    draft = deterministic_draft(report)
    assert draft["hypotheses"][0]["cause_code"] == "insufficient_evidence"
    assert draft["hypotheses"][0]["supporting_evidence"] == ["sample:1"]


def test_local_api_requires_configured_token(monkeypatch):
    from fastapi.testclient import TestClient
    from services.api.app import app
    monkeypatch.delenv("OPTITRACE_API_TOKEN", raising=False)
    response = TestClient(app).get(f"/investigations/{uuid.uuid4()}")
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "unavailable"
