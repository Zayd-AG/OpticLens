"""Bounded operational reads for the local dashboard.

All warehouse SQL is fixed and uses ClickHouse typed parameters. Statistics
delegate to the Phase 3 implementations; this module does not fit new models.
"""
from __future__ import annotations

import json
import logging
import os
import threading
import time
import uuid
from dataclasses import asdict
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from http.client import HTTPException as HTTPProtocolError
from statistics import mean
from urllib.parse import urlencode
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from services.analysis.agreement import matched_agreement
from services.analysis.capability import capability
from services.analysis.forecast import ReferencePoint, forecast
from services.analysis.ewma import ewma
from services.analysis.gauge import crossed_anova
from services.analysis.improved import cusum, reference_residuals
from services.analysis.spc import fit_individuals, screen
from services.analysis.environment import regress
from .calibration import aggregate_certification
from .app import Principal, principal, repo, require
from .repository import Missing, Repository, _jsonable

router = APIRouter(prefix="/dashboard", tags=["dashboard"])
log = logging.getLogger(__name__)
_ingestion_lock = threading.Lock()
# ClickHouse error codes that mean "cannot serve now", not "the query is wrong":
# TIMEOUT_EXCEEDED, TOO_MANY_SIMULTANEOUS_QUERIES, SOCKET_TIMEOUT, NETWORK_ERROR.
_CH_UNAVAILABLE_CODES = frozenset({"159", "202", "209", "210"})


class WarehouseUnavailable(ConnectionError):
    """ClickHouse could not be reached or could not serve; the API maps this to 503.

    A query that ClickHouse rejects stays an HTTPError, so an application bug
    is still reported as 500.
    """


class Window(BaseModel):
    start: datetime
    end: datetime


def _window(start: datetime | None, end: datetime | None) -> tuple[str, str]:
    stop = end or datetime.now(timezone.utc)
    begin = start or stop - timedelta(days=30)
    if begin.tzinfo is None or stop.tzinfo is None or begin >= stop or stop - begin > timedelta(days=3660):
        raise ValueError("valid timezone-aware range of at most ten years required")
    return begin.astimezone(timezone.utc).isoformat(), stop.astimezone(timezone.utc).isoformat()


def _scope(factory_id: uuid.UUID | None, caller: Principal) -> list[str]:
    if factory_id and caller.factories and factory_id not in caller.factories:
        raise HTTPException(403, "factory outside caller scope")
    return [str(factory_id)] if factory_id else [str(x) for x in caller.factories]


def _codes(db: Repository, ids: list[str]) -> list[str]:
    if not ids:
        return []
    codes = [row["code"] for row in _pg(db,"SELECT code FROM factories WHERE id=ANY(%s::uuid[])",
                                         ([uuid.UUID(x) for x in ids],))]
    if not codes:
        raise HTTPException(403,"no registered factories in caller scope")
    return codes


def _ch(query: str, params: dict, timeout: int = 8) -> list[dict]:
    url = os.getenv("OPTITRACE_CLICKHOUSE_URL", "http://127.0.0.1:8123/")
    settings = {f"param_{key}": value for key, value in params.items()}
    settings.update({"max_execution_time": timeout, "max_result_rows": 10001,
                     "result_overflow_mode": "throw"})
    request = Request(url.rstrip("/") + "/?" + urlencode(settings),
        data=(query + " FORMAT JSONEachRow").encode(),
        headers={"X-ClickHouse-User": os.getenv("CLICKHOUSE_USER", "optitrace"),
                 "X-ClickHouse-Key": os.getenv("CLICKHOUSE_PASSWORD", "")})
    try:
        with urlopen(request, timeout=timeout + 2) as response:
            body = response.read()
    except HTTPError as exc:
        code = exc.headers.get("X-ClickHouse-Exception-Code") if exc.headers else None
        if exc.code in {502, 503, 504} or code in _CH_UNAVAILABLE_CODES:
            raise WarehouseUnavailable("analytical warehouse unavailable") from exc
        raise
    except (OSError, HTTPProtocolError) as exc:  # URLError and TimeoutError are OSErrors
        raise WarehouseUnavailable("analytical warehouse unavailable") from exc
    return [json.loads(line) for line in body.splitlines()]


def _pg(db: Repository, query: str, params: tuple = ()) -> list[dict]:
    with db._connect() as conn:
        return _jsonable(conn.execute(query, params).fetchall())


def _screening_status(db: Repository) -> dict:
    """Last automatic scan outcome, so no reports is not read as nothing found."""
    try:
        rows = _pg(db, "SELECT outcome,detail,finished_at FROM anomaly_scan_status")
    except psycopg.errors.UndefinedTable:  # migration 011 not applied
        rows = []
    return rows[0] if rows else {"outcome": "not_recorded", "detail": None, "finished_at": None}


def _where(scope: list[str], column: str = "factory_id") -> str:
    return f" AND {column} IN ({{factories:Array(String)}})" if scope else ""


class Page(BaseModel):
    items: list[dict]
    limit: int = Field(ge=1, le=500)
    offset: int = Field(ge=0)
    has_more: bool


def _page(items: list[dict], limit: int, offset: int) -> Page:
    return Page(items=items[:limit], limit=limit, offset=offset, has_more=len(items) > limit)


@router.get("/factories", response_model=Page)
def factories(limit: int = Query(25, ge=1, le=100), offset: int = Query(0, ge=0, le=10000),
              caller: Principal = Depends(principal), db: Repository = Depends(repo)):
    require(caller, "viewer")
    rows = _pg(db, "SELECT id,code,name,timezone FROM factories WHERE (%s::uuid[] IS NULL OR id=ANY(%s::uuid[])) ORDER BY code LIMIT %s OFFSET %s",
               (list(caller.factories) or None, list(caller.factories) or None, limit + 1, offset))
    return _page(rows, limit, offset)


@router.get("/overview")
def overview(factory_id: uuid.UUID | None = None, start: datetime | None = None,
             end: datetime | None = None, caller: Principal = Depends(principal),
             db: Repository = Depends(repo)):
    require(caller, "viewer")
    begin, stop = _window(start, end)
    ids = _scope(factory_id, caller)
    codes = _codes(db, ids)
    pgids = [uuid.UUID(x) for x in ids] or None
    items = _pg(db, """SELECT (SELECT count(*) FROM factories WHERE (%s::uuid[] IS NULL OR id=ANY(%s::uuid[]))) AS factories,
      (SELECT count(*) FROM instruments WHERE (%s::uuid[] IS NULL OR factory_id=ANY(%s::uuid[]))) AS instruments,
      (SELECT count(*) FROM investigations v JOIN anomaly_reports a ON a.id=v.anomaly_report_id JOIN instruments i ON i.id=a.instrument_id
       WHERE v.status IN ('draft','open') AND (%s::uuid[] IS NULL OR i.factory_id=ANY(%s::uuid[]))) AS active_investigations,
      (SELECT count(*) FROM maintenance_tasks t JOIN instruments i ON i.id=t.instrument_id
       WHERE t.status='proposed' AND (%s::uuid[] IS NULL OR i.factory_id=ANY(%s::uuid[]))) AS pending_maintenance""",
      (pgids, pgids, pgids, pgids, pgids, pgids, pgids, pgids))[0]
    health = _pg(db,"""SELECT
      count(*) FILTER (WHERE i.status='maintenance') maintenance_instruments,
      count(*) FILTER (WHERE r.valid_to<=now()) expired_certificates,
      count(*) FILTER (WHERE r.valid_to>now() AND r.valid_to<=now()+interval '30 days'
        AND c.result IN ('pass','adjusted')) upcoming_calibrations
      FROM instruments i LEFT JOIN LATERAL (
        SELECT reference_id,result FROM calibration_events WHERE instrument_id=i.id
        AND signed_off_at IS NOT NULL ORDER BY performed_at DESC LIMIT 1) c ON true
      LEFT JOIN reference_artefacts r ON r.id=c.reference_id
      WHERE (%s::uuid[] IS NULL OR i.factory_id=ANY(%s::uuid[]))""",(pgids,pgids))[0]
    quality = _pg(db,"""SELECT count(DISTINCT i.factory_id) factories_with_reviews,
      count(DISTINCT a.instrument_id) FILTER (WHERE a.classification='instrument_suspected') suspected_instruments
      FROM anomaly_reports a JOIN instruments i ON i.id=a.instrument_id
      WHERE a.window_end >=%s AND a.window_end<%s
      AND (%s::uuid[] IS NULL OR i.factory_id=ANY(%s::uuid[]))""",(begin,stop,pgids,pgids))[0]
    items.update(health)
    items.update(quality)
    anomalies = _pg(db, """SELECT id,instrument_id,metric_code,classification,window_start,window_end,serial FROM (
      SELECT a.id,a.instrument_id,a.metric_code,a.classification,a.window_start,a.window_end,i.serial,
      row_number() OVER (PARTITION BY a.classification ORDER BY a.window_end DESC,a.id) class_rank
      FROM anomaly_reports a JOIN instruments i ON i.id=a.instrument_id
      WHERE a.window_end >= %s AND a.window_end < %s AND (%s::uuid[] IS NULL OR i.factory_id=ANY(%s::uuid[]))
      ) ranked WHERE class_rank<=3 ORDER BY window_end DESC LIMIT 10""", (begin, stop, pgids, pgids))
    try:
        rows = _ch("""SELECT count() attempts, max(ingested_at) last_ingest,
          countIf(validation_status='invalid') invalid_attempts
          FROM optitrace.measurement_attempts WHERE ingested_at >= now()-interval 24 hour"""
          + _where(codes), {"factories": codes})
        ingestion = {"status": "available", **rows[0]}
    except Exception:
        ingestion = {"status": "unavailable", "attempts": None, "last_ingest": None,
                     "invalid_attempts": None}
    return {"scope": {"factory_id": str(factory_id) if factory_id else None,
                       "start": begin, "end": stop}, "operational": items,
            "recent_anomalies": anomalies, "anomaly_screening": _screening_status(db),
            "ingestion": ingestion,
            "ingestion_window": "last_24_hours", "generated_at": datetime.now(timezone.utc).isoformat()}


@router.get("/instruments", response_model=Page)
def instruments(factory_id: uuid.UUID | None = None, search: str = Query("", max_length=100),
                status: str | None = None, limit: int = Query(25, ge=1, le=100),
                offset: int = Query(0, ge=0, le=10000), caller: Principal = Depends(principal),
                db: Repository = Depends(repo)):
    require(caller, "viewer")
    ids = _scope(factory_id, caller)
    if status and status not in {"active", "maintenance", "retired"}:
        raise ValueError("invalid instrument status")
    rows = _pg(db, """SELECT i.id,i.factory_id,i.serial,i.instrument_type,i.status,i.installed_at,
      (SELECT max(performed_at) FROM calibration_events c WHERE c.instrument_id=i.id) last_calibration_at,
      (SELECT count(*) FROM anomaly_reports a WHERE a.instrument_id=i.id) anomaly_count
      FROM instruments i WHERE (%s::uuid[] IS NULL OR i.factory_id=ANY(%s::uuid[]))
      AND (%s::text IS NULL OR i.status=%s) AND i.serial ILIKE %s ORDER BY i.serial LIMIT %s OFFSET %s""",
      ([uuid.UUID(x) for x in ids] or None, [uuid.UUID(x) for x in ids] or None,
       status, status, f"%{search}%", limit + 1, offset))
    return _page(rows, limit, offset)


def _instrument(db: Repository, instrument_id: uuid.UUID, caller: Principal) -> dict:
    rows = _pg(db, "SELECT i.*,f.code factory_code FROM instruments i JOIN factories f ON f.id=i.factory_id WHERE i.id=%s", (instrument_id,))
    if not rows:
        raise Missing("instrument not found")
    Repository._scope(uuid.UUID(rows[0]["factory_id"]), set(caller.factories))
    return rows[0]


@router.get("/instruments/{instrument_id}")
def instrument_detail(instrument_id: uuid.UUID, caller: Principal = Depends(principal),
                      db: Repository = Depends(repo)):
    require(caller, "viewer")
    item = _instrument(db, instrument_id, caller)
    item["certification"] = db.get_certification(instrument_id, set(caller.factories))
    item["calibrations"] = _pg(db, """SELECT id,reference_id,performed_at,result,as_found,as_left,uncertainty,certificate_ref,signed_off_at
      FROM calibration_events WHERE instrument_id=%s ORDER BY performed_at DESC LIMIT 50""", (instrument_id,))
    item["anomalies"] = _pg(db, """SELECT id,metric_code,classification,window_start,window_end,data_through,evidence_json
      FROM anomaly_reports WHERE instrument_id=%s ORDER BY window_end DESC LIMIT 30""", (instrument_id,))
    item["maintenance"] = _pg(db, "SELECT * FROM maintenance_tasks WHERE instrument_id=%s ORDER BY due_at DESC NULLS LAST LIMIT 30", (instrument_id,))
    return item


@router.get("/instruments/{instrument_id}/measurements", response_model=Page)
def measurements(instrument_id: uuid.UUID, metric_code: str = Query(..., max_length=100),
                 start: datetime | None = None, end: datetime | None = None,
                 limit: int = Query(100, ge=1, le=500), offset: int = Query(0, ge=0, le=10000),
                 caller: Principal = Depends(principal), db: Repository = Depends(repo)):
    require(caller, "viewer")
    instrument = _instrument(db, instrument_id, caller)
    begin, stop = _window(start, end)
    rows = _ch("""SELECT measurement_id,device_time,product_id,lot_id,metric_code,value_normalized value,
      canonical_unit unit,reference_id,delivery_attempts FROM optitrace.canonical_measurements_v2
      WHERE instrument_id={instrument:UUID} AND factory_id={factory:String} AND metric_code={metric:String}
      AND device_time>=parseDateTime64BestEffort({start:String}) AND device_time<parseDateTime64BestEffort({end:String})
      ORDER BY device_time DESC,measurement_id LIMIT {limit:UInt32} OFFSET {offset:UInt32}""",
      {"instrument": str(instrument_id), "factory": instrument["factory_code"], "metric": metric_code,
       "start": begin, "end": stop, "limit": limit + 1, "offset": offset})
    return _page(rows, limit, offset)


@router.get("/batches", response_model=Page)
def batches(factory_id: uuid.UUID | None = None, limit: int = Query(25, ge=1, le=100),
            offset: int = Query(0, ge=0, le=10000), caller: Principal = Depends(principal),
            db: Repository = Depends(repo)):
    require(caller, "viewer")
    ids = _scope(factory_id, caller)
    rows = _pg(db, """SELECT b.id,b.factory_id,b.batch_code,b.recipe_id,b.started_at,b.ended_at,
      (SELECT count(*) FROM products p WHERE p.batch_id=b.id) product_count FROM manufacturing_batches b
      WHERE (%s::uuid[] IS NULL OR b.factory_id=ANY(%s::uuid[])) ORDER BY b.started_at DESC LIMIT %s OFFSET %s""",
      ([uuid.UUID(x) for x in ids] or None, [uuid.UUID(x) for x in ids] or None, limit + 1, offset))
    return _page(rows, limit, offset)


@router.get("/batches/{batch_id}/quality")
def batch_quality(batch_id: uuid.UUID, start: datetime | None = None, end: datetime | None = None,
                  caller: Principal = Depends(principal), db: Repository = Depends(repo)):
    require(caller, "viewer")
    batch = _pg(db, "SELECT * FROM manufacturing_batches WHERE id=%s", (batch_id,))
    if not batch:
        raise Missing("batch not found")
    Repository._scope(uuid.UUID(batch[0]["factory_id"]), set(caller.factories))
    begin, stop = _window(start, end)
    factory_code = _pg(db,"SELECT code FROM factories WHERE id=%s",(batch[0]["factory_id"],))[0]["code"]
    rows = _ch("""SELECT metric_code,canonical_unit unit,count() n,avg(value_normalized) mean,
      min(value_normalized) min,max(value_normalized) max,max(device_time) data_through
      FROM optitrace.canonical_measurements_v2 WHERE factory_id={factory:String} AND lot_id={lot:String}
      AND device_time>=parseDateTime64BestEffort({start:String}) AND device_time<parseDateTime64BestEffort({end:String})
      GROUP BY metric_code,canonical_unit ORDER BY metric_code LIMIT 100""",
      {"factory": factory_code, "lot": batch[0]["batch_code"], "start": begin, "end": stop})
    return {"batch": batch[0], "metrics": rows, "scope": {"start": begin, "end": stop}}


@router.get("/instruments/{instrument_id}/references")
def references(instrument_id: uuid.UUID, metric_code: str = Query(..., max_length=100),
               start: datetime | None = None, end: datetime | None = None,
               caller: Principal = Depends(principal), db: Repository = Depends(repo)):
    require(caller, "viewer")
    item = _instrument(db, instrument_id, caller)
    begin, stop = _window(start, end)
    certs = _pg(db, """SELECT r.id,r.metric_code,r.nominal_value,r.uncertainty,r.valid_from,r.valid_to,m.canonical_unit unit
       FROM reference_artefacts r JOIN metrics m ON m.code=r.metric_code WHERE r.metric_code=%s
       AND r.valid_from<%s AND r.valid_to>%s LIMIT 100""", (metric_code, stop, begin))
    rows = _ch("""SELECT measurement_id,instrument_id,metric_code,canonical_unit unit,reference_id,device_time,
      value_normalized value_decimal,ambient_temp_c FROM optitrace.canonical_analysis_v3
      WHERE instrument_id={instrument:UUID} AND factory_id={factory:String} AND metric_code={metric:String}
      AND isNotNull(reference_id) AND device_time>=parseDateTime64BestEffort({start:String})
      AND device_time<parseDateTime64BestEffort({end:String}) ORDER BY device_time DESC LIMIT 500""",
      {"instrument": str(instrument_id), "factory": item["factory_code"], "metric": metric_code,
       "start": begin, "end": stop})
    for row in rows:
        stamp = row["device_time"].replace(" ","T")
        if datetime.fromisoformat(stamp.replace("Z","+00:00")).tzinfo is None:
            row["device_time"] = stamp + "Z"
    residuals, exclusions = reference_residuals(rows, certs)
    return {"readings": rows, "residuals": [asdict(x) for x in residuals],
            "exclusions": exclusions, "certificates": certs,
            "scope": {"start": begin, "end": stop}}


@router.get("/instruments/{instrument_id}/statistics")
def statistics(instrument_id: uuid.UUID, metric_code: str = Query(..., max_length=100),
               start: datetime | None = None, end: datetime | None = None,
               caller: Principal = Depends(principal), db: Repository = Depends(repo)):
    require(caller, "viewer")
    item = _instrument(db, instrument_id, caller)
    begin, stop = _window(start, end)
    rows = _ch("""SELECT measurement_id,device_time,value_normalized value,canonical_unit unit,product_id,lot_id,
      operator_id,ambient_temp_c FROM optitrace.canonical_analysis_v3 WHERE instrument_id={instrument:UUID}
      AND factory_id={factory:String} AND metric_code={metric:String} AND isNull(reference_id)
      AND device_time>=parseDateTime64BestEffort({start:String}) AND device_time<parseDateTime64BestEffort({end:String})
      ORDER BY device_time DESC,measurement_id DESC LIMIT 1001""", {"instrument": str(instrument_id),
      "factory": item["factory_code"], "metric": metric_code, "start": begin, "end": stop})
    if len(rows) > 1000:
        return {"status":"bounded_cohort","n_at_least":len(rows),
                "reason":"more than 1000 readings; narrow the time range",
                "scope":{"start":begin,"end":stop},"control":None,"ewma":None,
                "cusum":None,"environment":None,"points":[],"limitations":["analysis refused to truncate readings"]}
    rows.reverse()
    values = [float(x["value"]) for x in rows]
    result = {"n": len(values), "unit": rows[0]["unit"] if rows else None,
              "data_through": rows[-1]["device_time"] if rows else None,
              "scope": {"start": begin, "end": stop}, "points": rows,
              "control": None, "ewma": None, "cusum": None,
              "environment": None, "limitations": []}
    report = _pg(db,"""SELECT evidence_json->>'baseline_end' baseline_end FROM anomaly_reports
      WHERE instrument_id=%s AND metric_code=%s AND evidence_json ? 'baseline_end'
      ORDER BY window_end DESC LIMIT 1""",(instrument_id,metric_code))
    cutoff = report[0]["baseline_end"] if report else None
    if cutoff:
        baseline_rows=[x for x in rows if x["device_time"].replace(" ","T") < cutoff.replace(" ","T")]
        current_rows=[x for x in rows if x["device_time"].replace(" ","T") >= cutoff.replace(" ","T")]
        baseline=[float(x["value"]) for x in baseline_rows]
        current=[float(x["value"]) for x in current_rows]
    else:
        baseline_rows,current_rows=rows[:40],rows[40:]
        baseline,current=values[:40],values[40:]
    if len(baseline) >= 20 and len(current) >= 8:
        try:
            limits = fit_individuals(baseline)
            result["control"] = {"limits": asdict(limits),
              "signals": [asdict(x) for x in screen(current, limits, previous=baseline[-1])],
              "baseline_n": len(baseline), "baseline_end": cutoff or baseline_rows[-1]["device_time"],
              "limit_kind": "statistical_control", "specification": None}
            result["ewma"] = [asdict(x) for x in ewma(current, limits.center, limits.sigma)]
            result["cusum"] = cusum(tuple(current), limits.center, limits.sigma)
        except ValueError as exc:
            result["limitations"].append(str(exc))
    else:
        result["limitations"].append("At least 20 baseline and 8 current readings required")
    paired = [(float(x["ambient_temp_c"]), float(x["value"])) for x in rows if x["ambient_temp_c"] is not None]
    if len(paired) >= 8 and len({x for x, _ in paired}) >= 3:
        result["environment"] = asdict(regress([y for _, y in paired], {"temperature_c": [x for x, _ in paired]}))
    return result


@router.get("/instruments/{instrument_id}/capability")
def process_capability(instrument_id: uuid.UUID, metric_code: str = Query(..., max_length=100),
                       start: datetime | None = None, end: datetime | None = None,
                       caller: Principal = Depends(principal), db: Repository = Depends(repo)):
    """Only use a recorded stable baseline and an effective engineering spec."""
    require(caller, "viewer")
    item = _instrument(db, instrument_id, caller)
    begin, stop = _window(start, end)
    scope = {"start": begin, "end": stop, "instrument_id": str(instrument_id),
             "metric_code": metric_code}
    rows = _ch("""SELECT measurement_id,device_time,value_normalized value,
      canonical_unit unit,recipe_id FROM optitrace.canonical_analysis_v3
      WHERE instrument_id={instrument:UUID} AND factory_id={factory:String}
      AND metric_code={metric:String} AND isNull(reference_id)
      AND device_time>=parseDateTime64BestEffort({start:String})
      AND device_time<parseDateTime64BestEffort({end:String})
      ORDER BY device_time,measurement_id LIMIT 5001""",
      {"instrument": str(instrument_id), "factory": item["factory_code"],
       "metric": metric_code, "start": begin, "end": stop})
    base = {"status": "insufficient_evidence", "n": len(rows), "unit": rows[0]["unit"] if rows else None,
            "scope": scope, "capability": None, "specification": None,
            "baseline_end": None}
    if len(rows) > 5000:
        return {**base, "reason": "cohort exceeds bounded 5000-reading analysis window"}
    recipes = {x["recipe_id"] for x in rows}
    if len(recipes) != 1 or None in recipes:
        return {**base, "reason": "one identified recipe is required"}
    recipe = next(iter(recipes))
    specs = _pg(db,"""SELECT id,revision,lower_limit,upper_limit,effective_from,effective_to
      FROM product_specifications WHERE recipe_id=%s AND metric_code=%s
      AND effective_from<=%s AND (effective_to IS NULL OR effective_to>=%s)
      ORDER BY effective_from DESC LIMIT 2""",(recipe,metric_code,begin,stop))
    if len(specs) != 1:
        return {**base, "reason": "one engineering specification effective for the entire window is required"}
    spec = specs[0]
    reports = _pg(db,"""SELECT evidence_json->>'baseline_end' baseline_end
      FROM anomaly_reports WHERE instrument_id=%s AND metric_code=%s
      AND evidence_json ? 'baseline_end' AND window_start<%s AND window_end>%s
      ORDER BY window_end DESC LIMIT 1""",(instrument_id,metric_code,stop,begin))
    if not reports or not reports[0]["baseline_end"]:
        return {**base, "specification": spec, "reason": "recorded stable baseline period unavailable"}
    cutoff = reports[0]["baseline_end"]
    baseline = [float(x["value"]) for x in rows if x["device_time"].replace(" ","T") < cutoff.replace(" ","T")]
    current = [float(x["value"]) for x in rows if x["device_time"].replace(" ","T") >= cutoff.replace(" ","T")]
    if len(current) < 8:
        return {**base,"baseline_end":cutoff,"specification":spec,
                "reason":"at least 8 readings after the stable baseline are required"}
    # The cumulative stability screen has not been validated for long windows.
    # This bounds the operational claim without changing the accepted formula.
    if len(rows) > 100:
        return {**base,"status":"unsupported_scope","baseline_end":cutoff,
                "specification":spec,
                "reason":"capability stability screening is unvalidated above 100 readings; narrow the window"}
    result = capability(current, baseline,
                        lower=float(spec["lower_limit"]) if spec["lower_limit"] is not None else None,
                        upper=float(spec["upper_limit"]) if spec["upper_limit"] is not None else None)
    return {**base, "status": result.status, "reason": result.reason,
            "baseline_end": cutoff, "specification": spec, "capability": result.asdict()}


@router.get("/instruments/{instrument_id}/forecast")
def reference_forecast(instrument_id: uuid.UUID, metric_code: str = Query(..., max_length=100),
                       horizon_steps: int = Query(5, ge=1, le=30),
                       start: datetime | None = None, end: datetime | None = None,
                       caller: Principal = Depends(principal), db: Repository = Depends(repo)):
    require(caller, "viewer")
    _instrument(db,instrument_id,caller)
    begin, stop = _window(start,end)
    tolerances = _pg(db,"""SELECT tolerance,effective_from,configured_by
      FROM instrument_reference_tolerances WHERE instrument_id=%s AND metric_code=%s
      AND effective_from<=%s""",(instrument_id,metric_code,stop))
    if not tolerances:
        return {"status":"no_configured_tolerance","reason":"no engineering calibration tolerance",
                "n":0,"scope":{"start":begin,"end":stop},"forecast":None}
    evidence = references(instrument_id,metric_code,start,end,caller,db)
    if len(evidence["readings"]) >= 500:
        return {"status":"bounded_cohort","reason":"reference cohort reaches the 500-reading query limit",
                "n":len(evidence["residuals"]),"scope":evidence["scope"],"forecast":None}
    points = [ReferencePoint(datetime.fromisoformat(x["device_time"].replace(" ","T").replace("Z","+00:00")),
                             float(x["residual"])) for x in evidence["residuals"]]
    result = forecast(points,float(tolerances[0]["tolerance"]),horizon_steps=horizon_steps)
    return {"status":result.status,"reason":result.reason,"n":result.n,
            "scope":evidence["scope"],"unit":evidence["readings"][0]["unit"] if evidence["readings"] else None,
            "tolerance":tolerances[0],"excluded_references":evidence["exclusions"],
            "forecast":result.asdict(),"classification":"forecast_only_not_confirmed_drift"}


@router.get("/instruments/{instrument_id}/gauge")
def gauge(instrument_id: uuid.UUID, metric_code: str = Query(..., max_length=100),
          start: datetime | None = None, end: datetime | None = None,
          caller: Principal = Depends(principal), db: Repository = Depends(repo)):
    require(caller, "viewer")
    item = _instrument(db, instrument_id, caller)
    begin, stop = _window(start, end)
    rows = _ch("""SELECT product_id,operator_id,value_normalized value,canonical_unit unit
      FROM optitrace.canonical_analysis_v3 WHERE instrument_id={instrument:UUID} AND factory_id={factory:String}
      AND metric_code={metric:String} AND isNotNull(product_id) AND isNotNull(operator_id) AND isNull(reference_id)
      AND device_time>=parseDateTime64BestEffort({start:String}) AND device_time<parseDateTime64BestEffort({end:String})
      ORDER BY device_time LIMIT 5001""", {"instrument": str(instrument_id), "factory": item["factory_code"],
      "metric": metric_code, "start": begin, "end": stop})
    if len(rows) > 5000:
        return {"status":"bounded_cohort","reason":"more than 5000 gauge readings; narrow the time range",
                "sample_size_at_least":len(rows),"result":None}
    try:
        result = asdict(crossed_anova([(str(x["product_id"]), str(x["operator_id"]), float(x["value"])) for x in rows]))
    except ValueError as exc:
        return {"status": "insufficient_design", "reason": str(exc), "sample_size": len(rows)}
    return {"status": "available", "result": result, "sample_size": len(rows),
            "unit": rows[0]["unit"] if rows else None}


@router.get("/instruments/{instrument_id}/agreement")
def agreement(instrument_id: uuid.UUID, peer_id: uuid.UUID, metric_code: str = Query(..., max_length=100),
              start: datetime | None = None, end: datetime | None = None,
              caller: Principal = Depends(principal), db: Repository = Depends(repo)):
    require(caller, "viewer")
    item, peer = _instrument(db, instrument_id, caller), _instrument(db, peer_id, caller)
    if instrument_id == peer_id:
        return {"status": "insufficient_peer", "reason": "matched-part agreement requires distinct canonical instruments", "n": 0, "result": None}
    if item["factory_id"] != peer["factory_id"]:
        raise ValueError("matched instruments must share a factory")
    begin, stop = _window(start, end)
    rows = _ch("""SELECT instrument_id,product_id,device_time,value_normalized value,canonical_unit unit FROM optitrace.canonical_analysis_v3
      WHERE factory_id={factory:String} AND metric_code={metric:String} AND instrument_id IN ({left:UUID},{right:UUID})
      AND isNotNull(product_id) AND isNull(reference_id) AND device_time>=parseDateTime64BestEffort({start:String})
      AND device_time<parseDateTime64BestEffort({end:String}) ORDER BY device_time LIMIT 10001""",
      {"factory": item["factory_code"], "metric": metric_code, "left": str(instrument_id),
       "right": str(peer_id), "start": begin, "end": stop})
    if len(rows) > 10000:
        return {"status":"bounded_cohort","reason":"more than 10000 agreement readings; narrow the time range",
                "sample_size_at_least":len(rows),"result":None}
    pairs: dict[str, dict[str, dict]] = {}
    for row in rows:
        pairs.setdefault(row["product_id"], {})[row["instrument_id"]] = row
    matched = []
    excluded_distant = 0
    for part in pairs.values():
        if str(instrument_id) not in part or str(peer_id) not in part:
            continue
        left, right = part[str(instrument_id)], part[str(peer_id)]
        left_at = datetime.fromisoformat(left["device_time"].replace(" ","T").replace("Z","+00:00"))
        right_at = datetime.fromisoformat(right["device_time"].replace(" ","T").replace("Z","+00:00"))
        if abs(left_at-right_at) > timedelta(hours=1):
            excluded_distant += 1
            continue
        matched.append((float(left["value"]), float(right["value"])))
    if len(matched) < 3:
        return {"status": "insufficient_pairs", "n": len(matched),
                "excluded_temporally_distant":excluded_distant,"maximum_pair_gap_minutes":60}
    return {"status": "available", "result": asdict(matched_agreement(matched)),
            "unit": rows[0]["unit"], "pairs": matched[:200],
            "excluded_temporally_distant":excluded_distant,"maximum_pair_gap_minutes":60}


@lru_cache(maxsize=64)
def _ingestion_data(begin: str, stop: str, scoped: tuple[str, ...], bucket: int) -> dict:
    """Cache a warehouse snapshot briefly; the caller coalesces concurrent reads."""
    scope = list(scoped)
    condition = _where(scope)
    try:
        rows = _ch("""SELECT count() attempts,uniqExact(attempt_id) unique_attempts,
          countIf(validation_status='invalid') invalid_attempts,
          countIf(validation_status='time_untrusted') time_untrusted_attempts,
          countIf(isNotNull(measurement_id))-uniqExactIf(measurement_id,isNotNull(measurement_id)) duplicate_deliveries,
          countIf(late_arrival=1) late_attempts,
          max(ingested_at) last_ingest FROM optitrace.measurement_attempts
          WHERE ingested_at>=parseDateTime64BestEffort({start:String}) AND ingested_at<parseDateTime64BestEffort({end:String})"""
          + condition, {"start": begin, "end": stop, "factories": scope})
        conflicts = (_ch("SELECT count() n FROM optitrace.measurement_conflicts_v2", {})[0]["n"]
                     if not scope else _ch("""SELECT count() n FROM optitrace.measurement_conflicts_v2
                       WHERE measurement_id IN (SELECT measurement_id FROM optitrace.measurement_attempts
                       WHERE factory_id IN ({factories:Array(String)}))""",{"factories":scope})[0]["n"])
        reasons = _ch("""SELECT reason,count() n FROM (SELECT arrayJoin(validation_reasons) reason
          FROM optitrace.measurement_attempts WHERE validation_status='invalid'
          AND ingested_at>=parseDateTime64BestEffort({start:String})
          AND ingested_at<parseDateTime64BestEffort({end:String})""" + condition + ") GROUP BY reason ORDER BY n DESC LIMIT 20",
          {"start":begin,"end":stop,"factories":scope})
        metadata = _ch("""SELECT count() measurements,
          countIf(isNull(operator_id)) missing_operator,
          countIf(isNull(lot_id) AND isNull(reference_id)) missing_batch,
          countIf(isNull(ambient_temp_c)) missing_environment
          FROM (SELECT any(operator_id) operator_id,any(lot_id) lot_id,
            any(reference_id) reference_id,any(ambient_temp_c) ambient_temp_c,
            any(device_time) device_time,any(factory_id) factory_id
            FROM optitrace.material_attempts_v2 WHERE measurement_id IN (
              SELECT DISTINCT measurement_id FROM optitrace.measurement_attempts
              WHERE validation_version=1 AND isNotNull(measurement_id)
              AND device_time>=parseDateTime64BestEffort({start:String})
              AND device_time<parseDateTime64BestEffort({end:String})""" + condition + """
            ) GROUP BY measurement_id
            HAVING uniqExact(material_key_v2)=1
            AND uniqExact(validation_status)=1 AND any(validation_status)='valid')
          WHERE device_time>=parseDateTime64BestEffort({start:String})
          AND device_time<parseDateTime64BestEffort({end:String})""" + condition,
          {"start":begin,"end":stop,"factories":scope})[0]
        drift = _ch("""SELECT countIf(arrayExists(x -> x IN
          ('unsupported_schema_version','missing_required_field','unexpected_null',
           'type_changed','numeric_type_changed','changed_measurement_unit',
           'renamed_field','unexpected_field','missing_measurement_unit'),validation_reasons)) incidents,
          countIf(schema_version=2 AND validation_status='valid') compatible_v2_attempts
          FROM optitrace.measurement_attempts WHERE
          ingested_at>=parseDateTime64BestEffort({start:String}) AND
          ingested_at<parseDateTime64BestEffort({end:String})""" + condition,
          {"start":begin,"end":stop,"factories":scope})[0]
        data = {"status": "available", **rows[0], "quarantine_reasons": reasons,
                "duplicate_attempts": rows[0]["attempts"] - rows[0]["unique_attempts"],
                "conflicts_global": conflicts,"metadata_completeness":metadata,
                "schema_drift":drift,"snapshot_at":datetime.now(timezone.utc).isoformat()}
    except (URLError, TimeoutError, OSError) as exc:
        log.warning("ingestion warehouse unavailable: %s",type(exc).__name__)
        raise HTTPException(503,"analytical warehouse unavailable") from exc
    return data


@router.get("/ingestion")
def ingestion(factory_id: uuid.UUID | None = None, start: datetime | None = None,
              end: datetime | None = None, caller: Principal = Depends(principal),
              db: Repository = Depends(repo)):
    require(caller, "viewer")
    # A bounded default window must share one key across concurrent requests.
    # Explicit end times retain their exact semantics.
    bucket = int(time.time() // 15)
    aligned_end = end or datetime.fromtimestamp(bucket * 15, timezone.utc)
    begin, stop = _window(start, aligned_end)
    scope = _codes(db, _scope(factory_id, caller))
    with _ingestion_lock:
        data = _ingestion_data(begin, stop, tuple(scope), bucket)
    return {"warehouse": data, "collector_backlog": {"status": "unavailable"},
            "stream_lag": {"status": "unavailable"}, "processing_failures": {"status": "unavailable"},
            "scope": {"factory_id": str(factory_id) if factory_id else None, "start": begin, "end": stop}}


@router.get("/investigations", response_model=Page)
def investigations(factory_id: uuid.UUID | None = None, limit: int = Query(25, ge=1, le=100),
                   offset: int = Query(0, ge=0, le=10000), caller: Principal = Depends(principal),
                   db: Repository = Depends(repo)):
    require(caller, "viewer")
    ids = [uuid.UUID(x) for x in _scope(factory_id, caller)] or None
    rows = _pg(db, """SELECT v.id,v.status,v.summary,v.created_at,v.updated_at,a.id anomaly_report_id,
      a.classification,a.metric_code,i.id instrument_id,i.serial FROM investigations v
      JOIN anomaly_reports a ON a.id=v.anomaly_report_id JOIN instruments i ON i.id=a.instrument_id
      WHERE (%s::uuid[] IS NULL OR i.factory_id=ANY(%s::uuid[])) ORDER BY v.updated_at DESC LIMIT %s OFFSET %s""",
      (ids, ids, limit + 1, offset))
    return _page(rows, limit, offset)


@router.get("/investigations/{investigation_id}/reports", response_model=Page)
def investigation_reports(investigation_id: uuid.UUID, limit: int = Query(20, ge=1, le=100),
                          offset: int = Query(0, ge=0, le=10000), caller: Principal = Depends(principal),
                          db: Repository = Depends(repo)):
    require(caller, "viewer")
    db.get_investigation(investigation_id, set(caller.factories))
    rows = _pg(db, """SELECT id,method,report_json,model,provider,tool_call_count,input_tokens,output_tokens,
      latency_ms,created_at FROM investigation_agent_runs WHERE investigation_id=%s
      ORDER BY created_at DESC LIMIT %s OFFSET %s""", (investigation_id, limit + 1, offset))
    return _page(rows, limit, offset)


@router.get("/maintenance", response_model=Page)
def maintenance(factory_id: uuid.UUID | None = None, limit: int = Query(25, ge=1, le=100),
                offset: int = Query(0, ge=0, le=10000), caller: Principal = Depends(principal),
                db: Repository = Depends(repo)):
    require(caller, "viewer")
    ids = [uuid.UUID(x) for x in _scope(factory_id, caller)] or None
    rows = _pg(db, """SELECT t.*,i.serial,i.factory_id FROM maintenance_tasks t JOIN instruments i ON i.id=t.instrument_id
      WHERE (%s::uuid[] IS NULL OR i.factory_id=ANY(%s::uuid[])) ORDER BY t.due_at ASC NULLS LAST LIMIT %s OFFSET %s""",
      (ids, ids, limit + 1, offset))
    return _page(rows, limit, offset)


@router.get("/calibration", response_model=Page)
def calibration(factory_id: uuid.UUID | None = None, alert_days: int = Query(30,ge=0,le=365),
                limit: int = Query(25,ge=1,le=100),offset: int = Query(0,ge=0,le=10000),
                caller: Principal = Depends(principal),db: Repository = Depends(repo)):
    require(caller,"viewer")
    ids=[uuid.UUID(x) for x in _scope(factory_id,caller)] or None
    with db._connect() as conn:
        rows=conn.execute("""SELECT i.id,i.serial,i.factory_id FROM instruments i
          WHERE (%s::uuid[] IS NULL OR i.factory_id=ANY(%s::uuid[]))
          ORDER BY i.serial,i.id LIMIT %s OFFSET %s""",
          (ids,ids,limit+1,offset)).fetchall()
        selected=[row["id"] for row in rows[:limit]]
        calibrations=conn.execute("""SELECT id,instrument_id,reference_id,performed_at,result,
          signed_off_at FROM calibration_events WHERE instrument_id=ANY(%s::uuid[])
          AND signed_off_at IS NOT NULL ORDER BY performed_at DESC""",(selected,)).fetchall() if selected else []
        certificate_ids=list({row["reference_id"] for row in calibrations})
        certificates=conn.execute("""SELECT id,metric_code,valid_from,valid_to FROM reference_artefacts
          WHERE id=ANY(%s::uuid[])""",(certificate_ids,)).fetchall() if certificate_ids else []
        needed=conn.execute("""SELECT instrument_id,metric_code FROM instrument_reference_tolerances
          WHERE instrument_id=ANY(%s::uuid[])""",(selected,)).fetchall() if selected else []
    now=datetime.now(timezone.utc)
    items=[]
    for row in rows[:limit]:
        selected_cal=[x for x in calibrations if x["instrument_id"]==row["id"]]
        selected_refs={x["reference_id"] for x in selected_cal}
        selected_certs=[x for x in certificates if x["id"] in selected_refs]
        required={x["metric_code"] for x in needed if x["instrument_id"]==row["id"]}
        result=aggregate_certification(selected_cal,selected_certs,required,now,alert_days)
        items.append({"instrument_id":str(row["id"]),"serial":row["serial"],
                      "factory_id":str(row["factory_id"]),
                      "last_calibration_at":selected_cal[0]["performed_at"].isoformat()
                      if selected_cal else None,**result})
    return Page(items=items,limit=limit,offset=offset,has_more=len(rows)>limit)


@router.get("/technicians", response_model=Page)
def technicians(factory_id: uuid.UUID | None = None, limit: int = Query(25, ge=1, le=100),
                offset: int = Query(0, ge=0, le=10000), caller: Principal = Depends(principal),
                db: Repository = Depends(repo)):
    require(caller, "viewer")
    ids = [uuid.UUID(x) for x in _scope(factory_id, caller)] or None
    rows = _pg(db, """SELECT o.id,o.operator_code,o.factory_id,o.active,a.starts_at,a.ends_at
      FROM operators o LEFT JOIN LATERAL (SELECT starts_at,ends_at FROM technician_availability
      WHERE operator_id=o.id AND ends_at>now() ORDER BY starts_at LIMIT 1) a ON true
      WHERE (%s::uuid[] IS NULL OR o.factory_id=ANY(%s::uuid[])) ORDER BY o.operator_code LIMIT %s OFFSET %s""",
      (ids, ids, limit + 1, offset))
    return _page(rows, limit, offset)


@router.get("/calibration-alerts", response_model=Page)
def calibration_alerts(factory_id: uuid.UUID | None = None,
                       limit: int = Query(25,ge=1,le=100),offset: int = Query(0,ge=0,le=10000),
                       caller: Principal = Depends(principal),db: Repository = Depends(repo)):
    require(caller,"viewer")
    ids=[uuid.UUID(x) for x in _scope(factory_id,caller)] or None
    rows=_pg(db,"""SELECT a.id,a.instrument_id,a.task_id,a.kind,a.observed_at,a.local_date,
      a.details,a.created_at,i.serial,i.factory_id FROM calibration_alerts a
      JOIN instruments i ON i.id=a.instrument_id WHERE
      (%s::uuid[] IS NULL OR i.factory_id=ANY(%s::uuid[]))
      ORDER BY a.created_at DESC,a.id LIMIT %s OFFSET %s""",(ids,ids,limit+1,offset))
    return _page(rows,limit,offset)


@router.get("/audit", response_model=Page)
def audit(factory_id: uuid.UUID | None = None, limit: int = Query(25, ge=1, le=100),
          offset: int = Query(0, ge=0, le=10000), caller: Principal = Depends(principal),
          db: Repository = Depends(repo)):
    require(caller, "viewer")
    ids = [uuid.UUID(x) for x in _scope(factory_id, caller)] or None
    # Audit entity IDs are scoped through known operational ownership before exposure.
    rows = _pg(db, """SELECT a.id,a.actor_id,a.action,a.entity_type,a.entity_id,a.at,a.request_id
      FROM audit_records a WHERE (%s::uuid[] IS NULL OR EXISTS (
        SELECT 1 FROM instruments i WHERE i.factory_id=ANY(%s::uuid[]) AND
        (i.id=a.entity_id OR EXISTS (SELECT 1 FROM maintenance_tasks t WHERE t.id=a.entity_id AND t.instrument_id=i.id)
         OR EXISTS (SELECT 1 FROM anomaly_reports r WHERE r.id=a.entity_id AND r.instrument_id=i.id)
         OR EXISTS (SELECT 1 FROM investigations v JOIN anomaly_reports r ON r.id=v.anomaly_report_id
          WHERE v.id=a.entity_id AND r.instrument_id=i.id))))
      ORDER BY a.at DESC LIMIT %s OFFSET %s""", (ids, ids, limit + 1, offset))
    return _page(rows, limit, offset)
