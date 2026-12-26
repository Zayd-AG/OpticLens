"""Isolated mixed-metric calibration alert and recovery check."""
import json
import os
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import services.api.app
from services.api.repository import Repository
from services.api.scheduler import run_daily


def main():
    if os.getenv("OPTITRACE_PHASE7B_ISOLATED") != "1" or ":15432/phase7b" not in os.getenv("OPTITRACE_POSTGRES_DSN", ""):
        raise RuntimeError("isolated calibration check only")
    db = Repository()
    # Isolate the scheduler's UTC-day run key from earlier development checks.
    now = datetime.now(timezone.utc)+timedelta(days=40)
    metric = "p7b_" + uuid.uuid4().hex[:12]
    with db._connect() as conn:
        cur = conn.cursor()
        who = cur.execute("""SELECT i.id instrument_id,o.id operator_id FROM instruments i
          JOIN operators o ON o.factory_id=i.factory_id ORDER BY i.serial LIMIT 1""").fetchone()
        instrument, operator = who["instrument_id"], who["operator_id"]
        cur.execute("""INSERT INTO metrics(code,canonical_unit,decimal_scale,min_value,max_value,direction)
          VALUES (%s,'percent',4,0,100,'target')""", (metric,))
        cur.execute("""INSERT INTO instrument_reference_tolerances
          (instrument_id,metric_code,tolerance,effective_from,configured_by)
          VALUES (%s,%s,0.2,%s,%s)""", (instrument,metric,now-timedelta(days=1),operator))
        ref = uuid.uuid4()
        cur.execute("""INSERT INTO reference_artefacts(id,metric_code,nominal_value,uncertainty,
          valid_from,valid_to,certificate_ref) VALUES (%s,%s,94,0.04,%s,%s,'phase7b')""",
          (ref,metric,now-timedelta(days=1),now+timedelta(days=10)))
        cal = uuid.uuid4()
        cur.execute("""INSERT INTO calibration_events(id,instrument_id,reference_id,performed_at,
          result,as_found,as_left,uncertainty,operator_id,certificate_ref,signed_off_at)
          VALUES (%s,%s,%s,%s,'fail',94,94,0.04,%s,'phase7b',%s)""",
          (cal,instrument,ref,now,operator,now))
    status = db.get_certification(instrument,set())["status"]
    assert status == "failed_calibration",status
    with ThreadPoolExecutor(max_workers=2) as pool:
        first_results=list(pool.map(lambda _:run_daily(db,now+timedelta(days=2),{}),range(2)))
    assert sorted(x["status"] for x in first_results) in (["already_completed","succeeded"],["busy","succeeded"]),first_results
    repeated = run_daily(db,now+timedelta(days=2),{})
    assert repeated["status"] == "already_completed",repeated
    with db._connect() as conn:
        open_count = conn.execute("""SELECT count(*) n FROM calibration_alerts WHERE
          instrument_id=%s AND kind='failed_calibration' AND resolved_at IS NULL
          AND details->>'metric_code'=%s""",
          (instrument,metric)).fetchone()["n"]
    assert open_count == 1,open_count
    # A later pass on an unrelated metric must leave the original alert open.
    with db._connect() as conn:
        cur=conn.cursor()
        other_metric="p7b_other_"+uuid.uuid4().hex[:10]
        cur.execute("""INSERT INTO metrics(code,canonical_unit,decimal_scale,min_value,max_value,direction)
          VALUES (%s,'percent',4,0,100,'target')""",(other_metric,))
        other_ref=uuid.uuid4()
        cur.execute("""INSERT INTO reference_artefacts(id,metric_code,nominal_value,uncertainty,
          valid_from,valid_to,certificate_ref) VALUES (%s,%s,94,0.04,%s,%s,'phase7b-other')""",
          (other_ref,other_metric,now,now+timedelta(days=12)))
        cur.execute("""INSERT INTO calibration_events(id,instrument_id,reference_id,performed_at,
          result,as_found,as_left,uncertainty,operator_id,certificate_ref,signed_off_at)
          VALUES (%s,%s,%s,%s,'pass',94,94,0.04,%s,'phase7b-other',%s)""",
          (uuid.uuid4(),instrument,other_ref,now+timedelta(days=2,hours=1),operator,
           now+timedelta(days=2,hours=1)))
    assert run_daily(db,now+timedelta(days=3),{})["status"]=="succeeded"
    with db._connect() as conn:
        assert conn.execute("""SELECT count(*) n FROM calibration_alerts WHERE
          instrument_id=%s AND kind='failed_calibration' AND resolved_at IS NULL
          AND details->>'metric_code'=%s""",
          (instrument,metric)).fetchone()["n"]==1
    with db._connect() as conn:
        cur = conn.cursor()
        ref2 = uuid.uuid4()
        cur.execute("""INSERT INTO reference_artefacts(id,metric_code,nominal_value,uncertainty,
          valid_from,valid_to,certificate_ref) VALUES (%s,%s,94,0.04,%s,%s,'phase7b-pass')""",
          (ref2,metric,now+timedelta(days=4),now+timedelta(days=14)))
        cur.execute("""INSERT INTO calibration_events(id,instrument_id,reference_id,performed_at,
          result,as_found,as_left,uncertainty,operator_id,certificate_ref,signed_off_at)
          VALUES (%s,%s,%s,%s,'pass',94,94,0.04,%s,'phase7b-pass',%s)""",
          (uuid.uuid4(),instrument,ref2,now+timedelta(days=4),operator,now+timedelta(days=4)))
    assert run_daily(db,now+timedelta(days=5),{})["status"] == "succeeded"
    with db._connect() as conn:
        remaining = conn.execute("""SELECT count(*) FILTER (WHERE resolved_at IS NULL) open,
          count(*) FILTER (WHERE resolved_at IS NOT NULL) resolved
          FROM calibration_alerts WHERE instrument_id=%s AND kind='failed_calibration'
          AND details->>'metric_code'=%s""",
          (instrument,metric)).fetchone()
    assert remaining == {"open":0,"resolved":1},remaining
    with db._connect() as conn:
        cur=conn.cursor()
        fail_again=uuid.uuid4()
        cur.execute("""INSERT INTO calibration_events(id,instrument_id,reference_id,performed_at,
          result,as_found,as_left,uncertainty,operator_id,certificate_ref,signed_off_at)
          VALUES (%s,%s,%s,%s,'fail',94,94,0.04,%s,'phase7b-repeat',%s)""",
          (fail_again,instrument,ref2,now+timedelta(days=6),operator,now+timedelta(days=6)))
    assert run_daily(db,now+timedelta(days=7),{})["status"]=="succeeded"
    with db._connect() as conn:
        episodes=conn.execute("""SELECT count(*) FILTER (WHERE resolved_at IS NULL) open,
          count(*) FILTER (WHERE resolved_at IS NOT NULL) resolved
          FROM calibration_alerts WHERE instrument_id=%s AND kind='failed_calibration'
          AND details->>'metric_code'=%s""",
          (instrument,metric)).fetchone()
    assert episodes=={"open":1,"resolved":1},episodes
    print(json.dumps({"mixed_metric_status":status,"failed_alerts":open_count,
      "repeat_status":repeated["status"],"concurrent_statuses":[x["status"] for x in first_results],
      "after_same_metric_pass":remaining,"after_fail_pass_fail":episodes}))


if __name__ == "__main__":
    main()
