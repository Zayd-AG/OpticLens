"""Bounded ClickHouse reads from the global canonical v1 relation."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timezone
from urllib.parse import urlencode
from urllib.request import Request, urlopen


@dataclass(frozen=True)
class Measurement:
    measurement_id: str
    instrument_id: str
    factory_id: str
    device_time: str
    product_id: str | None
    lot_id: str | None
    metric_code: str
    value: float
    unit: str
    reference_id: str | None


def _utc(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None or parsed.utcoffset() != timezone.utc.utcoffset(parsed):
        raise ValueError("UTC timestamp required")
    return parsed


def canonical_rows(url: str, user: str, password: str, factory: str, metric: str,
                   start: str, end: str, limit: int = 10000) -> list[Measurement]:
    if not (1 <= limit <= 100000 and factory and metric and _utc(start) < _utc(end)):
        raise ValueError("invalid bounded cohort")
    # String parameters are bound by ClickHouse, not interpolated into SQL.
    query = """SELECT measurement_id, instrument_id, factory_id, device_time,
        product_id, lot_id, metric_code, value_normalized, canonical_unit, reference_id
        FROM optitrace.canonical_measurements_v2
        WHERE factory_id = {factory:String} AND metric_code = {metric:String}
          AND device_time >= parseDateTime64BestEffort({start:String})
          AND device_time < parseDateTime64BestEffort({end:String})
        ORDER BY device_time, measurement_id
        LIMIT {limit:UInt32} FORMAT JSONEachRow"""
    params = {"param_factory": factory, "param_metric": metric,
              "param_start": start, "param_end": end, "param_limit": limit + 1}
    request = Request(url + "?" + urlencode(params), data=query.encode(),
                      headers={"X-ClickHouse-User": user, "X-ClickHouse-Key": password})
    with urlopen(request, timeout=30) as response:
        raw = response.read()
    rows = [json.loads(line) for line in raw.splitlines()]
    if len(rows) > limit:
        raise ValueError("cohort exceeds row limit; narrow window")
    return [Measurement(str(r["measurement_id"]), str(r["instrument_id"]), r["factory_id"],
                        r["device_time"], r["product_id"], r["lot_id"], r["metric_code"],
                        float(r["value_normalized"]), r["canonical_unit"], r["reference_id"]) for r in rows]


@dataclass(frozen=True)
class AnalysisMeasurement:
    measurement_id: str
    instrument_id: str
    factory_id: str
    device_time: str
    product_id: str | None
    lot_id: str | None
    metric_code: str
    value: float
    unit: str
    reference_id: str | None
    operator_id: str | None
    ambient_temp_c: float | None


def canonical_analysis_rows(url: str, user: str, password: str, factory: str,
                            start: str, end: str, limit: int = 150000) -> list[AnalysisMeasurement]:
    if not (1 <= limit <= 200000 and factory and _utc(start) < _utc(end)):
        raise ValueError("invalid bounded analytical cohort")
    query = """SELECT measurement_id, instrument_id, factory_id, device_time,
        product_id, lot_id, metric_code, value_normalized, canonical_unit,
        reference_id, operator_id, ambient_temp_c
        FROM optitrace.canonical_analysis_v3
        WHERE factory_id={factory:String}
          AND device_time >= parseDateTime64BestEffort({start:String})
          AND device_time < parseDateTime64BestEffort({end:String})
        ORDER BY device_time, measurement_id
        LIMIT {limit:UInt32} FORMAT JSONEachRow"""
    params = {"param_factory": factory, "param_start": start,
              "param_end": end, "param_limit": limit + 1}
    request = Request(url + "?" + urlencode(params), data=query.encode(),
                      headers={"X-ClickHouse-User": user, "X-ClickHouse-Key": password})
    with urlopen(request, timeout=120) as response:
        raw = response.read()
    rows = [json.loads(line) for line in raw.splitlines()]
    if len(rows) > limit:
        raise ValueError("analytical cohort exceeds row limit")
    return [AnalysisMeasurement(str(r["measurement_id"]), str(r["instrument_id"]), r["factory_id"],
                                r["device_time"], r["product_id"], r["lot_id"], r["metric_code"],
                                float(r["value_normalized"]), r["canonical_unit"], r["reference_id"],
                                r["operator_id"], float(r["ambient_temp_c"]) if r["ambient_temp_c"] is not None else None)
            for r in rows]

