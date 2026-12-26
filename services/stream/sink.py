"""ClickHouse wire format and bounded HTTP insertion for Spark microbatches."""

from __future__ import annotations

import base64
import urllib.error
import urllib.parse
import urllib.request

from services.edge.vendors import canonical_json

CH_COLUMNS = (
    "attempt_id", "measurement_id", "payload_hash", "normalized_hash", "raw_payload",
    "raw_payload_encoding", "kafka_topic", "kafka_partition", "kafka_offset",
    "kafka_ingest_time", "schema_version", "validation_version", "validation_status",
    "validation_reasons", "instrument_id", "factory_id", "boot_id", "sample_seq",
    "cycle_id", "device_time", "collector_time", "product_id", "lot_id", "recipe_id",
    "operator_id", "ambient_temp_c", "metric_code", "value_normalized",
    "canonical_unit", "reference_id", "late_arrival",
)
CH_TIME_COLUMNS = ("kafka_ingest_time", "device_time", "collector_time")


def clickhouse_row(row: dict) -> dict:
    """Format UTC timestamps for ClickHouse JSONEachRow without changing source values."""
    result = {name: row[name] for name in CH_COLUMNS}
    for name in CH_TIME_COLUMNS:
        if result[name] is not None:
            result[name] = result[name].replace("T", " ").removesuffix("Z")
    return result


def write_clickhouse(rows: list[dict], url: str, username: str, password: str) -> None:
    if not rows:
        return
    query = "INSERT INTO optitrace.measurement_attempts (" + ",".join(CH_COLUMNS) + ") FORMAT JSONEachRow"
    data = b"\n".join(canonical_json(clickhouse_row(row)) for row in rows) + b"\n"
    request = urllib.request.Request(url + "/?query=" + urllib.parse.quote(query), data=data, method="POST")
    token = base64.b64encode(f"{username}:{password}".encode()).decode()
    request.add_header("Authorization", "Basic " + token)
    request.add_header("Content-Type", "application/x-ndjson")
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            if response.status != 200:
                raise RuntimeError(f"ClickHouse returned HTTP {response.status}")
    except urllib.error.HTTPError as exc:
        detail = exc.read(2048).decode("utf-8", errors="replace")
        raise RuntimeError(f"ClickHouse insert returned HTTP {exc.code}: {detail}") from exc
