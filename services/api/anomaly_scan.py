"""Bounded measurement-to-anomaly bridge using the existing SPC control chart.

The scanner raises an inconclusive anomaly, not a root-cause conclusion.
PostgreSQL state and report insertion share a transaction for replay safety.
"""
from __future__ import annotations

import hashlib
import logging
import uuid
from datetime import datetime, timedelta, timezone

from psycopg.types.json import Jsonb

from services.analysis.spc import fit_individuals, screen
from .dashboard import _ch
from .repository import Repository

ALGORITHM = "spc_individuals_v1"
log = logging.getLogger(__name__)


class ScanAborted(ValueError):
    """The whole scan stopped before any cohort was screened."""


def scan(db: Repository, *, max_cohorts: int = 500) -> dict:
    if not 1 <= max_cohorts <= 500:
        raise ValueError("bounded cohort count required")
    candidates = _ch("""SELECT DISTINCT factory_id,instrument_id,metric_code
      FROM optitrace.measurement_attempts WHERE validation_status='valid'
      AND isNull(reference_id) AND isNotNull(instrument_id) AND isNotNull(factory_id)
      AND isNotNull(metric_code) AND ingested_at>=now()-INTERVAL 31 DAY
      LIMIT {limit:UInt32}""",{"limit":max_cohorts+1},timeout=15)
    if len(candidates)>max_cohorts:
        raise ScanAborted("anomaly candidate cap exceeded; scan incomplete")
    created=0
    skipped=0
    for candidate in candidates:
        instrument = uuid.UUID(candidate["instrument_id"])
        metric = candidate["metric_code"]
        rows = _ch("""SELECT measurement_id,device_time,value_normalized value,canonical_unit unit
          FROM optitrace.canonical_analysis_v3
          WHERE instrument_id={instrument:UUID} AND factory_id={factory:String}
          AND metric_code={metric:String} AND isNull(reference_id)
          ORDER BY device_time DESC,measurement_id DESC LIMIT 1001""",
          {"instrument":str(instrument),"factory":candidate["factory_id"],"metric":metric},timeout=15)
        if len(rows)>1000 or len(rows)<48:
            skipped+=1
            continue
        rows.reverse()
        baseline,current=rows[:40],rows[-8:]
        try:
            limits=fit_individuals([float(x["value"]) for x in baseline])
            signals=screen([float(x["value"]) for x in current],limits,
                           previous=float(baseline[-1]["value"]))
        except ValueError:
            skipped+=1
            continue
        alarming=any(x.shift or x.variance for x in signals)
        newest=uuid.UUID(rows[-1]["measurement_id"])
        with db._connect() as conn:
            cur=conn.cursor()
            cur.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s,0))",
                        (f"anomaly-scan:{instrument}:{metric}",))
            registered=cur.execute("""SELECT 1 FROM instruments i JOIN factories f ON f.id=i.factory_id
              JOIN metrics m ON m.code=%s WHERE i.id=%s AND f.code=%s""",
              (metric,instrument,candidate["factory_id"])).fetchone()
            if not registered:
                skipped+=1
                continue
            known=cur.execute("""SELECT s.* FROM anomaly_scan_state s
                WHERE instrument_id=%s AND metric_code=%s FOR UPDATE""",
                (instrument,metric)).fetchone()
            if known and known["last_measurement_id"]==newest:
                continue
            if alarming and not (known and known["active"]):
                report_id=uuid.uuid4()
                start=datetime.fromisoformat(rows[0]["device_time"].replace(" ","T")).replace(tzinfo=timezone.utc)
                baseline_end=datetime.fromisoformat(rows[40]["device_time"].replace(" ","T")).replace(tzinfo=timezone.utc)
                end=datetime.fromisoformat(rows[-1]["device_time"].replace(" ","T")).replace(tzinfo=timezone.utc)
                # Window end is exclusive for the warehouse loader.
                end+=timedelta(microseconds=1)
                fingerprint=hashlib.sha256(f"{instrument}:{metric}:{newest}:{ALGORITHM}".encode()).hexdigest()
                evidence={"baseline_end":baseline_end.isoformat(),"baseline_n":len(baseline),
                    "current_n":len(current),"signal_count":sum(x.shift or x.variance for x in signals),
                    "evidence_ids":[str(x["measurement_id"]) for x in current[-100:]],
                    "limit_kind":"statistical_control"}
                inserted=cur.execute("""INSERT INTO anomaly_reports(id,report_version,instrument_id,metric_code,
                  window_start,window_end,classification,data_through,algorithm_version,
                  config_hash,evidence_json,run_key)
                  VALUES (%s,1,%s,%s,%s,%s,'inconclusive',%s,%s,%s,%s,%s)
                  ON CONFLICT(run_key,report_version) DO NOTHING RETURNING id""",
                  (report_id,instrument,metric,start,end,end-timedelta(microseconds=1),ALGORITHM,
                   hashlib.sha256(b"first40-individuals-v1").hexdigest(),Jsonb(evidence),fingerprint)).fetchone()
                if inserted:
                    db._audit(cur,None,"anomaly_report.created","anomaly_report",report_id,
                              None,{"algorithm_version":ALGORITHM,"evidence":evidence},uuid.uuid4())
                    created+=1
            cur.execute("""INSERT INTO anomaly_scan_state(instrument_id,metric_code,last_measurement_id,active)
              VALUES (%s,%s,%s,%s) ON CONFLICT(instrument_id,metric_code) DO UPDATE SET
              last_measurement_id=excluded.last_measurement_id,active=excluded.active,
              updated_at=now()""",(instrument,metric,newest,alarming))
    return {"status":"completed_with_skips" if skipped else "completed",
            "candidate_cohorts":len(candidates),"created":created,"skipped":skipped}


def _record(db: Repository, outcome: str, detail: str | None = None, *,
            candidate_cohorts: int | None = None, created: int = 0,
            skipped: int | None = None) -> None:
    with db._connect() as conn:
        conn.execute("""INSERT INTO anomaly_scan_status
          (id,outcome,detail,candidate_cohorts,created,skipped,finished_at)
          VALUES (1,%s,%s,%s,%s,%s,now()) ON CONFLICT(id) DO UPDATE SET
          outcome=excluded.outcome,detail=excluded.detail,
          candidate_cohorts=excluded.candidate_cohorts,created=excluded.created,
          skipped=excluded.skipped,finished_at=excluded.finished_at""",
          (outcome,detail,candidate_cohorts,created,skipped))


def scan_and_record(db: Repository) -> dict:
    """Run one scan and store its outcome; an aborted scan is never a clean one."""
    try:
        result=scan(db)
    except ScanAborted as exc:
        log.warning("anomaly scan aborted, no cohort screened: %s",exc)
        _record(db,"aborted","cohort_cap_exceeded")
        return {"status":"aborted","detail":"cohort_cap_exceeded","created":0}
    except Exception as exc:
        # Reports created before the failure remain; coverage is unknown.
        _record(db,"failed",type(exc).__name__)
        raise
    _record(db,result["status"],candidate_cohorts=result["candidate_cohorts"],
            created=result["created"],skipped=result["skipped"])
    return result
