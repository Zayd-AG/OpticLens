"""Opt-in PostgreSQL and FastAPI workflow transaction test."""

import os
import uuid
import json
import importlib
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import quote

import psycopg
from psycopg.conninfo import make_conninfo
import pytest
from fastapi.testclient import TestClient

from services.api.app import app

pytestmark = [pytest.mark.integration,
              pytest.mark.skipif(os.getenv("OPTITRACE_WORKFLOW_INTEGRATION") != "1",
                                 reason="requires local PostgreSQL and explicit opt-in")]


def _dsn():
    if os.getenv("OPTITRACE_WORKFLOW_DSN"):
        return os.environ["OPTITRACE_WORKFLOW_DSN"]
    values = {}
    for line in Path(".env").read_text().splitlines():
        if "=" in line and not line.lstrip().startswith("#"):
            key, value = line.split("=", 1)
            values[key] = value.strip().strip('"')
    return ("postgresql://" + quote(values["POSTGRES_USER"]) + ":" +
            quote(values["POSTGRES_PASSWORD"]) + "@127.0.0.1:5432/" +
            quote(values["POSTGRES_DB"]))


def test_workflow_is_scoped_versioned_idempotent_and_audited(monkeypatch):
    factory, instrument, operator, report = [uuid.uuid4() for _ in range(4)]
    metric = "p4_" + uuid.uuid4().hex[:12]
    now = datetime.now(timezone.utc)
    admin_dsn = _dsn()
    database = "p4test_" + uuid.uuid4().hex[:16]
    with psycopg.connect(admin_dsn, autocommit=True) as admin:
        admin.execute(f'CREATE DATABASE "{database}"')
    dsn = make_conninfo(admin_dsn, dbname=database)
    with psycopg.connect(dsn) as setup:
        for migration in sorted(Path("infra/postgres/migrations").glob("*.sql")):
            setup.execute(migration.read_text())
    with psycopg.connect(dsn) as conn:
        conn.execute("INSERT INTO factories(id,code,name) VALUES (%s,%s,%s)",
                     (factory, "P4" + uuid.uuid4().hex[:10], "Phase 4 test"))
        conn.execute("""INSERT INTO instruments
            (id,factory_id,serial,instrument_type,installed_at)
            VALUES (%s,%s,%s,'synthetic',%s)""", (instrument, factory, str(instrument), now))
        conn.execute("INSERT INTO operators(id,factory_id,operator_code) VALUES (%s,%s,%s)",
                     (operator, factory, str(operator)))
        conn.execute("""INSERT INTO metrics
            (code,canonical_unit,decimal_scale,min_value,max_value,direction)
            VALUES (%s,'percent',4,0,100,'target')""", (metric,))
        conn.execute("""INSERT INTO anomaly_reports
            (id,report_version,instrument_id,metric_code,window_start,window_end,
             classification,data_through,algorithm_version,config_hash,evidence_json,run_key)
            VALUES (%s,1,%s,%s,%s,%s,'inconclusive',%s,'phase4-fixture','fixed',
                    '{"evidence_ids":["fixture:1"]}'::jsonb,%s)""",
            (report, instrument, metric, now-timedelta(hours=1), now, now, str(report)))
        reference_id = uuid.uuid4()
        conn.execute("""INSERT INTO reference_artefacts
            (id,metric_code,nominal_value,uncertainty,valid_from,valid_to,certificate_ref)
            VALUES (%s,%s,94,0.04,%s,%s,'phase4-fixture')""",
            (reference_id, metric, now-timedelta(days=1), now+timedelta(days=2)))
        conn.execute("""INSERT INTO calibration_events
            (id,instrument_id,reference_id,performed_at,result,as_found,as_left,
             uncertainty,operator_id,certificate_ref,signed_off_at)
            VALUES (%s,%s,%s,%s,'pass',94,94,0.04,%s,'phase4-fixture',%s)""",
            (uuid.uuid4(), instrument, reference_id, now-timedelta(hours=2), operator, now))

    monkeypatch.setenv("OPTITRACE_POSTGRES_DSN", dsn)
    monkeypatch.setenv("OPTITRACE_API_TOKEN", "phase4-local-test")
    monkeypatch.setenv("OPTITRACE_API_ACTOR_ID", str(operator))
    monkeypatch.setenv("OPTITRACE_API_FACTORY_IDS", str(factory))
    monkeypatch.setenv("OPTITRACE_API_ROLES", "viewer,investigator,maintainer")
    client = TestClient(app)
    headers = {"Authorization": "Bearer phase4-local-test", "Idempotency-Key": str(uuid.uuid4())}
    inv_id = task_id = hypothesis_id = None
    try:
        created = client.post("/investigations", json={"anomaly_report_id": str(report)}, headers=headers)
        assert created.status_code == 201, created.text
        inv_id = created.json()["id"]
        retry = client.post("/investigations", json={"anomaly_report_id": str(report)}, headers=headers)
        assert retry.json() == created.json()
        conflict = client.post("/investigations", json={"anomaly_report_id": str(uuid.uuid4())}, headers=headers)
        assert conflict.status_code == 409
        assert client.get(f"/investigations/{inv_id}/deterministic-draft", headers=headers).json()[
            "hypotheses"][0]["cause_code"] == "insufficient_evidence"
        status = client.get(f"/instruments/{instrument}/certification", headers=headers)
        assert status.status_code == 200
        assert status.json()["status"] == "certified"
        assert status.json()["expiration_alert"] is True

        good = client.post(f"/investigations/{inv_id}/hypotheses",
                           json={"rank": 1, "cause_code": "insufficient_evidence",
                                 "supporting_evidence": ["fixture:1"]}, headers=headers)
        assert good.status_code == 201, good.text
        hypothesis_id = good.json()["id"]
        bad = client.post(f"/investigations/{inv_id}/hypotheses",
                          json={"rank": 2, "cause_code": "instrument_drift",
                                "supporting_evidence": ["fabricated"]}, headers=headers)
        assert bad.status_code == 422

        opened = client.patch(f"/investigations/{inv_id}",
                              json={"status": "open", "expected_version": 1}, headers=headers)
        assert opened.status_code == 200, opened.text
        assert opened.json()["version"] == 2
        stale = client.patch(f"/investigations/{inv_id}",
                             json={"status": "resolved", "expected_version": 1}, headers=headers)
        assert stale.status_code == 409

        task_headers = dict(headers, **{"Idempotency-Key": str(uuid.uuid4())})
        wrong = client.post("/maintenance-tasks", json={"investigation_id": inv_id,
            "instrument_id": str(uuid.uuid4()), "action_code": "check_calibration"}, headers=task_headers)
        assert wrong.status_code == 422
        task = client.post("/maintenance-tasks", json={"investigation_id": inv_id,
            "instrument_id": str(instrument), "action_code": "check_calibration"}, headers=task_headers)
        assert task.status_code == 201, task.text
        task_id = task.json()["id"]
        monkeypatch.setenv("OPTITRACE_API_ROLES", "viewer,investigator")
        unauthorized = client.patch(f"/maintenance-tasks/{task_id}",
             json={"status": "approved", "expected_version": 1}, headers=headers)
        assert unauthorized.status_code == 403
        monkeypatch.setenv("OPTITRACE_API_ROLES", "viewer,investigator,maintainer")
        approved = client.patch(f"/maintenance-tasks/{task_id}",
             json={"status": "approved", "expected_version": 1}, headers=headers)
        assert approved.status_code == 200, approved.text
        assert approved.json()["approved_by"] == str(operator)
        # A repeated approval request cannot create a second state change or
        # audit entry; the existing optimistic version makes it stale.
        repeated_approval = client.patch(f"/maintenance-tasks/{task_id}",
             json={"status": "approved", "expected_version": 1}, headers=headers)
        assert repeated_approval.status_code == 409

        available = client.post("/technician-availability", json={
            "operator_id": str(operator), "starts_at": (now+timedelta(hours=1)).isoformat(),
            "ends_at": (now+timedelta(hours=4)).isoformat()}, headers=headers)
        assert available.status_code == 201, available.text
        overlap = client.post("/technician-availability", json={
            "operator_id": str(operator), "starts_at": (now+timedelta(hours=2)).isoformat(),
            "ends_at": (now+timedelta(hours=3)).isoformat()}, headers=headers)
        assert overlap.status_code == 409
        schedule_body = {"assignee_id": str(operator),
            "scheduled_start_at": (now+timedelta(hours=2)).isoformat(),
            "scheduled_end_at": (now+timedelta(hours=3)).isoformat(), "expected_version": 2}
        scheduled = client.patch(f"/maintenance-tasks/{task_id}/schedule",
                                 json=schedule_body, headers=headers)
        assert scheduled.status_code == 200, scheduled.text
        assert scheduled.json()["version"] == 3
        assert client.patch(f"/maintenance-tasks/{task_id}/schedule",
            json=schedule_body, headers=headers).status_code == 409

        # Exercise the persisted report route for all three approaches on one
        # identical operational snapshot. The warehouse loader and providers
        # are mocked here; their boundaries are tested separately.
        from tests.test_agent import _snapshot as example_snapshot, _raw
        from services.agent.tools import Incident, Snapshot, ToolGateway
        from services.agent.providers import MockProvider, ModelReply, ToolCall
        from services.analysis.warehouse import AnalysisMeasurement
        source = example_snapshot()
        source_start = datetime.fromisoformat(source.incident.start)
        incident_start = now-timedelta(hours=2)
        shift = incident_start-source_start
        inc = Incident(str(report), str(factory), str(instrument), metric,
            incident_start.isoformat(), (now-timedelta(hours=1)).isoformat(),
            now.isoformat())
        rows = tuple(replace(r, factory_id=str(factory),
            instrument_id=str(instrument) if r.instrument_id == source.incident.instrument_id else r.instrument_id,
            metric_code=metric,
            device_time=(datetime.fromisoformat(r.device_time)+shift).isoformat())
            for r in source.rows)
        cert = dict(source.certificates[0], metric_code=metric,
            valid_from=(datetime.fromisoformat(source.certificates[0]["valid_from"])+shift).isoformat(),
            valid_to=(datetime.fromisoformat(source.certificates[0]["valid_to"])+shift).isoformat())
        synthetic = Snapshot(inc, dict(source.instrument, id=str(instrument)),
            source.calibrations, (cert,), (), rows, rows[-1].device_time)
        module = importlib.import_module("services.api.app")
        monkeypatch.setattr(module, "load_snapshot", lambda incident, allowed: synthetic)
        window = {"start": inc.start, "baseline_end": inc.baseline_end, "end": inc.end}
        recorded = client.post(f"/investigations/{inv_id}/agent-report",
            json=dict(window, method="deterministic_rule"), headers=headers)
        assert recorded.status_code == 201, recorded.text
        assert recorded.json()["report"]["method"] == "deterministic_rule"
        drift_id = ToolGateway(synthetic).call("statistical_drift", {})["evidence"][0]["id"]
        cert_id = ToolGateway(synthetic).call("calibration_certification", {})["evidence"][0]["id"]
        candidate = _raw(drift_id)
        candidate["ranked_hypotheses"][0]["supporting_evidence"].append(cert_id)
        for method, replies in (
            ("fixed_summary_llm", [ModelReply(json.dumps(candidate), (), 10, 10)]),
            ("tool_calling_llm", [ModelReply("", (ToolCall("x", "statistical_drift", {}),
                                              ToolCall("y", "calibration_certification", {})), 10, 5),
                                  ModelReply(json.dumps(candidate), (), 10, 10)]),
            ("hybrid", [ModelReply(json.dumps(candidate), (), 10, 10)]),
        ):
            if method in ("fixed_summary_llm", "tool_calling_llm"):
                denied = client.post(f"/investigations/{inv_id}/agent-report",
                    json=dict(window, method=method), headers=headers)
                assert denied.status_code == 422
                continue
            monkeypatch.setattr(module, "from_environment", lambda replies=replies: MockProvider(replies))
            recorded = client.post(f"/investigations/{inv_id}/agent-report",
                json=dict(window, method=method), headers=headers)
            assert recorded.status_code == 201, recorded.text
            assert recorded.json()["report"]["method"] == method
            if method == "hybrid":
                assert recorded.json()["report"]["hybrid_annotation_status"] == "accepted"
                assert recorded.json()["report"]["deterministic_cause_code"] == "instrument_drift"
        override = json.loads(json.dumps(candidate))
        override["ranked_hypotheses"][0]["cause_code"] = "no_signal"
        monkeypatch.setattr(module, "from_environment", lambda: MockProvider(
            [ModelReply(json.dumps(override), (), 10, 10)]))
        rejected = client.post(f"/investigations/{inv_id}/agent-report",
            json=dict(window, method="hybrid"), headers=headers)
        assert rejected.status_code == 201, rejected.text
        assert rejected.json()["report"]["method"] == "hybrid_explicit_deterministic_fallback"
        assert rejected.json()["report"]["model_override_attempt"] is True
        assert rejected.json()["report"]["ranked_hypotheses"][0]["cause_code"] == "instrument_drift"
        with psycopg.connect(dsn) as conn:
            assert conn.execute("SELECT count(*) FROM investigation_agent_runs WHERE investigation_id=%s",
                                (inv_id,)).fetchone()[0] == 3

        with psycopg.connect(dsn) as conn:
            count = conn.execute("""SELECT count(*) FROM audit_records
                WHERE entity_id=ANY(%s)""", ([uuid.UUID(inv_id), uuid.UUID(task_id),
                                               uuid.UUID(hypothesis_id)],)).fetchone()[0]
        assert count == 6
    finally:
        with psycopg.connect(admin_dsn, autocommit=True) as admin:
            admin.execute(f'DROP DATABASE "{database}" WITH (FORCE)')
