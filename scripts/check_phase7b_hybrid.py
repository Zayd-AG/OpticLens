"""One isolated local-model investigation via durable operational worker path."""
from __future__ import annotations

import json
import os
import time
import uuid

import services.api.app
from services.api.jobs import claim, execute
from services.api.repository import Repository


def main() -> None:
    if os.getenv("OPTITRACE_PHASE7B_ISOLATED") != "1" or ":15432/phase7b" not in os.getenv("OPTITRACE_POSTGRES_DSN",""):
        raise RuntimeError("isolated hybrid check only")
    db=Repository()
    with db._connect() as conn:
        cur=conn.cursor()
        report=cur.execute("""SELECT * FROM anomaly_reports WHERE
            algorithm_version='spc_individuals_v1' ORDER BY created_at LIMIT 1""").fetchone()
        assert report
        investigation,job=uuid.uuid4(),uuid.uuid4()
        cur.execute("INSERT INTO investigations(id,anomaly_report_id) VALUES (%s,%s)",
                    (investigation,report["id"]))
        cur.execute("""INSERT INTO investigation_jobs(id,investigation_id,method,start_at,
            baseline_end_at,end_at) VALUES (%s,%s,'hybrid',%s,%s,%s)""",
            (job,investigation,report["window_start"],report["evidence_json"]["baseline_end"],
             report["window_end"]))
    owner=uuid.uuid4()
    started=time.perf_counter()
    claimed=claim(db,owner)
    assert claimed and claimed["id"]==job
    execute(db,claimed,owner)
    latency=time.perf_counter()-started
    with db._connect() as conn:
        result=conn.execute("""SELECT j.status,j.error_code,r.report_json,r.input_tokens,
            r.output_tokens,r.provider FROM investigation_jobs j LEFT JOIN
            investigation_agent_runs r ON r.id=j.result_run_id WHERE j.id=%s""",(job,)).fetchone()
    assert result["status"]=="succeeded",result
    payload=result["report_json"]
    assert payload["ranked_hypotheses"][0]["cause_code"]==payload["deterministic_cause_code"]
    print(json.dumps({"status":result["status"],"provider":result["provider"],
        "annotation_status":payload.get("hybrid_annotation_status"),
        "deterministic_cause":payload["deterministic_cause_code"],
        "persisted_cause":payload["ranked_hypotheses"][0]["cause_code"],
        "input_tokens":result["input_tokens"],"output_tokens":result["output_tokens"],
        "enqueue_to_durable_seconds":round(latency,3)}))


if __name__=="__main__":
    main()
