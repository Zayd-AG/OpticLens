"""Deterministic raw-event validation independent of Spark execution."""

from __future__ import annotations

import base64
import hashlib
import json
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from services.edge.vendors import adapt, canonical_json
from services.simulator.simulator import METRIC_BY_CODE, NAMESPACE
from services.stream.sink import CH_COLUMNS

VALIDATION_VERSION = 1  # canonical decision contract remains v1 for raw v1/v2
MAX_RAW_BYTES = 16 * 1024
LATE_AFTER = timedelta(hours=24)
FUTURE_SKEW = timedelta(minutes=5)


def _utc(value: datetime | str) -> datetime:
    if isinstance(value, str):
        value = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if not isinstance(value, datetime):
        raise TypeError("timestamp must be a datetime or ISO string")
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _iso(value: datetime) -> str:
    return _utc(value).isoformat(timespec="microseconds").replace("+00:00", "Z")


def _parsed_uuid(value: Any) -> str | None:
    try:
        return str(uuid.UUID(str(value)))
    except (ValueError, TypeError, AttributeError):
        return None


def _normalized_fields(event: dict[str, Any], value: str) -> dict[str, Any]:
    return {name: event.get(name) for name in (
        "measurement_id", "instrument_id", "factory_id", "boot_id", "sample_seq", "cycle_id",
        "device_time", "collector_time", "product_id", "lot_id", "recipe_id", "operator_id",
        "ambient_temp_c", "metric_code", "unit", "reference_id",
    )} | {"value_decimal": value}


def _normalize(raw: bytes, key: bytes | None, topic: str, partition: int, offset: int,
              kafka_time: datetime, validator: Any,
              headers: list[tuple[str, bytes]] | None = None) -> tuple[dict[str, Any], str, dict[str, Any]]:
    """Return (ClickHouse attempt, derived topic, derived event). Never drop an input offset."""
    ingested = _utc(kafka_time)
    attempt_id = f"{topic}:{partition}:{offset}"
    payload_hash = hashlib.sha256(raw).hexdigest()
    reasons: list[str] = []
    event: dict[str, Any] = {}
    if len(raw) > MAX_RAW_BYTES:
        reasons.append("oversize_payload")
    try:
        parsed = json.loads(raw.decode("utf-8"))
        if not isinstance(parsed, dict):
            reasons.append("not_json_object")
        else:
            event = parsed
    except (UnicodeDecodeError, json.JSONDecodeError, ValueError, RecursionError):
        reasons.append("malformed_json")
    source_version = event.get("schema_version")
    if headers is not None and ("contract_version", str(source_version).encode()) not in headers:
        reasons.append("header_contract_version")
    if event:
        if source_version not in (1, 2) or isinstance(source_version, bool):
            reasons.append("unsupported_schema_version")
        errors = list(validator.iter_errors(event))
        if errors:
            reasons.append("schema_invalid")
        for error in errors:
            if error.validator == "required":
                reasons.append("missing_required_field")
                if "instrument_id" in error.message:
                    reasons.append("missing_instrument_identifier")
                if "unit" in error.message:
                    reasons.append("missing_measurement_unit")
            elif error.validator == "additionalProperties":
                reasons.append("unexpected_field")
                if any(x in event for x in ("station", "sensor_id", "instrument_name")):
                    reasons.append("renamed_field")
            elif error.validator == "type":
                reasons.append("unexpected_null" if error.instance is None else "type_changed")
                if list(error.path) in (["sample_seq"], ["value_decimal"]):
                    reasons.append("numeric_type_changed")
            elif error.validator in ("enum", "const") and list(error.path) == ["unit"]:
                reasons.append("changed_measurement_unit")
    measurement_id = _parsed_uuid(event.get("measurement_id"))
    instrument_id = _parsed_uuid(event.get("instrument_id"))
    if event and measurement_id is None:
        reasons.append("invalid_measurement_id")
    if key is None or instrument_id is None or key.decode("utf-8", errors="replace") != instrument_id:
        reasons.append("key_instrument_mismatch")
    device_time = None
    collector_time = None
    if event:
        try:
            device_time = _utc(event["device_time"])
            collector_time = _utc(event["collector_time"])
        except (KeyError, ValueError, TypeError, OverflowError):
            reasons.append("invalid_timestamp")
    if device_time and not 1970 <= device_time.year <= 2200:
        reasons.append("warehouse_time_range")
        device_time = None
    if collector_time and not 1970 <= collector_time.year <= 2200:
        reasons.append("warehouse_time_range")
        collector_time = None
    if instrument_id and event.get("boot_id") is not None and isinstance(event.get("sample_seq"), int):
        boot_id = _parsed_uuid(event.get("boot_id"))
        if boot_id and measurement_id:
            expected_id = str(uuid.uuid5(NAMESPACE, f"{instrument_id}:{boot_id}:{event['sample_seq']}"))
            if expected_id != measurement_id:
                reasons.append("identity_mismatch")
    if event.get("device_status") == "error":
        reasons.append("device_error")
    if event.get("source_station_id") is not None and event.get("source_vendor") is None:
        reasons.append("unverified_station_alias")
    if event.get("recipe_id") == "REF" and event.get("reference_id") is None:
        reasons.append("missing_calibration_reference")
    if event.get("reference_id") is not None:
        if (_parsed_uuid(event.get("reference_id")) is None or event.get("product_id") is not None
                or event.get("lot_id") is not None or event.get("recipe_id") != "REF"):
            reasons.append("invalid_reference_context")
    metric_code = event.get("metric_code")
    metric = METRIC_BY_CODE.get(metric_code) if isinstance(metric_code, str) else None
    value = None
    if metric:
        try:
            value = Decimal(str(event["value_decimal"]))
            if not value.is_finite() or not Decimal(str(metric.minimum)) <= value <= Decimal(str(metric.maximum)):
                reasons.append("out_of_range")
            if event.get("unit") != metric.unit:
                reasons.append("noncanonical_unit")
        except (KeyError, InvalidOperation, TypeError):
            reasons.append("invalid_decimal")
    elif event:
        reasons.append("unknown_metric")
    if event.get("source_vendor") is not None:
        try:
            original = event["source_record"]
            raw_station = original.get("instrument_id") if event["source_vendor"] != "prism_json_v1" else original.get("instrument")
            station = event.get("source_station_id")
            if station is not None and station != raw_station:
                reasons.append("source_station_mismatch")
            resolver = ((lambda factory,vendor,alias: event["instrument_id"])
                        if station is not None else None)
            expected, source_hash = adapt(event["source_vendor"], original,
                                           event["collector_time"], resolver)
            if event.get("source_hash") != source_hash:
                reasons.append("source_hash_mismatch")
            if any(event.get(name) != expected.get(name) for name in expected):
                reasons.append("vendor_normalization_mismatch")
        except (ValueError, KeyError, TypeError, AttributeError) as exc:
            reasons.append("vendor_source_invalid")
    if device_time and device_time > ingested + FUTURE_SKEW:
        reasons.append("future_device_time")
    late = bool(device_time and ingested - device_time > LATE_AFTER)
    valid = not reasons
    normalized_hash = None
    normalized_value = None
    if valid and value is not None:
        normalized_value = format(value, "f")
        fields = _normalized_fields(event, normalized_value)
        if source_version == 2:
            fields["source_station_id"] = event.get("source_station_id")
        normalized_hash = hashlib.sha256(canonical_json(fields)).hexdigest()
    schema_version = event.get("schema_version")
    if isinstance(schema_version, bool) or not isinstance(schema_version, int) or not 0 <= schema_version <= 65535:
        schema_version = 0
    sample_seq = event.get("sample_seq")
    if isinstance(sample_seq, bool) or not isinstance(sample_seq, int) or not 0 <= sample_seq <= 2**64 - 1:
        sample_seq = None
    ambient = event.get("ambient_temp_c")
    try:
        if ambient is not None:
            ambient_value = Decimal(str(ambient))
            ambient = str(ambient_value) if ambient_value.is_finite() and abs(ambient_value) < 100000 else None
    except InvalidOperation:
        ambient = None
    row = {
        "attempt_id": attempt_id, "measurement_id": measurement_id, "payload_hash": payload_hash,
        "normalized_hash": normalized_hash, "raw_payload": base64.b64encode(raw).decode("ascii"),
        "raw_payload_encoding": "base64", "kafka_topic": topic, "kafka_partition": partition,
        "kafka_offset": offset, "kafka_ingest_time": _iso(ingested),
        "schema_version": schema_version,
        "validation_version": VALIDATION_VERSION,
        "validation_status": "valid" if valid else "invalid",
        "validation_reasons": sorted(set(reasons)), "instrument_id": instrument_id,
        "factory_id": event.get("factory_id") if isinstance(event.get("factory_id"), str) else None,
        "boot_id": _parsed_uuid(event.get("boot_id")),
        "sample_seq": sample_seq,
        "cycle_id": _parsed_uuid(event.get("cycle_id")),
        "device_time": _iso(device_time) if device_time else None,
        "collector_time": _iso(collector_time) if collector_time else None,
        "product_id": event.get("product_id") if isinstance(event.get("product_id"), str) else None,
        "lot_id": event.get("lot_id") if isinstance(event.get("lot_id"), str) else None,
        "recipe_id": event.get("recipe_id") if isinstance(event.get("recipe_id"), str) else None,
        "operator_id": _parsed_uuid(event.get("operator_id")),
        "ambient_temp_c": ambient,
        "metric_code": _safe_text(metric_code) if isinstance(metric_code, str) else None,
        "value_normalized": normalized_value, "canonical_unit": metric.unit if valid and metric else None,
        "reference_id": _parsed_uuid(event.get("reference_id")),
        "late_arrival": int(late),
    }
    if valid:
        derived_id = str(uuid.uuid5(NAMESPACE, f"normalized:{measurement_id}:1"))
        derived = {
            "schema_version": 1, "event_id": derived_id, "measurement_id": measurement_id,
            "instrument_id": instrument_id, "factory_id": event["factory_id"],
            "metric_code": metric.code, "value_decimal": normalized_value, "unit": metric.unit,
            "device_time": _iso(device_time), "collector_time": _iso(collector_time),
            "kafka_ingest_time": _iso(ingested), "late_arrival": late,
            "raw_topic": topic, "raw_partition": partition, "raw_offset": offset,
            "validation_version": 1, "payload_hash": payload_hash, "normalized_hash": normalized_hash,
        }
        if event.get("reference_id") is not None:
            derived["reference_id"] = event["reference_id"]
        return row, "measurements.normalized.v1", derived
    derived_id = str(uuid.uuid5(NAMESPACE, f"invalid:{attempt_id}:1"))
    derived = {
        "schema_version": 1, "event_id": derived_id, "attempt_id": attempt_id,
        "measurement_id": measurement_id, "instrument_id": instrument_id,
        "raw_topic": topic, "raw_partition": partition, "raw_offset": offset,
        "kafka_ingest_time": _iso(ingested), "payload_hash": payload_hash,
        "validation_version": 1, "reasons": row["validation_reasons"],
    }
    return row, "measurements.invalid.v1", derived


def _safe_text(value: str) -> str:
    """Keep the original bytes in raw_payload; make decoded columns UTF-8 safe."""
    return value.encode("utf-8", "backslashreplace").decode("utf-8")


def _quarantine(raw: bytes, topic: str, partition: int, offset: int,
                kafka_time: datetime, reason: str) -> tuple[dict[str, Any], str, dict[str, Any]]:
    attempt_id = f"{topic}:{partition}:{offset}"
    ingested = _iso(kafka_time)
    payload_hash = hashlib.sha256(raw).hexdigest()
    row = dict.fromkeys(CH_COLUMNS)
    row.update(attempt_id=attempt_id, payload_hash=payload_hash,
               raw_payload=base64.b64encode(raw).decode("ascii"),
               raw_payload_encoding="base64", kafka_topic=topic,
               kafka_partition=partition, kafka_offset=offset,
               kafka_ingest_time=ingested, schema_version=0,
               validation_version=VALIDATION_VERSION, validation_status="invalid",
               validation_reasons=[reason], late_arrival=0)
    derived = {"schema_version": 1,
               "event_id": str(uuid.uuid5(NAMESPACE, f"invalid:{attempt_id}:1")),
               "attempt_id": attempt_id, "measurement_id": None,
               "instrument_id": None, "raw_topic": topic,
               "raw_partition": partition, "raw_offset": offset,
               "kafka_ingest_time": ingested, "payload_hash": payload_hash,
               "validation_version": VALIDATION_VERSION, "reasons": [reason]}
    return row, "measurements.invalid.v1", derived


def normalize(raw: bytes | None, key: bytes | None, topic: str, partition: int,
              offset: int, kafka_time: datetime, validator: Any,
              headers: list[tuple[str, bytes]] | None = None
              ) -> tuple[dict[str, Any], str, dict[str, Any]]:
    """Quarantine a bad record without preventing later offsets in the batch."""
    if raw is None:
        return _quarantine(b"", topic, partition, offset, kafka_time, "null_kafka_value")
    try:
        row, destination, derived = _normalize(raw, key, topic, partition, offset,
                                                kafka_time, validator, headers)
        for column in ("factory_id", "product_id", "lot_id", "recipe_id", "metric_code"):
            if isinstance(row.get(column), str):
                row[column] = _safe_text(row[column])
        return row, destination, derived
    except Exception:
        # This boundary is per Kafka record. Sink failures remain outside it and
        # still fail the microbatch, preserving replay semantics.
        return _quarantine(raw, topic, partition, offset, kafka_time,
                           "normalizer_error")


def raw_validator(contract_dir: Path) -> Any:
    import jsonschema
    schemas = {version: jsonschema.Draft202012Validator(json.loads(
        (contract_dir / f"raw_measurement.v{version}.schema.json").read_text(encoding="utf-8")),
        format_checker=jsonschema.FormatChecker()) for version in (1, 2)}
    class VersionedValidator:
        def iter_errors(self, event):
            version = event.get("schema_version")
            yield from schemas[version if isinstance(version, int) and not isinstance(version, bool)
                               and version in schemas else 1].iter_errors(event)
    return VersionedValidator()
