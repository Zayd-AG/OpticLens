"""Isolated API-to-worker-to-human-approval workflow from a scanned anomaly."""
from __future__ import annotations

import json
import os
import uuid

from fastapi.testclient import TestClient

from services.api.app import app
from services.api.jobs import claim, execute
from services.api.repository import Repository
from services.api.dashboard import _ch


def main() -> None:
    if os.getenv("OPTITRACE_PHASE7B_ISOLATED") != "1" or ":15432/phase7b" not in os.getenv("OPTITRACE_POSTGRES_DSN", ""):
        raise RuntimeError("isolated workflow only")
    db=Repository()
    with db._connect() as conn:
        row=conn.execute("""SELECT r.*,i.factory_id,o.id actor_id FROM anomaly_reports r
          JOIN instruments i ON i.id=r.instrument_id JOIN operators o ON o.factory_id=i.factory_id
          WHERE r.algorithm_version='spc_individuals_v1' ORDER BY r.created_at LIMIT 1""").fetchone()
    assert row,"scanner generated no operational anomaly"
    evidence=row["evidence_json"]
    assert evidence["baseline_n"]==40 and evidence["current_n"]==8
    assert evidence["limit_kind"]=="statistical_control"
    cited=evidence["evidence_ids"]
    assert len(cited)==8 and len(set(cited))==8
    actual=_ch("""SELECT count() n FROM optitrace.canonical_analysis_v3
      WHERE measurement_id IN ({ids:Array(UUID)})""",{"ids":cited})[0]["n"]
    assert actual==8,actual
    os.environ.update(OPTITRACE_API_TOKEN="phase7b-isolated-token",
        OPTITRACE_API_ACTOR_ID=str(row["actor_id"]),OPTITRACE_API_FACTORY_IDS=str(row["factory_id"]),
        OPTITRACE_API_ROLES="viewer,investigator,maintainer")
    client=TestClient(app)
    headers={"Authorization":"Bearer phase7b-isolated-token","Idempotency-Key":str(uuid.uuid4())}
    report=client.get(f"/anomalies/{row['id']}",headers=headers)
    assert report.status_code==200,report.text
    investigation=client.post("/investigations",json={"anomaly_report_id":str(row["id"])},headers=headers)
    assert investigation.status_code==201,investigation.text
    investigation_id=investigation.json()["id"]
    window={"start":row["window_start"].isoformat(),
            "baseline_end":row["evidence_json"]["baseline_end"],
            "end":row["window_end"].isoformat(),"method":"deterministic_rule"}
    job=client.post(f"/investigations/{investigation_id}/jobs",json=window,
                    headers={**headers,"Idempotency-Key":str(uuid.uuid4())})
    assert job.status_code==202,job.text
    owner=uuid.uuid4()
    claimed=claim(db,owner)
    assert claimed and str(claimed["id"])==job.json()["id"]
    execute(db,claimed,owner)
    state=client.get(f"/investigation-jobs/{job.json()['id']}",headers=headers)
    assert state.json()["status"]=="succeeded",state.text
    reports=client.get(f"/dashboard/investigations/{investigation_id}/reports",headers=headers)
    assert reports.status_code==200 and reports.json()["items"],reports.text
    result=reports.json()["items"][0]["report_json"]
    assert result["ranked_hypotheses"][0]["supporting_evidence"]
    opened=client.patch(f"/investigations/{investigation_id}",json={"status":"open","expected_version":1},headers=headers)
    assert opened.status_code==200,opened.text
    action={"investigation_id":investigation_id,"instrument_id":str(row["instrument_id"]),
            "action_code":"verify_calibration"}
    first=client.post("/maintenance-tasks",json=action,
                      headers={**headers,"Idempotency-Key":str(uuid.uuid4())})
    second=client.post("/maintenance-tasks",json=action,
                       headers={**headers,"Idempotency-Key":str(uuid.uuid4())})
    assert first.status_code==201 and second.status_code==201,(first.text,second.text)
    assert first.json()["id"]==second.json()["id"]
    task=first.json()
    os.environ["OPTITRACE_API_ROLES"]="viewer,investigator"
    denied=client.patch(f"/maintenance-tasks/{task['id']}",
        json={"status":"approved","expected_version":task["version"]},headers=headers)
    assert denied.status_code==403,denied.text
    os.environ["OPTITRACE_API_ROLES"]="viewer,investigator,maintainer"
    approved=client.patch(f"/maintenance-tasks/{task['id']}",
        json={"status":"approved","expected_version":task["version"]},headers=headers)
    assert approved.status_code==200,approved.text
    repeated=client.patch(f"/maintenance-tasks/{task['id']}",
        json={"status":"approved","expected_version":task["version"]},headers=headers)
    assert repeated.status_code==409,repeated.text
    print(json.dumps({"report_algorithm":row["algorithm_version"],
        "job_status":state.json()["status"],"investigation_method":result["method"],
        "evidence_refs":len(result["ranked_hypotheses"][0]["supporting_evidence"]),
        "scanner_cited_canonical_measurements":actual,
        "duplicate_open_task_count":1,"unauthorized_approval_status":denied.status_code,
        "approved_by_human":approved.json()["approved_by"] is not None,
        "repeat_approval_status":repeated.status_code}))


if __name__=="__main__":
    main()
