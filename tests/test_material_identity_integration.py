"""Stable-content measurement identity (ClickHouse migration 005) on throwaway infrastructure.

See docs/ISOLATED_IDENTITY_TESTS.md for the commands.
"""
from __future__ import annotations

import base64
import hashlib
import os
import secrets
import socket
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from services.edge.vendors import VENDOR_A, adapt, canonical_json
from services.stream.normalize import normalize, raw_validator
from services.stream.sink import write_clickhouse
from tests.conftest import ClickHouse, docker, wait_for
from tests.test_edge import aster_record

ROOT = Path(__file__).resolve().parents[1]
KAFKA_TIME = datetime(2026, 1, 1, 0, 0, 2, tzinfo=timezone.utc)
CANONICAL, CONFLICT = (1, 0), (0, 1)
pytestmark = [pytest.mark.integration,
              pytest.mark.skipif(os.getenv("OPTITRACE_ISOLATED_INTEGRATION") != "1",
                                 reason="requires Docker and OPTITRACE_ISOLATED_INTEGRATION=1")]


def event(label: str, collected: str = "2026-01-01T00:00:01Z", **changes) -> dict:
    return adapt(VENDOR_A, dict(aster_record(), session_id=label, **changes), collected)[0]


class Ledger:
    """Build attempts with the real normalizer and compare each case with its expected views."""

    def __init__(self, warehouse: ClickHouse):
        self.warehouse, self.offset, self.cases = warehouse, 0, {}
        self.topic = "identity." + uuid.uuid4().hex[:8]
        self.validator = raw_validator(ROOT / "contracts")

    def attempt(self, source: dict, at: datetime = KAFKA_TIME, key: str | None = None) -> dict:
        self.offset += 1
        return normalize(canonical_json(source), (key or source["instrument_id"]).encode(),
                         self.topic, 0, self.offset, at, self.validator)[0]

    def add(self, name: str, rows: list[dict], expected: tuple[int, int]) -> None:
        assert name not in self.cases
        self.cases[name] = (rows, expected)

    def write(self) -> None:
        rows = [row for case, _ in self.cases.values() for row in case]
        write_clickhouse(rows, self.warehouse.url, self.warehouse.user, self.warehouse.password)

    def failures(self) -> dict:
        wrong = {}
        for name, (rows, expected) in self.cases.items():
            mid = rows[0]["measurement_id"]
            found = tuple(self.warehouse.count(view, mid) for view in
                          ("canonical_measurements_v2", "measurement_conflicts_v2"))
            attempts = int(self.warehouse.query(
                "SELECT uniqExact(attempt_id) FROM optitrace.measurement_attempts "
                f"WHERE measurement_id = toUUID('{mid}')"))
            if (found, attempts) != (expected, len(rows)):
                wrong[name] = {"found": found, "attempts": attempts,
                               "expected": expected, "expected_attempts": len(rows)}
        return wrong


@pytest.fixture
def ledger(isolated_clickhouse):
    return Ledger(isolated_clickhouse)


def altered(base: dict, label: str, **columns) -> list[dict]:
    """Two attempts of one new measurement; the second has changed ledger columns."""
    mid = str(uuid.uuid4())
    first = dict(base, measurement_id=mid, attempt_id=uuid.uuid4().hex)
    return [first, dict(first, attempt_id=uuid.uuid4().hex, **columns)]


def test_recollection_replay_and_mixed_hash_versions_stay_canonical(ledger):
    first = ledger.attempt(event("recollect"))
    again = ledger.attempt(event("recollect", "2026-03-01T09:00:00Z"), KAFKA_TIME + timedelta(days=59))
    assert first["validation_status"] == again["validation_status"] == "valid"
    assert first["payload_hash"] != again["payload_hash"]
    assert first["normalized_hash"] != again["normalized_hash"]
    ledger.add("collection time only", [first, again], CANONICAL)

    same = event("deliveries")
    ledger.add("repeated deliveries", [ledger.attempt(same, KAFKA_TIME + timedelta(hours=n))
                                       for n in range(5)], CANONICAL)
    base = ledger.attempt(event("base"))
    ledger.add("old and new hash versions", altered(
        base, "hash", payload_hash="0" * 64, normalized_hash="1" * 64), CANONICAL)
    ledger.add("mixed hash versions with a changed value", altered(
        base, "hash", payload_hash="0" * 64, normalized_hash="1" * 64,
        value_normalized="95.000000000"), CONFLICT)
    ledger.write()
    assert ledger.failures() == {}
    # The historical hash-based view hid the recollected measurement.
    assert ledger.warehouse.count("canonical_measurements_v1", first["measurement_id"]) == 0

    ledger.write()  # a replayed batch writes the same attempts again
    assert ledger.failures() == {}


def test_every_material_change_is_a_conflict(ledger):
    base = ledger.attempt(event("columns"))
    assert base["validation_status"] == "valid"
    changes = dict(
        instrument_id=str(uuid.UUID(int=77)), factory_id="F99", boot_id=str(uuid.uuid4()),
        sample_seq=999, cycle_id=str(uuid.uuid4()), device_time="2026-01-01T00:00:00.000001Z",
        product_id="PX", lot_id="LX", recipe_id="RX", operator_id=str(uuid.uuid4()),
        ambient_temp_c="21.001", metric_code="resolution", value_normalized="95.000000001",
        canonical_unit="mrad", reference_id=str(uuid.uuid4()))
    for column, value in changes.items():
        ledger.add(f"column {column} changed", altered(base, column, **{column: value}), CONFLICT)
        if base[column] is not None:
            ledger.add(f"column {column} removed", altered(base, column, **{column: None}), CONFLICT)

    # Material fields that exist only inside the raw payload.
    source = event("columns")

    def raw(**fields) -> dict:
        payload = canonical_json(dict(source, **fields))
        return {"raw_payload": base64.b64encode(payload).decode(),
                "payload_hash": hashlib.sha256(payload).hexdigest()}

    for field, value in dict(
            device_status="warning", source_vendor="other", source_hash="0" * 64,
            source_station_id="ST9", extensions={"a": 1},
            supersedes_measurement_id=str(uuid.uuid4())).items():
        ledger.add(f"raw {field} changed", altered(base, field, **raw(**{field: value})), CONFLICT)
    ledger.add("raw schema_version only", altered(base, "schema", **raw(schema_version=2)), CANONICAL)

    # The same physical source row edited before it is collected again.
    for field, value in dict(reading="95.2500", lot_id="B777", ambient_temp_c="25.5",
                             operator_id=str(uuid.uuid4()), recipe_id="R99", product_id="P9").items():
        ledger.add(f"source {field} changed", [
            ledger.attempt(event("source" + field)),
            ledger.attempt(event("source" + field, **{field: value}))], CONFLICT)
    ledger.add("recollection then changed reading", [
        ledger.attempt(event("history")), ledger.attempt(event("history", "2026-02-01T00:00:00Z")),
        ledger.attempt(event("history", reading="95.0000"))], CONFLICT)
    rejected = event("decision")
    ledger.add("rejected delivery then valid delivery", [
        ledger.attempt(rejected, key="wrong"), ledger.attempt(rejected)], CONFLICT)
    ledger.write()
    assert ledger.failures() == {}
    ledger.write()
    assert ledger.failures() == {}


def test_different_instruments_are_never_merged(ledger):
    one = ledger.attempt(event("pair"))
    two = ledger.attempt(event("pair", instrument_id=str(uuid.UUID(int=9))))
    assert one["measurement_id"] != two["measurement_id"]
    ledger.add("first instrument", [one], CANONICAL)
    ledger.add("second instrument", [two], CANONICAL)
    ledger.write()
    assert ledger.failures() == {}


@pytest.mark.skipif(os.getenv("OPTITRACE_ISOLATED_STREAM") != "1",
                    reason="requires the Spark image and OPTITRACE_ISOLATED_STREAM=1")
def test_kafka_spark_checkpoint_replay_preserves_identity():
    from confluent_kafka import Producer
    from confluent_kafka.admin import AdminClient, NewTopic

    ports = []
    holders = [socket.socket() for _ in range(2)]
    for holder in holders:
        holder.bind(("127.0.0.1", 0))
        ports.append(holder.getsockname()[1])
    for holder in holders:
        holder.close()
    suffix, password = secrets.token_hex(6), secrets.token_hex(16)
    env = {"OPTITRACE_ISOLATED_CLICKHOUSE_PORT": str(ports[0]),
           "OPTITRACE_ISOLATED_KAFKA_PORT": str(ports[1]),
           "CLICKHOUSE_USER": ClickHouse.user, "CLICKHOUSE_PASSWORD": password,
           "POSTGRES_PASSWORD": secrets.token_hex(16)}
    isolated = ROOT / "infra" / "isolated"

    def compose(*args: str, timeout: int = 360) -> str:
        return docker("compose", "-p", "optitrace_identity_" + suffix,
                      "-f", str(ROOT / "compose.yaml"), "-f", str(isolated / "compose.override.yaml"),
                      "--env-file", str(isolated / "isolated.env.example"), *args,
                      env=env, timeout=timeout)

    docker("volume", "create", "optitrace_isolated_ivy")
    try:
        compose("up", "-d", "--wait", "clickhouse", "kafka")
        warehouse = ClickHouse(f"http://127.0.0.1:{ports[0]}", password)
        wait_for(lambda: warehouse.query("SELECT 1"))
        for path in sorted((ROOT / "infra" / "clickhouse" / "migrations").glob("*.sql")):
            compose("exec", "-T", "clickhouse", "sh", "-c",
                    'clickhouse-client --user "$CLICKHOUSE_USER" --password "$CLICKHOUSE_PASSWORD" '
                    f"--multiquery < /migrations/{path.name}")
        client = {"bootstrap.servers": f"localhost:{ports[1]}", "broker.address.family": "v4"}
        topic = "identity." + suffix
        names = (topic, "measurements.normalized.v1", "measurements.invalid.v1")
        admin = AdminClient(client)  # must outlive its futures
        for future in admin.create_topics([NewTopic(n, 1, 1) for n in names]).values():
            future.result(30)

        first, again = event("stream"), event("stream", "2026-01-01T00:05:01Z")
        before, after = event("changed"), event("changed", reading="95.2500")
        producer = Producer({**client, "acks": "all"})
        for item in (first, again, first, before, after):
            producer.produce(topic, key=item["instrument_id"].encode(), value=canonical_json(item),
                             headers={"contract_version": str(item["schema_version"]).encode()})
        producer.produce(topic, key=None, value=b"{broken", headers={"contract_version": b"1"})
        assert producer.flush(30) == 0

        for _ in range(2):  # the second run resumes from the same checkpoint
            compose("--profile", "stream", "run", "--rm", "--no-deps", "-e", "STREAM_ONCE=1",
                    "-e", "RAW_TOPIC=" + topic,
                    "-e", "SPARK_CHECKPOINT_DIR=/opt/optitrace/checkpoints/" + suffix, "spark")
            assert warehouse.query(
                "SELECT count(), uniqExact(attempt_id), countIf(validation_status = 'invalid') "
                "FROM optitrace.measurement_attempts FORMAT CSV") == "6,6,1"
            assert warehouse.count("canonical_measurements_v2", first["measurement_id"]) == 1
            assert warehouse.count("measurement_conflicts_v2", first["measurement_id"]) == 0
            assert warehouse.count("canonical_measurements_v2", before["measurement_id"]) == 0
            assert warehouse.count("measurement_conflicts_v2", before["measurement_id"]) == 1
    finally:
        compose("--profile", "stream", "down", "-v")
