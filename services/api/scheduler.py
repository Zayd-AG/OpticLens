"""Deterministic daily calibration review; alerts only, never maintenance writes."""
from __future__ import annotations

import hashlib
import logging
import uuid
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from psycopg.types.json import Jsonb

from .calibration import certification_status
from .repository import Repository

log = logging.getLogger(__name__)


def _fingerprint(kind: str, instrument: uuid.UUID, source: object) -> str:
    return hashlib.sha256(f"{kind}:{instrument}:{source}".encode()).hexdigest()


def collect_alerts(instruments: list[dict], tasks: list[dict],
                   latest_references: dict[tuple[str,str], datetime] | None,
                   at: datetime, *, warning_days: int = 30,
                   verification_days: int = 30) -> list[dict]:
    if at.tzinfo is None:
        raise ValueError("timezone-aware scan time required")
    alerts = []
    for row in instruments:
        local = at.astimezone(ZoneInfo(row["timezone"]))
        cal = ({"id":row["calibration_id"],"reference_id":row["reference_id"],
                "performed_at":row["performed_at"],"result":row["result"],
                "signed_off_at":row["signed_off_at"]} if row["calibration_id"] else None)
        cert = ({"id":row["certificate_id"],"valid_from":row["valid_from"],
                 "valid_to":row["valid_to"]} if row["certificate_id"] else None)
        state = certification_status([cal] if cal else [],[cert] if cert else [],at,warning_days)
        source = row["certificate_id"] or row["calibration_id"] or "none"
        kind = None
        if row["result"] == "fail":
            kind = "failed_calibration"
            source = row["calibration_id"]
        elif row["valid_to"] and at >= row["valid_to"]:
            kind = "expired_certification"
        elif state["expiration_alert"]:
            kind = "upcoming_expiration"
        if kind:
            alerts.append({"kind":kind,"instrument_id":row["id"],"task_id":None,
                "source":source,"local_date":local.date(),
                "details":{**state,"metric_code":row.get("metric_code")}})
        if latest_references is not None:
            last = latest_references.get((str(row["id"]),str(row["certificate_id"])))
            valid_reading = (last is not None and cert is not None and
                             cert["valid_from"] <= last < cert["valid_to"] and
                             last >= at - timedelta(days=verification_days))
            if not valid_reading:
                alerts.append({"kind":"missing_verification","instrument_id":row["id"],
                    "task_id":None,"source":row["calibration_id"] or "none",
                    "local_date":local.date(),"details":{"latest_reference_at":last.isoformat() if last else None,
                        "verification_days":verification_days,"metric_code":row.get("metric_code")}})
    for task in tasks:
        local = at.astimezone(ZoneInfo(task["timezone"]))
        if task["due_at"] and task["due_at"] < at and task["status"] in ("proposed","approved","in_progress"):
            alerts.append({"kind":"overdue_maintenance","instrument_id":task["instrument_id"],
                "task_id":task["id"],"source":task["id"],"local_date":local.date(),
                "details":{"due_at":task["due_at"].isoformat(),"task_status":task["status"]}})
        if task["status"] == "approved" and (task["assignee_id"] is None or task["scheduled_start_at"] is None):
            alerts.append({"kind":"pending_assignment","instrument_id":task["instrument_id"],
                "task_id":task["id"],"source":task["id"],"local_date":local.date(),
                "details":{"task_status":task["status"]}})
    return alerts


def latest_reference_readings() -> dict[tuple[str,str], datetime]:
    from .dashboard import _ch
    rows = _ch("""SELECT toString(instrument_id) instrument_id,reference_id,max(device_time) latest
      FROM optitrace.canonical_analysis_v3 WHERE isNotNull(reference_id)
      GROUP BY instrument_id,reference_id LIMIT 10000""", {})
    return {(row["instrument_id"],row["reference_id"]):
            datetime.fromisoformat(row["latest"].replace(" ","T").replace("Z","+00:00")).replace(tzinfo=timezone.utc)
            for row in rows}


def run_daily(db: Repository, at: datetime | None = None,
              latest_references: dict[tuple[str,str], datetime] | None = None) -> dict:
    at = at or datetime.now(timezone.utc)
    if at.tzinfo is None:
        raise ValueError("timezone-aware scan time required")
    # None means unavailable reference warehouse; omit that alert and retry.
    worker = uuid.uuid4()
    with db._connect() as conn:
        cur = conn.cursor()
        if not cur.execute("SELECT pg_try_advisory_xact_lock(529546)").fetchone()["pg_try_advisory_xact_lock"]:
            return {"status":"busy","created":0}
        day = at.astimezone(timezone.utc).date()
        prior = cur.execute("SELECT * FROM calibration_scheduler_runs WHERE local_date=%s FOR UPDATE",(day,)).fetchone()
        if prior and prior["status"] == "succeeded" and prior["error_code"] is None:
            return {"status":"already_completed","created":0}
        cur.execute("""INSERT INTO calibration_scheduler_runs(local_date,status,worker_id,lease_until)
          VALUES (%s,'running',%s,%s) ON CONFLICT(local_date) DO UPDATE SET
          status='running',worker_id=excluded.worker_id,lease_until=excluded.lease_until,
          started_at=now(),attempt_count=calibration_scheduler_runs.attempt_count+1,error_code=NULL""",
          (day,worker,at+timedelta(minutes=5)))
        instruments = cur.execute("""WITH needed AS (
          SELECT instrument_id,metric_code FROM instrument_reference_tolerances
          UNION SELECT c.instrument_id,r.metric_code FROM calibration_events c
          JOIN reference_artefacts r ON r.id=c.reference_id)
          SELECT i.id,i.factory_id,f.timezone,needed.metric_code,c.calibration_id,
          c.reference_id,c.performed_at,c.result,c.signed_off_at,c.certificate_id,
          c.valid_from,c.valid_to FROM instruments i JOIN factories f ON f.id=i.factory_id
          LEFT JOIN needed ON needed.instrument_id=i.id
          LEFT JOIN LATERAL (SELECT ce.id calibration_id,ce.reference_id,ce.performed_at,
            ce.result,ce.signed_off_at,r.id certificate_id,r.valid_from,r.valid_to
            FROM calibration_events ce JOIN reference_artefacts r ON r.id=ce.reference_id
            WHERE ce.instrument_id=i.id AND ce.signed_off_at IS NOT NULL
            AND (needed.metric_code IS NULL OR r.metric_code=needed.metric_code)
            ORDER BY ce.performed_at DESC LIMIT 1) c ON true
          WHERE i.status<>'retired'""").fetchall()
        tasks = cur.execute("""SELECT t.id,t.instrument_id,t.status,t.due_at,t.assignee_id,
          t.scheduled_start_at,f.timezone FROM maintenance_tasks t
          JOIN instruments i ON i.id=t.instrument_id JOIN factories f ON f.id=i.factory_id
          WHERE t.status IN ('proposed','approved','in_progress')""").fetchall()
        created = 0
        active_ids = set()
        open_alerts = cur.execute("SELECT id,fingerprint,kind,details FROM calibration_alerts WHERE resolved_at IS NULL FOR UPDATE").fetchall()
        current = collect_alerts(instruments,tasks,latest_references,at)
        for alert in current:
            legacy = _fingerprint(alert["kind"],alert["instrument_id"],alert["source"])
            episode_key = _fingerprint(alert["kind"],alert["instrument_id"],
                                       f"{alert['source']}:{alert['details'].get('metric_code')}")
            prior_open = next((x for x in open_alerts if x["fingerprint"] == legacy or
                               x["details"].get("episode_key") == episode_key),None)
            if prior_open:
                active_ids.add(prior_open["id"])
                continue
            count = cur.execute("""SELECT count(*) n FROM calibration_alerts WHERE
              fingerprint=%s OR details->>'episode_key'=%s""",(legacy,episode_key)).fetchone()["n"]
            fingerprint = hashlib.sha256(f"{episode_key}:{count+1}".encode()).hexdigest()
            alert_id = uuid.uuid5(uuid.NAMESPACE_URL,"calibration-alert:"+fingerprint)
            inserted = cur.execute("""INSERT INTO calibration_alerts
              (id,fingerprint,instrument_id,task_id,kind,observed_at,local_date,details)
              VALUES (%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT(fingerprint) DO NOTHING
              RETURNING id""",(alert_id,fingerprint,alert["instrument_id"],alert["task_id"],
              alert["kind"],at,alert["local_date"],Jsonb({**alert["details"],"episode_key":episode_key,
                "episode":count+1}))).fetchone()
            if inserted:
                active_ids.add(alert_id)
                db._audit(cur,None,"calibration_alert.created","calibration_alert",alert_id,
                          None,alert,uuid.uuid4())
                created += 1
        for existing in open_alerts:
            if existing["id"] not in active_ids and not (latest_references is None and
                    existing["kind"] == "missing_verification"):
                cur.execute("UPDATE calibration_alerts SET resolved_at=%s WHERE id=%s",(at,existing["id"]))
                db._audit(cur,None,"calibration_alert.resolved","calibration_alert",
                          existing["id"],None,{"resolved_at":at.isoformat()},uuid.uuid4())
        incomplete = latest_references is None
        cur.execute("""UPDATE calibration_scheduler_runs SET status='succeeded',
          lease_until=NULL,completed_at=now(),error_code=%s WHERE local_date=%s""",
          ("reference_warehouse_unavailable" if incomplete else None,day))
    return {"status":"partial" if incomplete else "succeeded","created":created}
