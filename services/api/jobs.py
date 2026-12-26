"""PostgreSQL backed investigation queue and separate local worker process."""
from __future__ import annotations

import logging
import os
import signal
import threading
import time
import uuid
from pathlib import Path
from dataclasses import asdict
from datetime import datetime

from fastapi import APIRouter, Depends, Header, Request
from pydantic import BaseModel, ConfigDict, Field, model_validator
from psycopg.types.json import Jsonb
import psycopg

from services.agent.hybrid import run_hybrid
from services.agent.investigate import deterministic
from services.agent.providers import from_environment
from services.agent.tools import Incident, load_snapshot
from .app import Principal, principal, repo, require, request_id
from .repository import Conflict, Missing, Repository, _jsonable

log = logging.getLogger(__name__)
router = APIRouter(tags=["investigation jobs"])
DB_OUTAGE = (psycopg.OperationalError, psycopg.InterfaceError, ConnectionError, TimeoutError)
MAX_LEASE_LOSSES = 3


def _isolated_fault_pause(point: str, job_id: uuid.UUID) -> None:
    """Pause only an explicitly guarded isolated integration job at a boundary."""
    if (os.getenv("OPTITRACE_PHASE7B_ISOLATED") != "1"
            or ":15432/phase7b" not in os.getenv("OPTITRACE_POSTGRES_DSN", "")
            or os.getenv("OPTITRACE_PHASE7B2_FAULT_POINT") != point
            or os.getenv("OPTITRACE_PHASE7B2_FAULT_JOB") != str(job_id)):
        return
    marker = Path(os.environ["OPTITRACE_PHASE7B2_FAULT_MARKER"])
    release = Path(os.environ["OPTITRACE_PHASE7B2_FAULT_RELEASE"])
    marker.write_text(point, encoding="utf-8")
    until = time.monotonic() + 90
    while not release.exists():
        if time.monotonic() >= until:
            raise TimeoutError("isolated fault pause release missing")
        time.sleep(0.05)


def _retry_db(operation, *, deadline: datetime | None = None):
    delay = 0.5
    while True:
        try:
            return operation()
        except DB_OUTAGE:
            if deadline and datetime.now(deadline.tzinfo) >= deadline:
                raise Conflict("job lease expired during database outage")
            log.warning("database unavailable; retrying operation in %.1fs", delay)
            time.sleep(delay)
            delay = min(delay * 2, 30.0)


class JobRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    start: datetime
    baseline_end: datetime
    end: datetime
    method: str = Field(pattern="^(deterministic_rule|hybrid)$")

    @model_validator(mode="after")
    def check_window(self):
        if any(x.tzinfo is None for x in (self.start,self.baseline_end,self.end)):
            raise ValueError("timezone-aware timestamps required")
        if not self.start < self.baseline_end < self.end:
            raise ValueError("start, baseline and end must be ordered")
        if (self.end-self.start).total_seconds() > 31*86400:
            raise ValueError("window exceeds 31 days")
        return self


class JobState(BaseModel):
    id: uuid.UUID
    investigation_id: uuid.UUID
    method: str
    status: str
    attempt_count: int
    max_attempts: int
    result_run_id: uuid.UUID | None = None
    error_code: str | None = None
    created_at: datetime
    updated_at: datetime


def _state(row: dict) -> dict:
    return {key: row[key] for key in JobState.model_fields}


@router.post("/investigations/{investigation_id}/jobs", status_code=202, response_model=JobState)
def enqueue(investigation_id: uuid.UUID, body: JobRequest, request: Request,
            idempotency_key: str = Header(min_length=1,max_length=200),
            caller: Principal = Depends(principal), db: Repository = Depends(repo)):
    require(caller,"investigator")
    with db._connect() as conn:
        cur = conn.cursor()
        inv = db._investigation(cur,investigation_id,set(caller.factories))
        if inv["status"] == "closed":
            raise ValueError("closed investigation cannot receive a job")
        report = db._report(cur,inv["anomaly_report_id"],set(caller.factories))
        if not (report["window_start"] <= body.baseline_end < body.end <= report["window_end"]):
            raise ValueError("job window outside anomaly report")
        def create():
            row = cur.execute("""INSERT INTO investigation_jobs
                (id,investigation_id,method,start_at,baseline_end_at,end_at)
                VALUES (%s,%s,%s,%s,%s,%s) RETURNING *""",
                (uuid.uuid4(),investigation_id,body.method,body.start,body.baseline_end,body.end)).fetchone()
            db._audit(cur,caller.actor,"investigation_job.queued","investigation_job",row["id"],
                      None,{"investigation_id":str(investigation_id),"method":body.method},request_id(request))
            return _state(row)
        return db._remember(cur,caller.key,"investigation_jobs.create",idempotency_key,
            {"investigation_id":str(investigation_id),**body.model_dump(mode="json")},create)


@router.get("/investigation-jobs/{job_id}",response_model=JobState)
def get_job(job_id: uuid.UUID, caller: Principal = Depends(principal),
            db: Repository = Depends(repo)):
    require(caller,"viewer")
    with db._connect() as conn:
        row = conn.execute("SELECT * FROM investigation_jobs WHERE id=%s",(job_id,)).fetchone()
        if not row:
            raise Missing("job not found")
        db._investigation(conn.cursor(),row["investigation_id"],set(caller.factories))
        return _state(row)


@router.post("/investigation-jobs/{job_id}/cancel",response_model=JobState)
def cancel_job(job_id: uuid.UUID, caller: Principal = Depends(principal),
               db: Repository = Depends(repo)):
    require(caller,"investigator")
    with db._connect() as conn:
        cur=conn.cursor()
        row=cur.execute("SELECT * FROM investigation_jobs WHERE id=%s FOR UPDATE",(job_id,)).fetchone()
        if not row:
            raise Missing("job not found")
        db._investigation(cur,row["investigation_id"],set(caller.factories))
        if row["status"] != "queued":
            raise Conflict("only queued jobs may be cancelled")
        after=cur.execute("UPDATE investigation_jobs SET status='cancelled',updated_at=now() WHERE id=%s RETURNING *",(job_id,)).fetchone()
        db._audit(cur,caller.actor,"investigation_job.cancelled","investigation_job",job_id,
                  row,after,uuid.uuid4())
        return _state(after)


def claim(db: Repository, owner: uuid.UUID) -> dict | None:
    with db._connect() as conn:
        cur=conn.cursor()
        while True:
            row=cur.execute("""SELECT * FROM investigation_jobs WHERE
          (status='queued' AND available_at<=now()) OR
          (status='running' AND lease_until<now())
          ORDER BY created_at FOR UPDATE SKIP LOCKED LIMIT 1""").fetchone()
            if not row:
                return None
            losses=cur.execute("""SELECT count(*) n FROM investigation_job_attempts
              WHERE job_id=%s AND outcome='lease_expired'""",(row["id"],)).fetchone()["n"]
            if row["status"] == "running":
                cur.execute("""UPDATE investigation_job_attempts SET finished_at=now(),outcome='lease_expired',
              error_code='worker_lost' WHERE job_id=%s AND attempt=%s AND finished_at IS NULL""",
                  (row["id"],row["attempt_count"]))
                losses += 1
            if losses > MAX_LEASE_LOSSES or row["attempt_count"]-losses >= row["max_attempts"]:
                code = "lease_losses_exhausted" if losses > MAX_LEASE_LOSSES else "attempts_exhausted"
                cur.execute("""UPDATE investigation_jobs SET status='failed',error_code=%s,
                  lease_owner=NULL,lease_until=NULL,updated_at=now() WHERE id=%s""",(code,row["id"]))
                db._audit(cur,None,"investigation_job.failed","investigation_job",row["id"],
                          None,{"error_code":code},uuid.uuid4())
                continue
            attempt=row["attempt_count"]+1
            lease=cur.execute("""UPDATE investigation_jobs SET status='running',attempt_count=%s,
            lease_owner=%s,lease_until=now()+interval '15 minutes',updated_at=now()
            WHERE id=%s RETURNING lease_until""",(attempt,owner,row["id"])).fetchone()["lease_until"]
            cur.execute("INSERT INTO investigation_job_attempts(job_id,attempt) VALUES (%s,%s)",(row["id"],attempt))
            row["attempt_count"]=attempt
            row["lease_loss_count"]=losses
            row["lease_until"]=lease
            return row


def complete(db: Repository, row: dict, owner: uuid.UUID, payload: dict, provider: str | None):
    """Report, job state and audit commit atomically; replay cannot duplicate a run."""
    with db._connect() as conn:
        cur=conn.cursor()
        locked=cur.execute("SELECT * FROM investigation_jobs WHERE id=%s FOR UPDATE",(row["id"],)).fetchone()
        if locked["status"] == "succeeded" and locked["result_run_id"]:
            return locked["result_run_id"]
        if locked["status"] != "running" or locked["lease_owner"] != owner or locked["lease_until"] <= datetime.now(locked["lease_until"].tzinfo):
            raise Conflict("job lease lost")
        run_id=uuid.uuid4()
        cur.execute("""INSERT INTO investigation_agent_runs
          (id,investigation_id,method,report_json,model,provider,tool_call_count,input_tokens,
           output_tokens,latency_ms,estimated_api_cost_usd,job_id)
          VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
          (run_id,row["investigation_id"],payload["method"],Jsonb(payload),payload.get("model"),
           provider,payload["tool_call_count"],payload["input_tokens"],payload["output_tokens"],
           payload["latency_ms"],payload["estimated_api_cost_usd"],row["id"]))
        cur.execute("""UPDATE investigation_jobs SET status='succeeded',result_run_id=%s,
          lease_owner=NULL,lease_until=NULL,updated_at=now() WHERE id=%s""",(run_id,row["id"]))
        cur.execute("""UPDATE investigation_job_attempts SET finished_at=now(),outcome='succeeded'
          WHERE job_id=%s AND attempt=%s""",(row["id"],row["attempt_count"]))
        db._audit(cur,None,"agent_report.created","agent_run",run_id,None,
                  {"job_id":str(row["id"]),"method":payload["method"]},uuid.uuid4())
        _isolated_fault_pause("before_result_commit", row["id"])
        return run_id


def fail(db: Repository, row: dict, owner: uuid.UUID, error_code: str):
    with db._connect() as conn:
        cur=conn.cursor()
        locked=cur.execute("SELECT * FROM investigation_jobs WHERE id=%s FOR UPDATE",(row["id"],)).fetchone()
        if locked["status"] != "running" or locked["lease_owner"] != owner:
            return
        losses=cur.execute("""SELECT count(*) n FROM investigation_job_attempts
          WHERE job_id=%s AND outcome='lease_expired'""",(row["id"],)).fetchone()["n"]
        retry=row["attempt_count"]-losses < row["max_attempts"]
        cur.execute("""UPDATE investigation_jobs SET status=%s,error_code=%s,lease_owner=NULL,
          lease_until=NULL,available_at=now()+interval '30 seconds',updated_at=now() WHERE id=%s""",
          ("queued" if retry else "failed",error_code,row["id"]))
        cur.execute("""UPDATE investigation_job_attempts SET finished_at=now(),outcome=%s,error_code=%s
          WHERE job_id=%s AND attempt=%s""",
          ("retry" if retry else "failed",error_code,row["id"],row["attempt_count"]))
        db._audit(cur,None,"investigation_job.retry" if retry else "investigation_job.failed",
                  "investigation_job",row["id"],None,{"error_code":error_code},uuid.uuid4())


def execute(db: Repository, row: dict, owner: uuid.UUID):
    try:
        inv=_retry_db(lambda: db.get_investigation(row["investigation_id"],set()), deadline=row["lease_until"])
        report=_retry_db(lambda: db.get_report(uuid.UUID(inv["anomaly_report_id"]),set()), deadline=row["lease_until"])
        incident=Incident(str(report["id"]),str(inv["factory_id"]),str(inv["instrument_id"]),
            report["metric_code"],row["start_at"].isoformat(),row["baseline_end_at"].isoformat(),
            row["end_at"].isoformat())
        snapshot=_retry_db(lambda: load_snapshot(incident,{str(inv["factory_id"])}), deadline=row["lease_until"])
        _isolated_fault_pause("after_snapshot", row["id"])
        if row["method"] == "hybrid":
            provider=from_environment()
            hybrid=run_hybrid(snapshot,provider)
            payload=asdict(hybrid.report)
            payload.update(hybrid_annotation_status=hybrid.annotation_status,
                hybrid_explanation=hybrid.explanation,model_override_attempt=hybrid.model_override_attempt,
                hybrid_error_type=hybrid.error_type,hybrid_error_message=hybrid.error_message,
                deterministic_cause_code=hybrid.deterministic_report.ranked_hypotheses[0]["cause_code"])
            provider_name=provider.config.provider
        else:
            payload=asdict(deterministic(snapshot))
            provider_name=None
        _retry_db(lambda: complete(db,row,owner,payload,provider_name), deadline=row["lease_until"])
    except DB_OUTAGE:
        log.exception("investigation job %s lost database past lease; awaiting fenced recovery",row["id"])
    except Conflict:
        log.warning("investigation job %s lease was lost; result not duplicated",row["id"])
    except Exception as exc:
        log.exception("investigation job %s failed",row["id"])
        try:
            _retry_db(lambda: fail(db,row,owner,type(exc).__name__), deadline=row["lease_until"])
        except Conflict:
            log.warning("investigation job %s lease expired before failure could be recorded",row["id"])


def main():
    logging.basicConfig(level=logging.INFO,format="%(asctime)s %(levelname)s %(message)s")
    db=Repository()
    owner=uuid.uuid4()
    next_calibration_scan = 0.0
    next_anomaly_scan = 0.0
    stopping = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stopping.set())
    delay = 0.5
    while not stopping.is_set():
        if time.monotonic() >= next_calibration_scan:
            try:
                from .scheduler import latest_reference_readings, run_daily
                try:
                    references = latest_reference_readings()
                except Exception:
                    log.exception("reference warehouse unavailable during calibration scan")
                    references = None
                run_daily(db,latest_references=references)
            except Exception:
                log.exception("calibration scan failed; worker will retry")
            next_calibration_scan = time.monotonic() + 300
        try:
            row=claim(db,owner)
            if delay != 0.5:
                log.info("database connection recovered; polling resumed")
            delay = 0.5
        except DB_OUTAGE:
            log.warning("database unavailable while polling; retry in %.1fs",delay)
            stopping.wait(delay)
            delay=min(delay*2,30.0)
            continue
        if row:
            execute(db,row,owner)
        else:
            if os.getenv("OPTITRACE_ANOMALY_SCAN_ENABLED","1") == "1" and time.monotonic() >= next_anomaly_scan:
                try:
                    from .anomaly_scan import scan_and_record
                    log.info("anomaly scan: %s",scan_and_record(db))
                except Exception:
                    log.exception("anomaly scan failed; worker will retry")
                next_anomaly_scan = time.monotonic() + 300
            stopping.wait(float(os.getenv("OPTITRACE_JOB_POLL_SECONDS","2")))


if __name__ == "__main__":
    main()
