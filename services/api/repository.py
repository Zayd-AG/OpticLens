"""Transactional PostgreSQL persistence for the Phase 4 workflow."""

from __future__ import annotations

import hashlib
import json
import os
import uuid
from datetime import datetime, timezone
from typing import Any

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from .workflow import transition, validate_evidence
from .calibration import aggregate_certification, validate_schedule


class Missing(LookupError):
    pass


class Conflict(ValueError):
    pass


class Forbidden(PermissionError):
    pass


def _jsonable(value: Any) -> Any:
    return json.loads(json.dumps(value, default=str))


class Repository:
    def __init__(self, dsn: str | None = None):
        self.dsn = dsn or os.environ.get("OPTITRACE_POSTGRES_DSN", "")
        if not self.dsn:
            raise RuntimeError("OPTITRACE_POSTGRES_DSN is required")

    def _connect(self):
        connection = psycopg.connect(self.dsn, row_factory=dict_row, connect_timeout=5)
        connection.execute("SET statement_timeout = '10000ms'")
        return connection

    @staticmethod
    def _scope(factory_id: uuid.UUID, allowed: set[uuid.UUID]) -> None:
        if allowed and factory_id not in allowed:
            raise Forbidden("factory is outside caller scope")

    @staticmethod
    def _report(cur, report_id: uuid.UUID, allowed: set[uuid.UUID]):
        row = cur.execute("""SELECT r.*, i.factory_id FROM anomaly_reports r
            LEFT JOIN instruments i ON i.id = r.instrument_id WHERE r.id=%s""", (report_id,)).fetchone()
        if row is None:
            raise Missing("report not found")
        if row["factory_id"] is None:
            raise Forbidden("report has no instrument factory scope")
        Repository._scope(row["factory_id"], allowed)
        return row

    @staticmethod
    def _investigation(cur, investigation_id: uuid.UUID, allowed: set[uuid.UUID], lock=False):
        query = """SELECT v.*, r.instrument_id, i.factory_id, r.classification,
            r.evidence_json, r.data_through FROM investigations v
            JOIN anomaly_reports r ON r.id=v.anomaly_report_id
            JOIN instruments i ON i.id=r.instrument_id WHERE v.id=%s"""
        if lock:
            query += " FOR UPDATE OF v"
        row = cur.execute(query, (investigation_id,)).fetchone()
        if row is None:
            raise Missing("investigation not found")
        Repository._scope(row["factory_id"], allowed)
        return row

    @staticmethod
    def _task(cur, task_id: uuid.UUID, allowed: set[uuid.UUID], lock=False):
        query = """SELECT t.*, i.factory_id FROM maintenance_tasks t
            JOIN instruments i ON i.id=t.instrument_id WHERE t.id=%s"""
        if lock:
            query += " FOR UPDATE OF t"
        row = cur.execute(query, (task_id,)).fetchone()
        if row is None:
            raise Missing("task not found")
        Repository._scope(row["factory_id"], allowed)
        return row

    @staticmethod
    def _audit(cur, actor: uuid.UUID | None, action: str, kind: str, entity: uuid.UUID,
               before: dict | None, after: dict, request_id: uuid.UUID):
        cur.execute("""INSERT INTO audit_records
            (id,actor_id,action,entity_type,entity_id,before_json,after_json,request_id)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s)""",
            (uuid.uuid4(), actor, action, kind, entity,
             Jsonb(_jsonable(before)) if before else None, Jsonb(_jsonable(after)), request_id))

    @staticmethod
    def _remember(cur, actor_key: str, route: str, key: str, body: dict, create):
        body_hash = hashlib.sha256(json.dumps(body, sort_keys=True, default=str).encode()).hexdigest()
        lock_key = f"{actor_key}:{route}:{key}"
        cur.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", (lock_key,))
        prior = cur.execute("""SELECT body_hash,response_json FROM workflow_requests
            WHERE actor_key=%s AND route_key=%s AND idempotency_key=%s AND expires_at>now()""",
            (actor_key, route, key)).fetchone()
        if prior:
            if prior["body_hash"] != body_hash:
                raise Conflict("idempotency key reused with another request body")
            return prior["response_json"]
        result = _jsonable(create())
        cur.execute("""INSERT INTO workflow_requests
            (actor_key,route_key,idempotency_key,body_hash,response_json,expires_at)
            VALUES (%s,%s,%s,%s,%s,now()+interval '24 hours')
            ON CONFLICT (actor_key,route_key,idempotency_key) DO UPDATE
            SET body_hash=excluded.body_hash,response_json=excluded.response_json,
                expires_at=excluded.expires_at""",
            (actor_key, route, key, body_hash, Jsonb(result)))
        return result

    def get_report(self, report_id: uuid.UUID, allowed: set[uuid.UUID]):
        with self._connect() as conn:
            return _jsonable(self._report(conn.cursor(), report_id, allowed))

    def get_investigation(self, investigation_id: uuid.UUID, allowed: set[uuid.UUID]):
        with self._connect() as conn:
            cur = conn.cursor()
            row = self._investigation(cur, investigation_id, allowed)
            hypotheses = cur.execute("""SELECT rank,cause_code,supporting_evidence,
                contradicting_evidence,model_provenance FROM investigation_hypotheses
                WHERE investigation_id=%s ORDER BY rank""", (investigation_id,)).fetchall()
            result = _jsonable(row)
            result["hypotheses"] = _jsonable(hypotheses)
            return result

    def get_task(self, task_id: uuid.UUID, allowed: set[uuid.UUID]):
        with self._connect() as conn:
            return _jsonable(self._task(conn.cursor(), task_id, allowed))

    def create_investigation(self, report_id: uuid.UUID, allowed: set[uuid.UUID],
                             actor: uuid.UUID | None, actor_key: str, key: str,
                             request_id: uuid.UUID):
        with self._connect() as conn:
            cur = conn.cursor()
            def create():
                self._report(cur, report_id, allowed)
                new_id = uuid.uuid4()
                row = cur.execute("""INSERT INTO investigations(id,anomaly_report_id)
                    VALUES (%s,%s) RETURNING *""", (new_id, report_id)).fetchone()
                self._audit(cur, actor, "investigation.created", "investigation",
                            new_id, None, row, request_id)
                return row
            return self._remember(cur, actor_key, "investigations.create", key,
                                  {"report_id": str(report_id)}, create)

    def patch_investigation(self, investigation_id: uuid.UUID, status: str,
                            expected_version: int, summary: str | None,
                            allowed: set[uuid.UUID], actor: uuid.UUID | None,
                            request_id: uuid.UUID):
        with self._connect() as conn:
            cur = conn.cursor()
            before = self._investigation(cur, investigation_id, allowed, True)
            if before["version"] != expected_version:
                raise Conflict("investigation version changed")
            transition("investigation", before["status"], status)
            if len(summary or "") > 2000:
                raise ValueError("summary too long")
            after = cur.execute("""UPDATE investigations SET status=%s,
                summary=COALESCE(%s,summary),version=version+1,updated_at=now()
                WHERE id=%s RETURNING *""", (status, summary, investigation_id)).fetchone()
            self._audit(cur, actor, "investigation.updated", "investigation",
                        investigation_id, before, after, request_id)
            return _jsonable(after)

    def create_task(self, investigation_id: uuid.UUID, instrument_id: uuid.UUID,
                    action_code: str, due_at: datetime | None, allowed: set[uuid.UUID],
                    actor: uuid.UUID | None, actor_key: str, key: str,
                    request_id: uuid.UUID):
        with self._connect() as conn:
            cur = conn.cursor()
            def create():
                inv = self._investigation(cur, investigation_id, allowed)
                if inv["instrument_id"] != instrument_id:
                    raise ValueError("task instrument differs from investigation report")
                if inv["status"] not in ("open", "resolved"):
                    raise ValueError("investigation must be open or resolved")
                if not action_code or len(action_code) > 80:
                    raise ValueError("invalid action code")
                cur.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s,0))",
                            (f"maintenance:{investigation_id}:{action_code}",))
                existing = cur.execute("""SELECT * FROM maintenance_tasks WHERE
                    investigation_id=%s AND action_code=%s AND
                    status IN ('proposed','approved','in_progress') FOR UPDATE""",
                    (investigation_id,action_code)).fetchone()
                if existing:
                    return existing
                new_id = uuid.uuid4()
                row = cur.execute("""INSERT INTO maintenance_tasks
                    (id,instrument_id,investigation_id,action_code,due_at)
                    VALUES (%s,%s,%s,%s,%s) RETURNING *""",
                    (new_id, instrument_id, investigation_id, action_code, due_at)).fetchone()
                self._audit(cur, actor, "maintenance_task.created", "maintenance_task",
                            new_id, None, row, request_id)
                return row
            return self._remember(cur, actor_key, "maintenance_tasks.create", key,
                                  {"investigation_id": str(investigation_id),
                                   "instrument_id": str(instrument_id),
                                   "action_code": action_code, "due_at": due_at}, create)

    def patch_task(self, task_id: uuid.UUID, status: str, expected_version: int,
                   allowed: set[uuid.UUID], actor: uuid.UUID | None,
                   request_id: uuid.UUID):
        with self._connect() as conn:
            cur = conn.cursor()
            before = self._task(cur, task_id, allowed, True)
            if before["version"] != expected_version:
                raise Conflict("task version changed")
            transition("task", before["status"], status)
            if status == "approved":
                if actor is None:
                    raise Forbidden("human operator identity required for approval")
                operator = cur.execute("SELECT factory_id FROM operators WHERE id=%s AND active",
                                       (actor,)).fetchone()
                if operator is None or operator["factory_id"] != before["factory_id"]:
                    raise Forbidden("active operator in task factory required")
            after = cur.execute("""UPDATE maintenance_tasks SET status=%s,
                approved_by=CASE WHEN %s='approved' THEN %s ELSE approved_by END,
                approved_at=CASE WHEN %s='approved' THEN now() ELSE approved_at END,
                version=version+1 WHERE id=%s RETURNING *""",
                (status, status, actor, status, task_id)).fetchone()
            self._audit(cur, actor, "maintenance_task.updated", "maintenance_task",
                        task_id, before, after, request_id)
            return _jsonable(after)

    def add_hypothesis(self, investigation_id: uuid.UUID, rank: int,
                       cause_code: str, supporting: list[str], contradicting: list[str],
                       allowed: set[uuid.UUID], actor: uuid.UUID | None,
                       request_id: uuid.UUID):
        with self._connect() as conn:
            cur = conn.cursor()
            inv = self._investigation(cur, investigation_id, allowed, True)
            if inv["status"] == "closed":
                raise ValueError("closed investigation cannot be edited")
            if rank < 1 or rank > 100 or not cause_code or len(cause_code) > 80:
                raise ValueError("invalid hypothesis")
            ids = set((inv["evidence_json"] or {}).get("evidence_ids", []))
            validate_evidence(supporting + contradicting, ids)
            new_id = uuid.uuid4()
            row = cur.execute("""INSERT INTO investigation_hypotheses
                (id,investigation_id,rank,cause_code,supporting_evidence,
                 contradicting_evidence,model_provenance)
                VALUES (%s,%s,%s,%s,%s,%s,%s) RETURNING *""",
                (new_id, investigation_id, rank, cause_code, Jsonb(supporting),
                 Jsonb(contradicting), Jsonb({"source": "human"}))).fetchone()
            self._audit(cur, actor, "hypothesis.created", "hypothesis",
                        new_id, None, row, request_id)
            return _jsonable(row)

    def get_certification(self, instrument_id: uuid.UUID, allowed: set[uuid.UUID],
                          alert_days: int = 30):
        with self._connect() as conn:
            cur = conn.cursor()
            instrument = cur.execute("SELECT factory_id FROM instruments WHERE id=%s",
                                     (instrument_id,)).fetchone()
            if instrument is None:
                raise Missing("instrument not found")
            self._scope(instrument["factory_id"], allowed)
            calibrations = cur.execute("""SELECT id,reference_id,performed_at,result,
                signed_off_at FROM calibration_events WHERE instrument_id=%s
                ORDER BY performed_at DESC LIMIT 100""", (instrument_id,)).fetchall()
            ids = [x["reference_id"] for x in calibrations]
            certificates = cur.execute("""SELECT id,metric_code,valid_from,valid_to FROM reference_artefacts
                WHERE id=ANY(%s)""", (ids,)).fetchall() if ids else []
            needed = cur.execute("""SELECT metric_code FROM instrument_reference_tolerances
              WHERE instrument_id=%s""",(instrument_id,)).fetchall()
            return aggregate_certification(calibrations, certificates,
                                           {x["metric_code"] for x in needed},
                                           datetime.now(timezone.utc), alert_days)

    def create_availability(self, operator_id: uuid.UUID, start: datetime, end: datetime,
                            allowed: set[uuid.UUID], actor: uuid.UUID | None,
                            request_id: uuid.UUID):
        validate_schedule(start, end, None)
        with self._connect() as conn:
            cur = conn.cursor()
            operator = cur.execute("SELECT factory_id,active FROM operators WHERE id=%s",
                                   (operator_id,)).fetchone()
            if operator is None or not operator["active"]:
                raise Missing("active technician not found")
            self._scope(operator["factory_id"], allowed)
            new_id = uuid.uuid4()
            row = cur.execute("""INSERT INTO technician_availability
                (id,operator_id,starts_at,ends_at) VALUES (%s,%s,%s,%s) RETURNING *""",
                (new_id, operator_id, start, end)).fetchone()
            self._audit(cur, actor, "technician_availability.created", "technician_availability",
                        new_id, None, row, request_id)
            return _jsonable(row)

    def schedule_task(self, task_id: uuid.UUID, assignee_id: uuid.UUID,
                      start: datetime, end: datetime, expected_version: int,
                      allowed: set[uuid.UUID], actor: uuid.UUID | None,
                      request_id: uuid.UUID):
        with self._connect() as conn:
            cur = conn.cursor()
            before = self._task(cur, task_id, allowed, True)
            if before["version"] != expected_version:
                raise Conflict("task version changed")
            if before["status"] != "approved":
                raise ValueError("only approved tasks may be scheduled")
            validate_schedule(start, end, before["due_at"])
            operator = cur.execute("SELECT factory_id,active FROM operators WHERE id=%s",
                                   (assignee_id,)).fetchone()
            if operator is None or not operator["active"] or operator["factory_id"] != before["factory_id"]:
                raise Forbidden("active technician in task factory required")
            available = cur.execute("""SELECT 1 FROM technician_availability
                WHERE operator_id=%s AND starts_at<=%s AND ends_at>=%s LIMIT 1""",
                (assignee_id, start, end)).fetchone()
            if not available:
                raise ValueError("technician unavailable for full appointment")
            after = cur.execute("""UPDATE maintenance_tasks SET assignee_id=%s,
                scheduled_start_at=%s,scheduled_end_at=%s,version=version+1
                WHERE id=%s RETURNING *""",
                (assignee_id, start, end, task_id)).fetchone()
            self._audit(cur, actor, "maintenance_task.scheduled", "maintenance_task",
                        task_id, before, after, request_id)
            return _jsonable(after)

    def maintenance_recommendation(self, report_id: uuid.UUID, allowed: set[uuid.UUID]):
        with self._connect() as conn:
            row = self._report(conn.cursor(), report_id, allowed)
        evidence = row["evidence_json"] if isinstance(row["evidence_json"], dict) else {}
        signals = evidence.get("signals", [])
        drift = row["classification"] == "instrument_suspected" and any(
            x in {"instrument_drift", "reference_drift", "drift_signal"} for x in signals)
        return {"report_id": str(report_id),
                "action_code": "verify_calibration" if drift else "collect_reference_readings",
                "trigger": "drift_signal" if drift else "insufficient_drift_evidence",
                "evidence_ids": evidence.get("evidence_ids", [])[:100],
                "requires_human_approval": True,
                "generated_at": datetime.now(timezone.utc).isoformat(),
                "data_through": row["data_through"].isoformat()}

    def save_agent_report(self, investigation_id: uuid.UUID, report: dict,
                          provider: str | None, allowed: set[uuid.UUID],
                          actor: uuid.UUID | None, request_id: uuid.UUID):
        with self._connect() as conn:
            cur = conn.cursor()
            inv = self._investigation(cur, investigation_id, allowed, True)
            if inv["status"] == "closed":
                raise ValueError("closed investigation cannot receive drafts")
            new_id = uuid.uuid4()
            row = cur.execute("""INSERT INTO investigation_agent_runs
                (id,investigation_id,method,report_json,model,provider,tool_call_count,
                 input_tokens,output_tokens,latency_ms,estimated_api_cost_usd)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id,created_at""",
                (new_id, investigation_id, report["method"], Jsonb(report), report["model"],
                 provider, report["tool_call_count"], report["input_tokens"],
                 report["output_tokens"], report["latency_ms"],
                 report["estimated_api_cost_usd"])).fetchone()
            self._audit(cur, actor, "agent_report.created", "agent_run",
                        new_id, None, {"method": report["method"], "model": report["model"],
                                       "investigation_id": str(investigation_id)}, request_id)
            return {"id": str(new_id), "created_at": row["created_at"].isoformat(),
                    "report": report}
