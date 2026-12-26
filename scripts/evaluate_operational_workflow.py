"""Fresh Phase 7B evaluation through real warehouse, PostgreSQL queue and worker.

Run only against the isolated Phase 7B stack. Truth is never inserted into either
database. Results append per case so interrupted runs remain inspectable.
"""
from __future__ import annotations

import hashlib
import json
import os
import uuid
from datetime import datetime, timezone
from pathlib import Path
from urllib.request import Request, urlopen

from psycopg.types.json import Jsonb

from services.agent.evaluate import LABEL_MAP, _snapshot
from services.analysis.baseline import CAUSES
from services.analysis.warehouse_fixture import make_case
import services.api.app  # Register routers before importing a router module directly.
from services.api.jobs import claim, execute
from services.api.repository import Repository

SEEDS = (9203, 9301, 9409)
MAGNITUDES = (0.12, 0.25, 0.45)
FREQUENCIES = (1, 4)
OUT = Path("data/phase7b/operational_workflow_fresh.jsonl")


def _guard() -> None:
    if os.getenv("OPTITRACE_PHASE7B_ISOLATED") != "1":
        raise RuntimeError("explicit isolated evaluation opt-in required")
    dsn = os.getenv("OPTITRACE_POSTGRES_DSN", "")
    url = os.getenv("OPTITRACE_CLICKHOUSE_URL", "")
    if "127.0.0.1:15432/phase7b" not in dsn or "127.0.0.1:18123" not in url:
        raise RuntimeError("Phase 7B evaluation requires isolated database and warehouse")


def _id(case: str, suffix: str) -> uuid.UUID:
    return uuid.uuid5(uuid.NAMESPACE_URL, "phase7b:" + case + ":" + suffix)


def _insert_warehouse(snapshot, factory_code: str, case_id: str) -> None:
    values = []
    for offset, row in enumerate(snapshot.rows):
        digest = hashlib.sha256(row.measurement_id.encode()).hexdigest()
        stamp = datetime.fromisoformat(row.device_time).astimezone(timezone.utc)
        values.append({"attempt_id": f"phase7b-{case_id}-{offset}",
            "measurement_id": row.measurement_id, "payload_hash": digest,
            "normalized_hash": digest, "raw_payload": "{}",
            "kafka_topic": "phase7b.evaluation", "kafka_partition": 0,
            "kafka_offset": offset, "schema_version": 1, "validation_version": 1,
            "validation_status": "valid", "factory_id": factory_code,
            "instrument_id": row.instrument_id, "metric_code": row.metric_code,
            "device_time": stamp.strftime("%Y-%m-%d %H:%M:%S.%f"),
            "value_normalized": str(row.value), "canonical_unit": row.unit,
            "reference_id": row.reference_id, "product_id": row.product_id,
            "lot_id": row.lot_id, "operator_id": row.operator_id,
            "ambient_temp_c": row.ambient_temp_c})
    cols = list(values[0])
    query = ("INSERT INTO optitrace.measurement_attempts (" + ",".join(cols) +
             ") FORMAT JSONEachRow\n")
    body = query + "\n".join(json.dumps({key: value[key] for key in cols}) for value in values)
    req = Request(os.environ["OPTITRACE_CLICKHOUSE_URL"], data=body.encode(),
        headers={"X-ClickHouse-User": os.environ["CLICKHOUSE_USER"],
                 "X-ClickHouse-Key": os.environ["CLICKHOUSE_PASSWORD"]})
    with urlopen(req, timeout=120) as response:
        response.read()


def _prepare(db: Repository, snapshot, case_id: str, factory_code: str) -> uuid.UUID:
    incident = snapshot.incident
    report_id = uuid.UUID(incident.report_id)
    factory_id = uuid.UUID(incident.factory_id)
    instrument_id = uuid.UUID(incident.instrument_id)
    reference = snapshot.certificates[0]
    calibration = snapshot.calibrations[0]
    with db._connect() as conn:
        cur = conn.cursor()
        cur.execute("""INSERT INTO metrics(code,canonical_unit,decimal_scale,min_value,max_value,direction)
            VALUES (%s,'percent',4,0,100,'target') ON CONFLICT DO NOTHING""",(incident.metric_code,))
        cur.execute("INSERT INTO factories(id,code,name) VALUES (%s,%s,%s) ON CONFLICT DO NOTHING",
                    (factory_id, factory_code, "Phase 7B isolated evaluation"))
        cur.execute("""INSERT INTO instruments(id,factory_id,serial,instrument_type,installed_at)
            VALUES (%s,%s,%s,'optical',%s) ON CONFLICT DO NOTHING""",
            (instrument_id,factory_id,snapshot.instrument["serial"],snapshot.instrument["installed_at"]))
        operator_id = _id(case_id,"calibration-operator")
        cur.execute("""INSERT INTO operators(id,factory_id,operator_code)
            VALUES (%s,%s,'evaluation') ON CONFLICT DO NOTHING""",(operator_id,factory_id))
        cur.execute("""INSERT INTO reference_artefacts(id,metric_code,nominal_value,uncertainty,
            valid_from,valid_to,certificate_ref) VALUES (%s,%s,%s,%s,%s,%s,%s)
            ON CONFLICT DO NOTHING""",(reference["id"],incident.metric_code,reference["nominal_value"],
                reference["uncertainty"],reference["valid_from"],reference["valid_to"],reference["certificate_ref"]))
        cur.execute("""INSERT INTO calibration_events(id,instrument_id,reference_id,performed_at,result,
            as_found,as_left,uncertainty,operator_id,certificate_ref,signed_off_at)
            VALUES (%s,%s,%s,%s,'pass',94,94,0.04,%s,%s,%s) ON CONFLICT DO NOTHING""",
            (calibration["id"],instrument_id,reference["id"],calibration["performed_at"],
             operator_id,reference["certificate_ref"],calibration["signed_off_at"]))
        cur.execute("""INSERT INTO anomaly_reports(id,report_version,instrument_id,metric_code,
            window_start,window_end,classification,data_through,algorithm_version,config_hash,
            evidence_json,run_key) VALUES (%s,1,%s,%s,%s,%s,'inconclusive',%s,
            'operational_rules_v1','frozen-phase7b',%s,%s) ON CONFLICT DO NOTHING""",
            (report_id,instrument_id,incident.metric_code,incident.start,incident.end,
             incident.end,Jsonb({"baseline_end":incident.baseline_end}),case_id))
        investigation_id = _id(case_id,"investigation")
        job_id = _id(case_id,"job")
        cur.execute("""INSERT INTO investigations(id,anomaly_report_id)
            VALUES (%s,%s) ON CONFLICT DO NOTHING""",(investigation_id,report_id))
        cur.execute("""INSERT INTO investigation_jobs(id,investigation_id,method,start_at,
            baseline_end_at,end_at) VALUES (%s,%s,'deterministic_rule',%s,%s,%s)
            ON CONFLICT DO NOTHING""",(job_id,investigation_id,incident.start,
                                        incident.baseline_end,incident.end))
    return job_id


def main() -> None:
    _guard()
    smoke = os.getenv("OPTITRACE_PHASE7B_SMOKE") == "1"
    output = OUT.with_name("operational_workflow_smoke.jsonl") if smoke else OUT
    output.parent.mkdir(parents=True,exist_ok=True)
    done = {json.loads(line)["case_id"] for line in output.read_text().splitlines()} if output.exists() else set()
    db = Repository()
    n = 0
    for seed_index, seed in enumerate((7103,) if smoke else SEEDS):
        onset = (2,6,10)[seed_index]
        for cause in CAUSES:
            for magnitude in MAGNITUDES:
                for frequency in FREQUENCIES:
                    case_id = f"p7b-{'smoke-' if smoke else ''}{seed}-{n}"
                    n += 1
                    if case_id in done:
                        continue
                    record = {"case_id":case_id,"truth":LABEL_MAP.get(cause,cause),
                              "seed":seed,"onset":onset,"magnitude":magnitude,
                              "reference_frequency":frequency}
                    try:
                        case = make_case(seed,3,onset,magnitude,frequency,cause)
                        snapshot = _snapshot(case_id,case)
                        record["observable_drift"] = (cause in ("instrument_drift","combined_faults")
                            and magnitude >= 0.25 and frequency == 1 and
                            case.improved.reference_certificate_valid and onset <= 6)
                        code = "P7B"+case_id.replace("-","")
                        job_id = _prepare(db,snapshot,case_id,code)
                        _insert_warehouse(snapshot,code,case_id)
                        owner = uuid.uuid4()
                        claimed = claim(db,owner)
                        if claimed is None or claimed["id"] != job_id:
                            raise RuntimeError("evaluation job was not claimed")
                        execute(db,claimed,owner)
                        with db._connect() as conn:
                            row = conn.execute("""SELECT j.status,j.error_code,r.report_json
                                FROM investigation_jobs j LEFT JOIN investigation_agent_runs r
                                ON r.id=j.result_run_id WHERE j.id=%s""",(job_id,)).fetchone()
                        record["job_status"] = row["status"]
                        record["error_code"] = row["error_code"]
                        report = row["report_json"]
                        record["prediction"] = (report["ranked_hypotheses"][0]["cause_code"]
                                                if report else None)
                        record["method"] = report["method"] if report else None
                    except Exception as exc:
                        record["job_status"] = "evaluation_error"
                        record["error_code"] = type(exc).__name__
                        record["prediction"] = None
                    with output.open("a",encoding="utf-8") as stream:
                        stream.write(json.dumps(record,sort_keys=True)+"\n")
                    print(f"{n}/{len(SEEDS)*len(CAUSES)*len(MAGNITUDES)*len(FREQUENCIES)} {record['job_status']}",flush=True)
                    if smoke:
                        return


if __name__ == "__main__":
    main()
