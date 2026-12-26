"""FastAPI boundary for local Phase 4 investigation workflow."""

from __future__ import annotations

import os
import logging
import secrets
import uuid
from dataclasses import asdict, dataclass
from datetime import datetime

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field
from starlette.exceptions import HTTPException as StarletteHTTPException

import psycopg

from .repository import Conflict, Forbidden, Missing, Repository
from .workflow import InvalidTransition, deterministic_draft
from services.agent.investigate import deterministic
from services.agent.hybrid import run_hybrid
from services.agent.providers import from_environment
from services.agent.tools import Incident, load_snapshot

app = FastAPI(title="OpticLens workflow", version="0.1.0")
log = logging.getLogger(__name__)


def _error(request: Request, status: int, code: str, message: str):
    return JSONResponse({"error": {"code": code, "message": message,
                                    "request_id": str(request.state.request_id)}}, status_code=status)


@app.exception_handler(StarletteHTTPException)
async def http_error(request: Request, exc: StarletteHTTPException):
    code = {401: "unauthorized", 403: "forbidden", 404: "not_found",
            503: "unavailable"}.get(exc.status_code, "http_error")
    return _error(request, exc.status_code, code, str(exc.detail))


@app.exception_handler(RequestValidationError)
async def validation_error(request: Request, exc: RequestValidationError):
    return _error(request, 422, "invalid_request", "request validation failed")


@dataclass(frozen=True)
class Principal:
    actor: uuid.UUID | None
    key: str
    roles: frozenset[str]
    factories: frozenset[uuid.UUID]


def principal(authorization: str | None = Header(default=None)) -> Principal:
    configured = os.getenv("OPTITRACE_API_TOKEN", "")
    if not configured:
        raise HTTPException(503, detail="API authentication not configured")
    if not authorization or not authorization.startswith("Bearer ") or not secrets.compare_digest(
        authorization[7:], configured
    ):
        raise HTTPException(401, detail="invalid bearer token")
    actor_text = os.getenv("OPTITRACE_API_ACTOR_ID", "")
    actor = uuid.UUID(actor_text) if actor_text else None
    roles = frozenset(x.strip() for x in os.getenv(
        "OPTITRACE_API_ROLES", "viewer,investigator,maintainer"
    ).split(",") if x.strip())
    factories = frozenset(uuid.UUID(x.strip()) for x in os.getenv(
        "OPTITRACE_API_FACTORY_IDS", "").split(",") if x.strip())
    return Principal(actor, str(actor) if actor else "local-admin", roles, factories)


def require(principal: Principal, role: str) -> None:
    if role not in principal.roles:
        raise Forbidden(f"{role} role required")


def repo() -> Repository:
    return Repository()


def request_id(request: Request) -> uuid.UUID:
    return request.state.request_id


@app.middleware("http")
async def trace_and_errors(request: Request, call_next):
    request.state.request_id = uuid.uuid4()
    try:
        response = await call_next(request)
    except Exception as exc:
        if isinstance(exc, Forbidden):
            status, code, message = 403, "forbidden", str(exc)
        elif isinstance(exc, Missing):
            status, code, message = 404, "not_found", str(exc)
        elif isinstance(exc, Conflict):
            status, code, message = 409, "conflict", str(exc)
        elif isinstance(exc, psycopg.errors.UniqueViolation):
            status, code, message = 409, "conflict", "unique workflow record already exists"
        elif isinstance(exc, psycopg.errors.ExclusionViolation):
            status, code, message = 409, "conflict", "technician schedule overlaps existing entry"
        elif isinstance(exc, (ValueError, InvalidTransition)):
            status, code, message = 422, "invalid_request", str(exc)
        elif isinstance(exc, (psycopg.OperationalError, psycopg.InterfaceError,
                              ConnectionError, TimeoutError)):
            status, code, message = 503, "dependency_unavailable", "workflow dependency unavailable"
            log.warning("request %s dependency failure: %s", request.state.request_id, type(exc).__name__)
        else:
            status, code, message = 500, "internal_error", "internal application error"
            log.error("request %s internal failure: %s", request.state.request_id, type(exc).__name__)
        response = JSONResponse({"error": {"code": code, "message": message,
                                            "request_id": str(request.state.request_id)}}, status_code=status)
    response.headers["X-Request-ID"] = str(request.state.request_id)
    return response


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class CreateInvestigation(StrictModel):
    anomaly_report_id: uuid.UUID


class UpdateInvestigation(StrictModel):
    status: str
    expected_version: int = Field(ge=1)
    summary: str | None = None


class CreateTask(StrictModel):
    investigation_id: uuid.UUID
    instrument_id: uuid.UUID
    action_code: str
    due_at: datetime | None = None


class UpdateTask(StrictModel):
    status: str
    expected_version: int = Field(ge=1)


class CreateHypothesis(StrictModel):
    rank: int = Field(ge=1, le=100)
    cause_code: str
    supporting_evidence: list[str] = Field(default_factory=list)
    contradicting_evidence: list[str] = Field(default_factory=list)


class CreateAvailability(StrictModel):
    operator_id: uuid.UUID
    starts_at: datetime
    ends_at: datetime


class ScheduleTask(StrictModel):
    assignee_id: uuid.UUID
    scheduled_start_at: datetime
    scheduled_end_at: datetime
    expected_version: int = Field(ge=1)


class AgentReportRequest(StrictModel):
    start: datetime
    baseline_end: datetime
    end: datetime
    method: str


@app.get("/health/live")
def live():
    return {"status": "live"}


@app.get("/health/ready")
def ready(db: Repository = Depends(repo)):
    with db._connect() as conn:
        conn.execute("SELECT 1")
    return {"status": "ready", "dependencies": {"postgres": "ready"}}


@app.get("/anomalies/{report_id}")
def report(report_id: uuid.UUID, caller: Principal = Depends(principal), db: Repository = Depends(repo)):
    require(caller, "viewer")
    return db.get_report(report_id, set(caller.factories))


@app.get("/anomalies/{report_id}/maintenance-recommendation")
def maintenance_recommendation(report_id: uuid.UUID, caller: Principal = Depends(principal),
                               db: Repository = Depends(repo)):
    require(caller, "viewer")
    return db.maintenance_recommendation(report_id, set(caller.factories))


@app.get("/instruments/{instrument_id}/certification")
def certification(instrument_id: uuid.UUID, alert_days: int = 30,
                  caller: Principal = Depends(principal), db: Repository = Depends(repo)):
    require(caller, "viewer")
    return db.get_certification(instrument_id, set(caller.factories), alert_days)


@app.post("/investigations", status_code=201)
def create_investigation(body: CreateInvestigation, request: Request,
                         idempotency_key: str = Header(min_length=1, max_length=200),
                         caller: Principal = Depends(principal), db: Repository = Depends(repo)):
    require(caller, "investigator")
    return db.create_investigation(body.anomaly_report_id, set(caller.factories),
                                   caller.actor, caller.key, idempotency_key, request_id(request))


@app.get("/investigations/{investigation_id}")
def investigation(investigation_id: uuid.UUID, caller: Principal = Depends(principal),
                  db: Repository = Depends(repo)):
    require(caller, "viewer")
    return db.get_investigation(investigation_id, set(caller.factories))


@app.patch("/investigations/{investigation_id}")
def patch_investigation(investigation_id: uuid.UUID, body: UpdateInvestigation, request: Request,
                        caller: Principal = Depends(principal), db: Repository = Depends(repo)):
    require(caller, "investigator")
    return db.patch_investigation(investigation_id, body.status, body.expected_version,
                                  body.summary, set(caller.factories), caller.actor, request_id(request))


@app.get("/investigations/{investigation_id}/deterministic-draft")
def draft(investigation_id: uuid.UUID, caller: Principal = Depends(principal),
          db: Repository = Depends(repo)):
    require(caller, "viewer")
    inv = db.get_investigation(investigation_id, set(caller.factories))
    report = db.get_report(uuid.UUID(inv["anomaly_report_id"]), set(caller.factories))
    return deterministic_draft(report)


@app.post("/investigations/{investigation_id}/agent-report", status_code=201)
def agent_report(investigation_id: uuid.UUID, body: AgentReportRequest,
                 request: Request, caller: Principal = Depends(principal),
                 db: Repository = Depends(repo)):
    require(caller, "investigator")
    if body.method not in {"deterministic_rule", "hybrid"}:
        raise ValueError("operational investigation method must preserve deterministic attribution")
    inv = db.get_investigation(investigation_id, set(caller.factories))
    report = db.get_report(uuid.UUID(inv["anomaly_report_id"]), set(caller.factories))
    incident = Incident(str(report["id"]), str(inv["factory_id"]),
        str(inv["instrument_id"]), report["metric_code"],
        body.start.isoformat(), body.baseline_end.isoformat(), body.end.isoformat())
    snapshot = load_snapshot(incident, {str(x) for x in caller.factories})
    provider = None if body.method == "deterministic_rule" else from_environment()
    if body.method == "hybrid":
        hybrid = run_hybrid(snapshot, provider)
        payload = asdict(hybrid.report)
        payload["hybrid_annotation_status"] = hybrid.annotation_status
        payload["hybrid_explanation"] = hybrid.explanation
        payload["model_override_attempt"] = hybrid.model_override_attempt
        payload["hybrid_error_type"] = hybrid.error_type
        payload["hybrid_error_message"] = hybrid.error_message
        payload["deterministic_cause_code"] = hybrid.deterministic_report.ranked_hypotheses[0]["cause_code"]
    else:
        payload = asdict(deterministic(snapshot))
    return db.save_agent_report(investigation_id, payload,
        provider.config.provider if provider else None, set(caller.factories),
        caller.actor, request_id(request))


@app.post("/investigations/{investigation_id}/hypotheses", status_code=201)
def add_hypothesis(investigation_id: uuid.UUID, body: CreateHypothesis, request: Request,
                   caller: Principal = Depends(principal), db: Repository = Depends(repo)):
    require(caller, "investigator")
    return db.add_hypothesis(investigation_id, body.rank, body.cause_code,
                             body.supporting_evidence, body.contradicting_evidence,
                             set(caller.factories), caller.actor, request_id(request))


@app.post("/maintenance-tasks", status_code=201)
def create_task(body: CreateTask, request: Request,
                idempotency_key: str = Header(min_length=1, max_length=200),
                caller: Principal = Depends(principal), db: Repository = Depends(repo)):
    require(caller, "investigator")
    return db.create_task(body.investigation_id, body.instrument_id, body.action_code,
                          body.due_at, set(caller.factories), caller.actor,
                          caller.key, idempotency_key, request_id(request))


@app.get("/maintenance-tasks/{task_id}")
def task(task_id: uuid.UUID, caller: Principal = Depends(principal), db: Repository = Depends(repo)):
    require(caller, "viewer")
    return db.get_task(task_id, set(caller.factories))


@app.patch("/maintenance-tasks/{task_id}")
def patch_task(task_id: uuid.UUID, body: UpdateTask, request: Request,
               caller: Principal = Depends(principal), db: Repository = Depends(repo)):
    require(caller, "maintainer" if body.status in {"approved", "in_progress", "completed"} else "investigator")
    return db.patch_task(task_id, body.status, body.expected_version,
                         set(caller.factories), caller.actor, request_id(request))


@app.post("/technician-availability", status_code=201)
def create_availability(body: CreateAvailability, request: Request,
                        caller: Principal = Depends(principal), db: Repository = Depends(repo)):
    require(caller, "maintainer")
    return db.create_availability(body.operator_id, body.starts_at, body.ends_at,
                                  set(caller.factories), caller.actor, request_id(request))


@app.patch("/maintenance-tasks/{task_id}/schedule")
def schedule_task(task_id: uuid.UUID, body: ScheduleTask, request: Request,
                  caller: Principal = Depends(principal), db: Repository = Depends(repo)):
    require(caller, "maintainer")
    return db.schedule_task(task_id, body.assignee_id, body.scheduled_start_at,
                            body.scheduled_end_at, body.expected_version,
                            set(caller.factories), caller.actor, request_id(request))


# Import after the shared auth and error boundary are defined.
from .dashboard import router as dashboard_router  # noqa: E402
from .jobs import router as jobs_router  # noqa: E402

app.include_router(dashboard_router)
app.include_router(jobs_router)
