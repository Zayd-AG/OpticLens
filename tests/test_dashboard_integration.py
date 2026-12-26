"""Opt-in live workflow using the synthetic Phase 5 seed and local databases."""
from __future__ import annotations

import json
import os
import uuid
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient


pytestmark=pytest.mark.integration


@pytest.mark.skipif(os.getenv("OPTITRACE_PHASE5_INTEGRATION")!="1",reason="set OPTITRACE_PHASE5_INTEGRATION=1")
def test_live_dashboard_and_investigation(monkeypatch):
    from scripts.seed_dashboard import env
    env()
    cases=json.loads((Path(__file__).parents[1]/"data/phase3/warehouse_acceptance/cases.json").read_text())
    case=next(c for c in reversed(cases) if c["factory_id"]=="F901")
    monkeypatch.setenv("OPTITRACE_API_TOKEN","phase5-test-token")
    monkeypatch.setenv("OPTITRACE_API_ACTOR_ID",case["primary_operator"])
    monkeypatch.setenv("OPTITRACE_API_ROLES","viewer,investigator,maintainer")
    from services.api.app import app
    from services.api.jobs import Repository,claim,execute
    client=TestClient(app)
    auth={"Authorization":"Bearer phase5-test-token"}
    factories=client.get("/dashboard/factories",headers=auth)
    assert factories.status_code==200 and len(factories.json()["items"])>=3
    inventory=client.get("/dashboard/instruments?limit=100",headers=auth)
    assert inventory.status_code==200 and inventory.json()["items"]
    anomaly=client.get("/anomalies/"+str(uuid.uuid5(uuid.NAMESPACE_URL,"dashboard-review:"+case["case_id"])),headers=auth)
    assert anomaly.status_code==200
    report=anomaly.json()
    stats=client.get(f"/dashboard/instruments/{case['suspect_id']}/statistics?metric_code=optical_transmission&start=2025-01-01T00:00:00Z&end=2025-12-28T00:00:00Z",headers=auth)
    assert stats.status_code==200 and stats.json()["n"]>40
    assert stats.json()["control"]["baseline_n"]==24
    assert len(stats.json()["ewma"])>=8
    idempotency=str(uuid.uuid4())
    created=client.post("/investigations",json={"anomaly_report_id":report["id"]},headers={**auth,"Idempotency-Key":idempotency})
    assert created.status_code==201
    assert client.post("/investigations",json={"anomaly_report_id":report["id"]},headers={**auth,"Idempotency-Key":idempotency}).json()["id"]==created.json()["id"]
    inv=created.json()
    opened=client.patch(f"/investigations/{inv['id']}",json={"status":"open","expected_version":1},headers=auth)
    assert opened.status_code==200
    base=datetime.fromisoformat(case["start_time"].replace("Z","+00:00"))
    body={"start":case["start_time"],"baseline_end":(base+timedelta(days=1)).isoformat(),
          "end":(base+timedelta(days=3)).isoformat(),"method":"deterministic_rule"}
    key=str(uuid.uuid4())
    queued=client.post(f"/investigations/{inv['id']}/jobs",json=body,headers={**auth,"Idempotency-Key":key})
    assert queued.status_code==202,queued.text
    assert client.post(f"/investigations/{inv['id']}/jobs",json=body,headers={**auth,"Idempotency-Key":key}).json()["id"]==queued.json()["id"]
    db=Repository()
    owner=uuid.uuid4()
    job=None
    for _ in range(10):
        candidate=claim(db,owner)
        if candidate is None:
            break
        execute(db,candidate,owner)
        if str(candidate["id"])==queued.json()["id"]:
            job=candidate
            break
    assert job is not None
    status=client.get(f"/investigation-jobs/{job['id']}",headers=auth)
    assert status.status_code==200 and status.json()["status"]=="succeeded",status.text
    runs=client.get(f"/dashboard/investigations/{inv['id']}/reports",headers=auth)
    assert runs.status_code==200 and len(runs.json()["items"])==1
    evidence=runs.json()["items"][0]["report_json"]["evidence_catalog"]
    assert evidence and all(x["id"] for x in evidence)
    task_key=str(uuid.uuid4())
    task=client.post("/maintenance-tasks",json={"investigation_id":inv["id"],"instrument_id":case["suspect_id"],"action_code":"collect_reference_readings"},headers={**auth,"Idempotency-Key":task_key})
    assert task.status_code==201,task.text
    monkeypatch.setenv("OPTITRACE_API_ROLES","viewer")
    denied=client.patch(f"/maintenance-tasks/{task.json()['id']}",json={"status":"approved","expected_version":1},headers=auth)
    assert denied.status_code==403
    monkeypatch.setenv("OPTITRACE_API_ROLES","viewer,investigator,maintainer")
    approved=client.patch(f"/maintenance-tasks/{task.json()['id']}",json={"status":"approved","expected_version":1},headers=auth)
    assert approved.status_code==200,approved.text
    repeated=client.patch(f"/maintenance-tasks/{task.json()['id']}",json={"status":"approved","expected_version":1},headers=auth)
    assert repeated.status_code==409
