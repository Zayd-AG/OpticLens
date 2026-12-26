"""Explicit vendor adapters; source identity never depends on a file path."""

from __future__ import annotations

import hashlib
import json
import math
import uuid
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_EVEN
from typing import Any, Callable

from services.simulator.simulator import NAMESPACE

VENDOR_A = "aster_csv_v1"
VENDOR_B = "prism_json_v1"
VENDOR_REFERENCE = "certified_reference_json_v1"
SOURCE_FIELDS_A = (
    "factory_id", "instrument_id", "session_id", "sample_seq", "cycle_id",
    "device_time", "product_id", "lot_id", "recipe_id", "operator_id",
    "metric_code", "reading", "unit", "ambient_temp_c",
)
UNIT_MAP = {
    ("optical_transmission", "percent"): (Decimal("1"), "percent"),
    ("optical_transmission", "fraction"): (Decimal("100"), "percent"),
    ("alignment_error", "mrad"): (Decimal("1"), "mrad"),
    ("alignment_error", "degree"): (Decimal("17.453292519943295"), "mrad"),
    ("resolution", "lp/mm"): (Decimal("1"), "lp/mm"),
    ("resolution", "cycles/mm"): (Decimal("1"), "lp/mm"),
}


def canonical_json(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
                      allow_nan=False).encode("utf-8")


def _uuid(value: Any, field: str) -> str:
    try:
        return str(uuid.UUID(str(value)))
    except (ValueError, TypeError, AttributeError) as exc:
        raise ValueError(f"{field} must be a UUID") from exc


def _time(value: Any) -> str:
    if not isinstance(value, str):
        raise ValueError("device_time must be an RFC 3339 UTC string")
    try:
        result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError("invalid device_time") from exc
    if result.tzinfo is None or result.utcoffset().total_seconds() != 0:
        raise ValueError("device_time must be UTC")
    return result.astimezone(timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z")


def _decimal(value: Any, field: str) -> Decimal:
    if not isinstance(value, str):
        raise ValueError(f"{field} must be a decimal string")
    try:
        result = Decimal(value)
    except InvalidOperation as exc:
        raise ValueError(f"{field} must be a decimal string") from exc
    if not result.is_finite():
        raise ValueError(f"{field} must be finite")
    return result


def normalize_value(metric: str, reading: Any, unit: str) -> tuple[str, str]:
    mapping = UNIT_MAP.get((metric, unit))
    if mapping is None:
        raise ValueError(f"unsupported metric/unit: {metric}/{unit}")
    value = _decimal(reading, "reading") * mapping[0]
    # Versioned conversion rule: round to the warehouse scale with half-even rounding.
    try:
        value = value.quantize(Decimal("0.000000001"), rounding=ROUND_HALF_EVEN)
    except InvalidOperation as exc:
        raise ValueError("converted reading exceeds decimal precision") from exc
    if not math.isfinite(float(value)):
        raise ValueError("converted reading is not finite")
    return format(value, "f"), mapping[1]


def source_fields(vendor: str, source: dict[str, Any]) -> dict[str, Any]:
    if vendor == VENDOR_A:
        optional = {"operator_id", "lot_id", "ambient_temp_c"}
        missing = [name for name in SOURCE_FIELDS_A if name not in source and name not in optional]
        if missing:
            raise ValueError(f"missing Aster fields: {','.join(missing)}")
        if set(source) - set(SOURCE_FIELDS_A) - {"firmware_revision"}:
            raise ValueError("unexpected Aster fields")
        return dict(source)
    if vendor == VENDOR_B:
        expected = {"factory", "instrument", "boot", "sequence", "cycle", "timestamp",
                    "part", "batch", "recipe", "operator", "measurement", "temperature_c"}
        optional = {"batch", "operator", "temperature_c"}
        if (expected - optional) - set(source) or set(source) - expected - {"firmware_revision"}:
            raise ValueError("Prism fields must match documented schema")
        if not isinstance(source["measurement"], dict) or set(source["measurement"]) != {"kind", "value", "unit"}:
            raise ValueError("Prism measurement must contain kind, value and unit")
        return dict(source)
    if vendor == VENDOR_REFERENCE:
        expected = {"factory_id", "instrument_id", "boot_id", "sample_seq", "cycle_id",
                    "device_time", "reference_id", "operator_id", "metric_code", "reading",
                    "unit", "ambient_temp_c"}
        optional = {"operator_id", "ambient_temp_c"}
        if (expected - optional) - set(source) or set(source) - expected - {"firmware_revision"}:
            raise ValueError("reference source fields do not match certified_reference_json_v1")
        return dict(source)
    raise ValueError(f"unsupported vendor: {vendor}")


def _optional_uuid(value: Any, field: str) -> str | None:
    return None if value is None or value == "" else _uuid(value, field)


def _optional_temp(value: Any) -> str | None:
    return None if value is None or value == "" else format(
        _decimal(value, "ambient_temp_c").quantize(Decimal("0.001"), rounding=ROUND_HALF_EVEN), ".3f")


def adapt(vendor: str, source: dict[str, Any], collector_time: str,
          resolve_alias: Callable[[str,str,str],str] | None = None) -> tuple[dict[str, Any], str]:
    source = source_fields(vendor, source)
    source_hash = hashlib.sha256(canonical_json(source)).hexdigest()
    factory = source.get("factory_id") if vendor != VENDOR_B else source.get("factory")
    raw_instrument = source.get("instrument_id") if vendor != VENDOR_B else source.get("instrument")
    if raw_instrument is None or raw_instrument == "":
        raise ValueError("missing_instrument_identifier")
    try:
        instrument_id = _uuid(raw_instrument, "instrument_id")
        source_station_id = None
    except ValueError:
        if resolve_alias is None:
            raise ValueError("unknown_station_alias")
        instrument_id = _uuid(resolve_alias(str(factory), vendor, str(raw_instrument)), "resolved instrument_id")
        source_station_id = str(raw_instrument)
    if vendor == VENDOR_A:
        if not str(source["session_id"]).strip():
            raise ValueError("session_id must be nonempty")
        boot_id = str(uuid.uuid5(NAMESPACE, f"aster:{instrument_id}:{source['session_id']}"))
        sequence = source["sample_seq"]
        metric = source["metric_code"]
        reading = source["reading"]
        unit = source["unit"]
        event_fields = {
            "factory_id": source["factory_id"], "cycle_id": _uuid(source["cycle_id"], "cycle_id"),
            "device_time": _time(source["device_time"]), "product_id": source["product_id"],
            "lot_id": source.get("lot_id") or None, "recipe_id": source["recipe_id"],
            "operator_id": _optional_uuid(source.get("operator_id"), "operator_id"),
            "ambient_temp_c": _optional_temp(source.get("ambient_temp_c")),
        }
    elif vendor == VENDOR_B:
        boot_id = _uuid(source["boot"], "boot")
        sequence = source["sequence"]
        metric = {"transmission": "optical_transmission", "alignment": "alignment_error",
                  "resolving_power": "resolution"}.get(source["measurement"]["kind"])
        reading = source["measurement"]["value"]
        unit = source["measurement"]["unit"]
        event_fields = {
            "factory_id": source["factory"], "cycle_id": _uuid(source["cycle"], "cycle"),
            "device_time": _time(source["timestamp"]), "product_id": source["part"],
            "lot_id": source.get("batch") or None, "recipe_id": source["recipe"],
            "operator_id": _optional_uuid(source.get("operator"), "operator"),
            "ambient_temp_c": _optional_temp(source.get("temperature_c")),
        }
    else:
        boot_id = _uuid(source["boot_id"], "boot_id")
        sequence = source["sample_seq"]
        metric = source["metric_code"]
        reading = source["reading"]
        unit = source["unit"]
        event_fields = {
            "factory_id": source["factory_id"], "cycle_id": _uuid(source["cycle_id"], "cycle_id"),
            "device_time": _time(source["device_time"]), "product_id": None, "lot_id": None,
            "recipe_id": "REF", "reference_id": _uuid(source["reference_id"], "reference_id"),
            "operator_id": _optional_uuid(source.get("operator_id"), "operator_id"),
            "ambient_temp_c": _optional_temp(source.get("ambient_temp_c")),
        }
    if isinstance(sequence, bool) or not str(sequence).isdigit() or int(sequence) < 0:
        raise ValueError("sample sequence must be a nonnegative integer")
    sequence = int(sequence)
    normalized_value, canonical_unit = normalize_value(metric, reading, unit)
    measurement_id = str(uuid.uuid5(NAMESPACE, f"{instrument_id}:{boot_id}:{sequence}"))
    optional_missing = (event_fields.get("operator_id") is None or
                        event_fields.get("ambient_temp_c") is None or
                        (vendor != VENDOR_REFERENCE and event_fields.get("lot_id") is None))
    event = {
        "schema_version": 2 if source_station_id or optional_missing or "firmware_revision" in source else 1,
        "measurement_id": measurement_id,
        "instrument_id": instrument_id, "boot_id": boot_id, "sample_seq": sequence,
        "collector_time": collector_time,
        "metric_code": metric, "value_decimal": normalized_value, "unit": canonical_unit,
        "device_status": "ok", "reference_id": None, "supersedes_measurement_id": None,
        "source_vendor": vendor, "source_record": source, "source_hash": source_hash,
        **event_fields,
    }
    if source_station_id:
        event["source_station_id"] = source_station_id
    if "firmware_revision" in source:
        event["extensions"] = {"firmware_revision": source["firmware_revision"]}
    return event, source_hash
