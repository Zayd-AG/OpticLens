"""Exercise scheduled screening, durable investigation and approval on the release demo."""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
import uuid
from pathlib import Path

import psycopg
from psycopg.rows import dict_row
from fastapi.testclient import TestClient

from scripts.release_demo import FACTORY, _assert_isolated, _uid


def _wait(db_dsn: str, query: str, args: tuple, seconds: int = 90) -> dict:
    until = time.monotonic() + seconds
    while time.monotonic() < until:
        with psycopg.connect(db_dsn, connect_timeout=5, row_factory=dict_row) as conn:
            row = conn.execute(query, args).fetchone()
        if row:
            return row
        time.sleep(1)
    raise TimeoutError("release demo workflow did not reach the required state")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    _assert_isolated()
    output = args.output_dir.resolve()
    prior = json.loads((output / "demo_result.json").read_text(encoding="utf-8"))
    if prior["status"] != "ingested" or prior["factory"] != FACTORY:
        raise RuntimeError("release demo ingestion result required")
    dsn = os.environ["OPTITRACE_POSTGRES_DSN"]
    actor, maintainer, factory = (_uid(x) for x in ("operator", "maintainer", "factory"))
    os.environ.update(OPTITRACE_API_TOKEN="release-demo-local-token",
                      OPTITRACE_API_ACTOR_ID=str(actor),
                      OPTITRACE_API_FACTORY_IDS=str(factory),
                      OPTITRACE_API_ROLES="viewer,investigator,maintainer",
                      OPTITRACE_MODEL_PROVIDER="ollama",
                      OPTITRACE_MODEL_ENDPOINT="http://127.0.0.1:11434/api/chat",
                      OPTITRACE_MODEL_TIMEOUT_SECONDS="3",
                      OPTITRACE_JOB_POLL_SECONDS="1")
    log = (output / "worker.log").open("w", encoding="utf-8")
    worker = subprocess.Popen([sys.executable, "-m", "scripts.serve_worker"],
                              stdout=log, stderr=subprocess.STDOUT,
                              cwd=Path(__file__).resolve().parents[1], env=os.environ.copy())
    try:
        report = _wait(dsn, """SELECT r.id,r.window_start,r.window_end,r.evidence_json,
          r.algorithm_version,r.classification FROM anomaly_reports r
          WHERE r.instrument_id=%s AND r.algorithm_version='spc_individuals_v1'
          ORDER BY r.created_at DESC LIMIT 1""", (uuid.UUID(prior["instrument_id"]),))
        scan = _wait(dsn, "SELECT outcome,candidate_cohorts,created FROM anomaly_scan_status WHERE id=1", ())
        assert scan["outcome"] in ("completed", "completed_with_skips"), scan
        assert report["classification"] == "inconclusive", report
        assert report["evidence_json"]["baseline_n"] == 40
        assert len(report["evidence_json"]["evidence_ids"]) == 8

        from services.api.app import app
        client = TestClient(app)
        headers = {"Authorization": "Bearer release-demo-local-token"}
        created = client.post("/investigations", json={"anomaly_report_id": str(report["id"])},
                              headers={**headers, "Idempotency-Key": str(uuid.uuid4())})
        assert created.status_code == 201, created.text
        investigation_id = created.json()["id"]
        request = {"start": report["window_start"].isoformat(),
                   "baseline_end": report["evidence_json"]["baseline_end"],
                   "end": report["window_end"].isoformat(), "method": "deterministic_rule"}
        job = client.post(f"/investigations/{investigation_id}/jobs", json=request,
                          headers={**headers, "Idempotency-Key": str(uuid.uuid4())})
        assert job.status_code == 202, job.text
        _wait(dsn, "SELECT id FROM investigation_jobs WHERE id=%s AND status='succeeded'",
              (uuid.UUID(job.json()["id"]),), seconds=120)
        saved = client.get(f"/dashboard/investigations/{investigation_id}/reports", headers=headers)
        assert saved.status_code == 200 and saved.json()["items"], saved.text
        investigation_report = saved.json()["items"][0]["report_json"]
        hypothesis = investigation_report["ranked_hypotheses"][0]
        assert hypothesis["supporting_evidence"], investigation_report

        # The unavailable local endpoint must produce a labeled deterministic fallback.
        fallback_request = {**request, "method": "hybrid"}
        fallback_job = client.post(f"/investigations/{investigation_id}/jobs",
                                   json=fallback_request,
                                   headers={**headers, "Idempotency-Key": str(uuid.uuid4())})
        assert fallback_job.status_code == 202, fallback_job.text
        _wait(dsn, "SELECT id FROM investigation_jobs WHERE id=%s AND status='succeeded'",
              (uuid.UUID(fallback_job.json()["id"]),), seconds=120)
        all_reports = client.get(f"/dashboard/investigations/{investigation_id}/reports",
                                 headers=headers)
        assert all_reports.status_code == 200, all_reports.text
        fallback = next(item["report_json"] for item in all_reports.json()["items"]
                        if item["report_json"]["method"] == "hybrid_explicit_deterministic_fallback")
        assert fallback["ranked_hypotheses"][0]["cause_code"] == hypothesis["cause_code"]

        opened = client.patch(f"/investigations/{investigation_id}",
                              json={"status": "open", "expected_version": 1}, headers=headers)
        assert opened.status_code == 200, opened.text
        action = {"investigation_id": investigation_id,
                  "instrument_id": prior["instrument_id"],
                  "action_code": "verify_calibration"}
        first = client.post("/maintenance-tasks", json=action,
                            headers={**headers, "Idempotency-Key": str(uuid.uuid4())})
        repeat = client.post("/maintenance-tasks", json=action,
                             headers={**headers, "Idempotency-Key": str(uuid.uuid4())})
        assert first.status_code == repeat.status_code == 201
        assert first.json()["id"] == repeat.json()["id"]
        task = first.json()
        os.environ["OPTITRACE_API_ACTOR_ID"] = str(maintainer)
        os.environ["OPTITRACE_API_ROLES"] = "viewer,investigator"
        denied = client.patch(f"/maintenance-tasks/{task['id']}",
                              json={"status": "approved", "expected_version": task["version"]},
                              headers=headers)
        assert denied.status_code == 403, denied.text
        os.environ["OPTITRACE_API_ROLES"] = "viewer,investigator,maintainer"
        approved = client.patch(f"/maintenance-tasks/{task['id']}",
                                json={"status": "approved", "expected_version": task["version"]},
                                headers=headers)
        assert approved.status_code == 200 and approved.json()["approved_by"], approved.text
        duplicate = client.patch(f"/maintenance-tasks/{task['id']}",
                                 json={"status": "approved", "expected_version": task["version"]},
                                 headers=headers)
        assert duplicate.status_code == 409, duplicate.text
        result = {"synthetic": True, "scheduled_scan_outcome": scan["outcome"],
                  "scheduled_scan_candidates": scan["candidate_cohorts"],
                  "scheduled_scan_created": scan["created"],
                  "report_algorithm": report["algorithm_version"],
                  "scanner_evidence_ids": len(report["evidence_json"]["evidence_ids"]),
                  "investigation_id": investigation_id, "job_status": "succeeded",
                  "report_method": investigation_report["method"],
                  "root_cause": hypothesis["cause_code"],
                  "supporting_evidence": len(hypothesis["supporting_evidence"]),
                  "unavailable_model_result": fallback["method"],
                  "proposal_ids_identical": True,
                  "unauthorized_approval_status": denied.status_code,
                  "human_approval_status": approved.status_code,
                  "repeat_approval_status": duplicate.status_code}
        (output / "workflow_result.json").write_text(json.dumps(result, indent=2)+"\n",
                                                      encoding="utf-8")
        print(json.dumps(result))
    finally:
        worker.terminate()
        try:
            worker.wait(timeout=10)
        except subprocess.TimeoutExpired:
            worker.kill()
            worker.wait(timeout=5)
        log.close()


if __name__ == "__main__":
    main()
