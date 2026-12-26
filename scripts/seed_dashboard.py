"""Idempotent synthetic operational seed from Phase 3 warehouse case metadata.

Reads only operational case descriptors. It never opens restricted truth,
predictions, fault magnitudes or model evaluation results.
"""
from __future__ import annotations

import json
import os
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import quote

import psycopg


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "data/phase3/warehouse_acceptance/cases.json"
DECISIONS = ROOT / "data/phase3/warehouse_acceptance/warehouse_decisions.json"


def env():
    path = ROOT / ".env"
    if path.exists():
        for line in path.read_text().splitlines():
            if line and not line.lstrip().startswith("#") and "=" in line:
                key,value = line.split("=",1)
                os.environ.setdefault(key,value.strip('"'))
    if not os.getenv("OPTITRACE_POSTGRES_DSN"):
        os.environ["OPTITRACE_POSTGRES_DSN"] = (
          f"postgresql://{quote(os.environ['POSTGRES_USER'])}:{quote(os.environ['POSTGRES_PASSWORD'])}"
          f"@127.0.0.1:5432/{quote(os.environ['POSTGRES_DB'])}")


def seed(limit_per_factory: int = 6) -> dict:
    env()
    cases = json.loads(SOURCE.read_text())
    decisions = {d["case_id"]:d["improved_reference"] for d in json.loads(DECISIONS.read_text())["decisions"]}
    chosen = []
    for code in ("F901","F902","F903"):
        matches = [case for case in cases if case["factory_id"] == code]
        latest_by_decision = {}
        for case in matches:
            latest_by_decision[decisions[case["case_id"]]["cause"]] = case
        chosen.extend(latest_by_decision.values())
    counts = {"factories":0,"instruments":0,"reports":0,"certificates":0,"batches":0}
    with psycopg.connect(os.environ["OPTITRACE_POSTGRES_DSN"],connect_timeout=5) as conn:
        conn.execute("SET statement_timeout='10000ms'")
        conn.execute("""INSERT INTO metrics(code,canonical_unit,decimal_scale,min_value,max_value,direction)
          VALUES ('optical_transmission','percent',4,0,100,'higher') ON CONFLICT(code) DO NOTHING""")
        # Explicit synthetic demonstration limits; they are not inferred from control limits.
        conn.execute("""INSERT INTO product_specifications
          (id,recipe_id,metric_code,lower_limit,upper_limit,effective_from,revision)
          VALUES (%s,'R01','optical_transmission',93,95,%s,'phase5b-synthetic-demo')
          ON CONFLICT(id) DO NOTHING""",(
          uuid.uuid5(uuid.NAMESPACE_URL,'phase5b:synthetic-spec:R01:transmission'),
          datetime(2020,1,1,tzinfo=timezone.utc)))
        for code in ("F901","F902","F903"):
            fid = uuid.uuid5(uuid.NAMESPACE_URL,"optitrace:dashboard:"+code)
            conn.execute("INSERT INTO factories(id,code,name) VALUES (%s,%s,%s) ON CONFLICT(id) DO NOTHING",
                         (fid,code,f"Synthetic factory {code}"))
            counts["factories"] += 1
        for case in chosen:
            code=case["factory_id"]
            fid=uuid.uuid5(uuid.NAMESPACE_URL,"optitrace:dashboard:"+code)
            base=datetime.fromisoformat(case["start_time"].replace("Z","+00:00"))
            for instrument,kind in ((case["suspect_id"],"primary"),(case["peer_id"],"peer")):
                serial=f"{code}-{case['case_id']}-{kind.upper()}"
                conn.execute("""INSERT INTO instruments(id,factory_id,serial,instrument_type,installed_at)
                  VALUES (%s,%s,%s,'optical_station',%s) ON CONFLICT(id) DO NOTHING""",
                  (instrument,fid,serial,base-timedelta(days=60)))
                conn.execute("""INSERT INTO instrument_metric_capability
                  (instrument_id,metric_code,recipe_id,effective_from) VALUES (%s,'optical_transmission','synthetic-v1',%s)
                  ON CONFLICT DO NOTHING""",(instrument,base-timedelta(days=60)))
                conn.execute("""INSERT INTO instrument_reference_tolerances
                  (instrument_id,metric_code,tolerance,effective_from,configured_by)
                  VALUES (%s,'optical_transmission',0.30,%s,'synthetic_seed')
                  ON CONFLICT(instrument_id,metric_code) DO NOTHING""",
                  (instrument,datetime(2020,1,1,tzinfo=timezone.utc)))
                counts["instruments"]+=1
            for operator,label in ((case["primary_operator"],"lead"),(case["secondary_operator"],"backup")):
                conn.execute("INSERT INTO operators(id,factory_id,operator_code) VALUES (%s,%s,%s) ON CONFLICT(id) DO NOTHING",
                  (operator,fid,f"{code}-{case['case_id']}-{label}"))
                conn.execute("""INSERT INTO technician_availability(id,operator_id,starts_at,ends_at)
                  VALUES (%s,%s,%s,%s) ON CONFLICT(id) DO NOTHING""",
                  (uuid.uuid5(uuid.NAMESPACE_URL,"availability:"+operator),operator,
                   datetime.now(timezone.utc),datetime.now(timezone.utc)+timedelta(days=14)))
            cert=case["certificate"]
            batch_id=uuid.uuid5(uuid.NAMESPACE_URL,"batch:"+case["case_id"])
            conn.execute("""INSERT INTO manufacturing_batches(id,factory_id,batch_code,recipe_id,started_at,ended_at)
              VALUES (%s,%s,%s,'synthetic-v1',%s,%s) ON CONFLICT(id) DO NOTHING""",
              (batch_id,fid,case["case_id"],base,base+timedelta(days=3)))
            counts["batches"]+=1
            conn.execute("""INSERT INTO reference_artefacts
              (id,metric_code,nominal_value,uncertainty,valid_from,valid_to,certificate_ref)
              VALUES (%s,%s,%s,%s,%s,%s,%s) ON CONFLICT(id) DO NOTHING""",
              (cert["id"],cert["metric_code"],cert["nominal_value"],cert["uncertainty"],
               cert["valid_from"],cert["valid_to"],"synthetic-"+case["case_id"]))
            counts["certificates"]+=1
            for instrument in (case["suspect_id"],case["peer_id"]):
                cid=uuid.uuid5(uuid.NAMESPACE_URL,"calibration:"+case["case_id"]+instrument)
                conn.execute("""INSERT INTO calibration_events(id,instrument_id,reference_id,performed_at,result,
                  as_found,as_left,uncertainty,operator_id,certificate_ref,signed_off_at)
                  VALUES (%s,%s,%s,%s,'pass',%s,%s,%s,%s,%s,%s) ON CONFLICT(id) DO NOTHING""",
                  (cid,instrument,cert["id"],base-timedelta(days=1),cert["nominal_value"],
                   cert["nominal_value"],cert["uncertainty"],case["primary_operator"],
                   "synthetic-"+case["case_id"],base-timedelta(days=1)))
            rid=uuid.uuid5(uuid.NAMESPACE_URL,"dashboard-review:"+case["case_id"])
            decision=decisions[case["case_id"]]
            cause=decision["cause"]
            classification=("instrument_suspected" if cause in {"instrument_drift","instrument_bias","increased_noise"}
              else "product_suspected" if cause=="defective_batch"
              else "process_suspected" if cause in {"environmental_effect","operator_bias"}
              else "no_signal" if cause=="no_signal" else "inconclusive")
            # The stored label is the frozen *statistical prediction*, never hidden truth.
            conn.execute("""INSERT INTO anomaly_reports(id,report_version,instrument_id,metric_code,
              window_start,window_end,classification,data_through,algorithm_version,config_hash,evidence_json,run_key)
              VALUES (%s,1,%s,'optical_transmission',%s,%s,%s,%s,
              'phase3-frozen-warehouse','frozen',%s,%s)
              ON CONFLICT(id) DO UPDATE SET classification=excluded.classification,
              algorithm_version=excluded.algorithm_version,config_hash=excluded.config_hash,
              evidence_json=excluded.evidence_json""",
              (rid,case["suspect_id"],base,base+timedelta(days=3),classification,base+timedelta(days=2),
               json.dumps({"evidence_ids":[],"signals":decision["signals"],"exclusions":decision["exclusions"],
                 "source":"frozen_warehouse_statistical_decision","case_id":case["case_id"],
                 "baseline_end":(base+timedelta(days=1)).isoformat()}),
               "dashboard:"+case["case_id"]))
            counts["reports"]+=1
    return counts


if __name__ == "__main__":
    print(json.dumps(seed()))
