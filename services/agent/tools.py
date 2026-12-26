"""Allowlisted, read-only evidence tools bound to one incident scope."""

from __future__ import annotations

import hashlib
import math
import os
import uuid
from decimal import Decimal
from dataclasses import asdict, dataclass, replace
from datetime import datetime, timezone
from statistics import mean, stdev
from typing import Any

import psycopg
from psycopg.rows import dict_row

from services.analysis.environment import regress
from services.analysis.ewma import ewma
from services.analysis.improved import reference_residuals
from services.analysis.warehouse import AnalysisMeasurement, canonical_analysis_rows


TOOL_NAMES = (
    "instrument_history", "calibration_certification", "measurement_summary",
    "statistical_drift", "matched_part_comparison", "manufacturing_batch",
    "environmental_regression", "operator_comparison", "maintenance_history",
    "maintenance_recommendation",
)


def _time(value: str) -> datetime:
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if dt.tzinfo is None or dt.utcoffset() != timezone.utc.utcoffset(dt):
        raise ValueError("UTC timestamps required")
    return dt


@dataclass(frozen=True)
class Incident:
    report_id: str
    factory_id: str
    instrument_id: str
    metric_code: str
    start: str
    baseline_end: str
    end: str

    def __post_init__(self):
        for value in (self.report_id, self.factory_id, self.instrument_id):
            uuid.UUID(value)
        if not self.metric_code or len(self.metric_code) > 100:
            raise ValueError("metric required")
        if not (_time(self.start) < _time(self.baseline_end) < _time(self.end)):
            raise ValueError("baseline and current windows must be ordered")
        if (_time(self.end) - _time(self.start)).total_seconds() > 31 * 86400:
            raise ValueError("window exceeds 31 days")


@dataclass(frozen=True)
class Snapshot:
    incident: Incident
    instrument: dict[str, Any]
    calibrations: tuple[dict[str, Any], ...]
    certificates: tuple[dict[str, Any], ...]
    maintenance: tuple[dict[str, Any], ...]
    rows: tuple[AnalysisMeasurement, ...]
    data_through: str


def _serial(value: Any) -> Any:
    if isinstance(value, dict):
        return {key: _serial(item) for key, item in value.items()}
    if isinstance(value, (tuple, list)):
        return [_serial(item) for item in value]
    if isinstance(value, (uuid.UUID, datetime, Decimal)):
        return str(value)
    return value


def load_snapshot(incident: Incident, allowed_factories: set[str],
                  postgres_dsn: str | None = None) -> Snapshot:
    """Fixed, parameterized application queries; never accepts model SQL."""
    if allowed_factories and incident.factory_id not in allowed_factories:
        raise PermissionError("factory outside caller scope")
    dsn = postgres_dsn or os.getenv("OPTITRACE_POSTGRES_DSN", "")
    if not dsn:
        raise RuntimeError("PostgreSQL not configured")
    with psycopg.connect(dsn, row_factory=dict_row, connect_timeout=5) as conn:
        conn.execute("SET statement_timeout = '10000ms'")
        instrument = conn.execute("""SELECT id,factory_id,serial,instrument_type,status,
            installed_at FROM instruments WHERE id=%s AND factory_id=%s""",
            (incident.instrument_id, incident.factory_id)).fetchone()
        if instrument is None:
            raise LookupError("instrument not found in factory")
        factory_row = conn.execute("SELECT code FROM factories WHERE id=%s", (incident.factory_id,)).fetchone()
        # Phase 3's synthetic warehouse uses stable factory codes. Older
        # incident fixtures use UUID strings; keep that path compatible.
        warehouse_factory = factory_row["code"] if factory_row else incident.factory_id
        report = conn.execute("""SELECT id,window_start,window_end FROM anomaly_reports WHERE id=%s
            AND instrument_id=%s AND metric_code=%s""",
            (incident.report_id, incident.instrument_id, incident.metric_code)).fetchone()
        if report is None:
            raise LookupError("incident report does not match instrument and metric")
        if not (report["window_start"] <= _time(incident.baseline_end) < _time(incident.end)
                <= report["window_end"]):
            raise ValueError("current evidence window lies outside anomaly report")
        calibrations = conn.execute("""SELECT id,instrument_id,reference_id,performed_at,
            result,as_found,as_left,uncertainty,operator_id,certificate_ref,signed_off_at
            FROM calibration_events WHERE instrument_id=%s ORDER BY performed_at DESC LIMIT 100""",
            (incident.instrument_id,)).fetchall()
        certificates = conn.execute("""SELECT id,metric_code,nominal_value,uncertainty,
            valid_from,valid_to,certificate_ref FROM reference_artefacts
            WHERE metric_code=%s AND valid_to>%s AND valid_from<%s
            ORDER BY valid_to DESC LIMIT 100""",
            (incident.metric_code, _time(incident.start), _time(incident.end))).fetchall()
        maintenance = conn.execute("""SELECT id,instrument_id,investigation_id,action_code,
            status,due_at,assignee_id,approved_by,approved_at,version
            FROM maintenance_tasks WHERE instrument_id=%s
            ORDER BY due_at DESC NULLS LAST LIMIT 100""",
            (incident.instrument_id,)).fetchall()
    ch_url = os.getenv("OPTITRACE_CLICKHOUSE_URL", "http://127.0.0.1:8123/")
    rows = canonical_analysis_rows(ch_url, os.getenv("CLICKHOUSE_USER", "optitrace"),
        os.getenv("CLICKHOUSE_PASSWORD", ""), warehouse_factory,
        incident.start, incident.end, limit=20000)
    if not rows and warehouse_factory != incident.factory_id:
        rows = canonical_analysis_rows(ch_url, os.getenv("CLICKHOUSE_USER", "optitrace"),
            os.getenv("CLICKHOUSE_PASSWORD", ""), incident.factory_id,
            incident.start, incident.end, limit=20000)
    # ClickHouse's JSONEachRow DateTime64 text omits the UTC suffix even though
    # the column is declared UTC. Restore that declared zone at the adapter.
    rows = [replace(r, device_time=r.device_time + "+00:00")
            if "+" not in r.device_time and not r.device_time.endswith("Z") else r
            for r in rows]
    if len(rows) > 20000:
        raise ValueError("too many warehouse rows")
    data_through = max((r.device_time for r in rows), default=incident.start)
    return Snapshot(incident, _serial(instrument), tuple(_serial(x) for x in calibrations),
                    tuple(_serial(x) for x in certificates),
                    tuple(_serial(x) for x in maintenance), tuple(rows), data_through)


def tool_definitions() -> list[dict[str, Any]]:
    return [{"name": name,
             "description": f"Read validated {name.replace('_', ' ')} evidence for the fixed incident scope.",
             "parameters": {"type": "object", "properties": {},
                            "additionalProperties": False}} for name in TOOL_NAMES]


class ToolGateway:
    def __init__(self, snapshot: Snapshot, *, max_calls: int = 10):
        self.snapshot = snapshot
        self.max_calls = max_calls
        self.calls = 0
        self.evidence: dict[str, dict[str, Any]] = {}

    def _item(self, name: str, fact_code: str, value: Any, source_ids: list[str],
              unit: str | None = None) -> dict[str, Any]:
        digest = hashlib.sha256((name + "|" + fact_code + "|" + "|".join(source_ids)).encode()).hexdigest()[:20]
        item = {"id": f"derived:{digest}", "fact_code": fact_code, "value": _serial(value),
                "unit": unit, "source_ids": source_ids[:100]}
        self.evidence[item["id"]] = item
        return item

    def call(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        if name not in TOOL_NAMES or arguments != {}:
            raise ValueError("tool name or arguments outside allowlist")
        if self.calls >= self.max_calls:
            raise ValueError("tool call budget exhausted")
        self.calls += 1
        result = getattr(self, f"_{name}")()
        if len(result) > 20:
            raise ValueError("tool evidence limit exceeded")
        incident = self.snapshot.incident
        return {"tool": name, "scope": asdict(incident),
                "generated_at": datetime.now(timezone.utc).isoformat(),
                "data_through": self.snapshot.data_through,
                "evidence": result}

    def _instrument_rows(self, *, references: bool | None = None):
        inc = self.snapshot.incident
        return [r for r in self.snapshot.rows if r.instrument_id == inc.instrument_id
                and r.metric_code == inc.metric_code
                and (references is None or (r.reference_id is not None) == references)]

    def _instrument_history(self):
        x = self.snapshot.instrument
        return [self._item("instrument_history", "instrument_metadata",
            {k: x[k] for k in ("serial", "instrument_type", "status", "installed_at")},
            [str(x["id"])])]

    def _calibration_certification(self):
        now = _time(self.snapshot.incident.end)
        metric_ids = {str(c["id"]) for c in self.snapshot.certificates
                      if c.get("metric_code") == self.snapshot.incident.metric_code}
        signed = [c for c in self.snapshot.calibrations if c.get("signed_off_at")
                  and str(c.get("reference_id")) in metric_ids]
        latest = signed[0] if signed else None
        cert = next((c for c in self.snapshot.certificates
                     if latest and str(c["id"]) == str(latest["reference_id"])), None)
        valid = bool(latest and latest["result"] in {"pass", "adjusted"} and cert
                     and _time(cert["valid_from"]) <= now < _time(cert["valid_to"]))
        status = "certified" if valid else "uncertified_or_expired"
        sources = [str(latest["id"])] if latest else []
        if cert:
            sources.append(str(cert["id"]))
        return [self._item("calibration_certification", "certification_status",
            {"status": status, "latest_calibration_at": latest["performed_at"] if latest else None,
             "certificate_expires_at": cert["valid_to"] if cert else None,
             "uncertainty": cert["uncertainty"] if cert else None}, sources)]

    def _measurement_summary(self):
        inc = self.snapshot.incident
        rows = self._instrument_rows(references=False)
        out = []
        for label, subset in (("baseline", [r for r in rows if _time(r.device_time) < _time(inc.baseline_end)]),
                              ("current", [r for r in rows if _time(r.device_time) >= _time(inc.baseline_end)])):
            values = [r.value for r in subset]
            out.append(self._item("measurement_summary", f"{label}_measurement_summary",
                {"n": len(values), "mean": mean(values) if values else None,
                 "sd": stdev(values) if len(values) > 1 else None},
                [r.measurement_id for r in subset[:100]], subset[0].unit if subset else None))
        return out

    def _statistical_drift(self):
        inc = self.snapshot.incident
        certificates = [dict(c, unit="percent", nominal_value=c["nominal_value"])
                        for c in self.snapshot.certificates]
        events = [{"measurement_id": r.measurement_id, "instrument_id": r.instrument_id,
                   "metric_code": r.metric_code, "unit": r.unit,
                   "reference_id": r.reference_id, "device_time": r.device_time,
                   "value_decimal": r.value, "ambient_temp_c": r.ambient_temp_c}
                  for r in self._instrument_rows(references=True)]
        # Certificate units are obtained from the metric's canonical warehouse unit.
        if events:
            for cert in certificates:
                cert["unit"] = events[0]["unit"]
        residuals, rejected = reference_residuals(events, certificates)
        baseline = [r.residual for r in residuals if _time(r.device_time) < _time(inc.baseline_end)]
        current = [r.residual for r in residuals if _time(r.device_time) >= _time(inc.baseline_end)]
        status = "insufficient_evidence"
        alarm_count = 0
        trend_span = None
        mean_shift = None
        sd_ratio = None
        if len(baseline) >= 20 and len(current) >= 8:
            scale = stdev(baseline)
            if scale > 0:
                alarm_count = sum(p.alarm for p in ewma(current, mean(baseline), scale))
                n = len(current)
                x_center = (n-1)/2
                y_center = mean(current)
                sxx = sum((i-x_center)**2 for i in range(n))
                slope = sum((i-x_center)*(v-y_center) for i, v in enumerate(current))/sxx
                intercept = y_center-slope*x_center
                sse = sum((v-intercept-slope*i)**2 for i, v in enumerate(current))
                slope_se = math.sqrt(sse/(n-2)/sxx)
                trend_span = slope*(n-1)
                mean_shift = y_center-mean(baseline)
                residual_sd = math.sqrt(sse/(n-2))
                sd_ratio = residual_sd/scale
                trend = abs(trend_span) >= 0.1 and (slope_se == 0 or abs(slope) > 2.5*slope_se)
                shifted = abs(mean_shift) >= max(0.1, 3*scale/math.sqrt(n))
                if trend and alarm_count:
                    status = "drift_signal"
                elif shifted and alarm_count:
                    status = "bias_signal"
                elif sd_ratio > 2.5:
                    status = "noise_signal"
                else:
                    status = "no_drift_signal"
        return [self._item("statistical_drift", status,
            {"baseline_n": len(baseline), "current_n": len(current),
             "ewma_alarms": alarm_count, "trend_span": trend_span,
             "mean_shift": mean_shift, "detrended_sd_ratio": sd_ratio,
             "certificate_exclusions": rejected},
            [r.measurement_id for r in residuals[:100]])]

    def _matched_part_comparison(self):
        inc = self.snapshot.incident
        groups: dict[str, dict[str, AnalysisMeasurement]] = {}
        for r in self.snapshot.rows:
            if r.metric_code == inc.metric_code and r.product_id and not r.reference_id:
                groups.setdefault(r.product_id, {})[r.instrument_id] = r
        pairs = [(group[inc.instrument_id], peer) for group in groups.values()
                 if inc.instrument_id in group for key, peer in group.items()
                 if key != inc.instrument_id]
        current = [(a, b) for a, b in pairs if _time(a.device_time) >= _time(inc.baseline_end)]
        diffs = [a.value-b.value for a, b in current]
        code = "matched_peer_difference" if len(diffs) >= 8 else "insufficient_peer_pairs"
        return [self._item("matched_part_comparison", code,
            {"pairs": len(diffs), "mean_difference": mean(diffs) if diffs else None},
            [m.measurement_id for pair in current[:50] for m in pair],
            current[0][0].unit if current else None)]

    def _manufacturing_batch(self):
        inc = self.snapshot.incident
        groups: dict[str, list[AnalysisMeasurement]] = {}
        for r in self.snapshot.rows:
            if r.lot_id and r.metric_code == inc.metric_code and not r.reference_id:
                groups.setdefault(r.lot_id, []).append(r)
        ranked = sorted(groups.items(), key=lambda x: len(x[1]), reverse=True)[:10]
        control = groups.get("control", [])
        control_mean = mean(r.value for r in control) if len(control) >= 8 else None
        control_by_station = {station: mean(r.value for r in control if r.instrument_id == station)
            for station in {r.instrument_id for r in control}}
        def independent_shift(rows):
            shifts = [mean(r.value for r in rows if r.instrument_id == station)-control_by_station[station]
                for station in {r.instrument_id for r in rows} if station in control_by_station
                and sum(r.instrument_id == station for r in rows) >= 8]
            return (len(shifts) >= 2 and all(abs(x) >= 0.1 for x in shifts)
                    and all(x * shifts[0] > 0 for x in shifts[1:]))
        return [self._item("manufacturing_batch",
            "batch_shift" if control_mean is not None and lot != "control" and
            independent_shift(rows) else "batch_summary",
            {"lot_id": lot, "n": len(rows), "mean": mean(r.value for r in rows),
             "control_mean": control_mean},
            [r.measurement_id for r in rows[:50]], rows[0].unit)
            for lot, rows in ranked]

    def _environmental_regression(self):
        rows = [r for r in self._instrument_rows(references=None)
                if r.ambient_temp_c is not None]
        if len(rows) < 8 or len({r.ambient_temp_c for r in rows}) < 3:
            return [self._item("environmental_regression", "insufficient_environmental_data",
                               {"n": len(rows)}, [r.measurement_id for r in rows[:100]])]
        try:
            fit = regress([r.value for r in rows],
                          {"ambient_temp_c": [r.ambient_temp_c for r in rows]})
        except ValueError:
            return [self._item("environmental_regression", "insufficient_environmental_data",
                               {"n": len(rows)}, [r.measurement_id for r in rows[:100]])]
        return [self._item("environmental_regression", "environmental_association",
            {"n": len(rows), "coefficient_per_c": fit.coefficients[1],
             "ci95": fit.ci95[1], "p_value": fit.p_values[1],
             "limitation": "association does not establish cause"},
            [r.measurement_id for r in rows[:100]])]

    def _operator_comparison(self):
        groups: dict[str, list[AnalysisMeasurement]] = {}
        for r in self.snapshot.rows:
            if r.operator_id and r.metric_code == self.snapshot.incident.metric_code and not r.reference_id:
                groups.setdefault(r.operator_id, []).append(r)
        if len(groups) < 2:
            return [self._item("operator_comparison", "insufficient_operator_overlap",
                               {"operator_count": len(groups)}, [])]
        ranked = sorted(groups.items(), key=lambda x: len(x[1]), reverse=True)[:2]
        (a_id, a), (b_id, b) = ranked
        difference = mean(r.value for r in a)-mean(r.value for r in b)
        code = "operator_difference" if len(a) >= 8 and len(b) >= 8 and abs(difference) >= 0.1 else "no_operator_signal"
        return [self._item("operator_comparison", code,
            {"operator_a": a_id, "operator_b": b_id,
             "n_a": len(a), "n_b": len(b), "mean_difference": difference,
             "limitation": "unmatched operator cohorts may be confounded"},
            [r.measurement_id for r in (a[:50]+b[:50])])]

    def _maintenance_history(self):
        return [self._item("maintenance_history", "maintenance_event",
            {"action_code": x["action_code"], "status": x["status"],
             "due_at": x["due_at"], "approved_at": x["approved_at"]},
            [str(x["id"])]) for x in self.snapshot.maintenance[:20]]

    def _maintenance_recommendation(self):
        drift = self._statistical_drift()[0]
        action = "verify_calibration" if drift["fact_code"] == "drift_signal" else "collect_reference_readings"
        return [self._item("maintenance_recommendation", "proposed_maintenance",
            {"action_code": action, "requires_human_approval": True}, [drift["id"]])]
