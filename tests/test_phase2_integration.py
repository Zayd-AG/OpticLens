"""Opt-in, destructive local-stack fault test. Run with OPTITRACE_PHASE2_INTEGRATION=1."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.parse
import urllib.request
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from confluent_kafka import Consumer, Producer
from confluent_kafka.admin import AdminClient, NewTopic
import jsonschema

from services.edge.collector import EdgeStore, publish_due
from services.edge.vendors import VENDOR_A, adapt, canonical_json
from tests.test_edge import aster_record


pytestmark = [pytest.mark.integration,
              pytest.mark.skipif(os.environ.get("OPTITRACE_PHASE2_INTEGRATION") != "1",
                                 reason="requires real local Docker stack and explicit opt-in")]
ROOT = Path(__file__).resolve().parents[1]
DOCKER = os.environ.get("OPTITRACE_DOCKER", "docker")
BOOTSTRAP = "localhost:19092"


def compose(*args: str, expect: int = 0, timeout: int = 240) -> subprocess.CompletedProcess[str]:
    result = subprocess.run([DOCKER, "compose", *args], cwd=ROOT, text=True,
                            capture_output=True, timeout=timeout)
    if expect == 0 and result.returncode != 0:
        raise AssertionError(f"compose {' '.join(args)} failed: {result.stderr[-2500:]}")
    if expect != 0 and result.returncode == 0:
        raise AssertionError(f"compose {' '.join(args)} unexpectedly succeeded")
    return result


def spark(topic: str, checkpoint: str, *, crash: bool = False, expect: int = 0) -> float:
    started = time.monotonic()
    args = ["--profile", "stream", "run", "--rm", "--no-deps", "-e", "STREAM_ONCE=1",
            "-e", f"RAW_TOPIC={topic}", "-e", f"SPARK_CHECKPOINT_DIR=/opt/optitrace/checkpoints/{checkpoint}"]
    if crash:
        args += ["-e", "OPTITRACE_TEST_CRASH_AFTER_CH=1"]
    args.append("spark")
    result = compose(*args, expect=expect, timeout=300)
    return time.monotonic() - started


def ch_query(sql: str) -> str:
    env = {}
    for line in (ROOT / ".env").read_text(encoding="utf-8").splitlines():
        if "=" in line and not line.lstrip().startswith("#"):
            key, value = line.split("=", 1)
            env[key] = value.strip().strip('"')
    url = "http://localhost:8123/?query=" + urllib.parse.quote(sql)
    request = urllib.request.Request(url)
    import base64
    token = base64.b64encode(f"{env['CLICKHOUSE_USER']}:{env['CLICKHOUSE_PASSWORD']}".encode()).decode()
    request.add_header("Authorization", "Basic " + token)
    with urllib.request.urlopen(request, timeout=30) as response:
        return response.read().decode().strip()


def raw_event(sequence: int, session: str, *, device_time: datetime | None = None) -> tuple[dict, bytes]:
    source = aster_record(str(sequence))
    source["session_id"] = session
    source["device_time"] = (device_time or datetime.now(timezone.utc) - timedelta(seconds=5)).isoformat().replace("+00:00", "Z")
    event, _ = adapt(VENDOR_A, source, datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"))
    return source, canonical_json(event)


def kafka_send(topic: str, key: bytes, value: bytes) -> None:
    errors = []
    producer = Producer({"bootstrap.servers": BOOTSTRAP, "broker.address.family": "v4",
                         "acks": "all", "enable.idempotence": True})
    producer.produce(topic, key=key, value=value, headers={"contract_version": b"1"},
                     on_delivery=lambda error, message: errors.append(str(error)) if error else None)
    assert producer.flush(20) == 0
    assert not errors


def derived_counts(topic: str, expected_normalized: int, expected_invalid: int) -> tuple[int, int]:
    schemas = {
        name: jsonschema.Draft202012Validator(
            json.loads((ROOT / "contracts" / f"{name}.v1.schema.json").read_text(encoding="utf-8")),
            format_checker=jsonschema.FormatChecker())
        for name in ("normalized_measurement", "invalid_measurement")
    }
    consumer = Consumer({"bootstrap.servers": BOOTSTRAP, "broker.address.family": "v4",
                         "group.id": f"optitrace_phase2_{uuid.uuid4().hex}",
                         "auto.offset.reset": "earliest", "enable.auto.commit": False})
    consumer.subscribe(["measurements.normalized.v1", "measurements.invalid.v1"])
    seen = {"measurements.normalized.v1": set(), "measurements.invalid.v1": set()}
    deadline = time.monotonic() + 40
    try:
        while time.monotonic() < deadline:
            message = consumer.poll(1)
            if message is None:
                continue
            assert message.error() is None, message.error()
            payload = json.loads(message.value())
            if payload.get("raw_topic") != topic:
                continue
            name = "normalized_measurement" if message.topic() == "measurements.normalized.v1" else "invalid_measurement"
            schemas[name].validate(payload)
            seen[message.topic()].add((payload["raw_partition"], payload["raw_offset"]))
            if (len(seen["measurements.normalized.v1"]) >= expected_normalized
                    and len(seen["measurements.invalid.v1"]) >= expected_invalid):
                break
    finally:
        consumer.close()
    return len(seen["measurements.normalized.v1"]), len(seen["measurements.invalid.v1"])


def test_real_fault_recovery_and_reconciliation() -> None:
    run_id = uuid.uuid4().hex[:12]
    topic = f"optitrace.phase2.{run_id}"
    checkpoint = f"phase2_{run_id}"
    admin = AdminClient({"bootstrap.servers": BOOTSTRAP, "broker.address.family": "v4"})
    admin.create_topics([NewTopic(topic, 3, 1)])[topic].result(30)
    metrics: dict[str, float | int | str] = {"topic": topic}
    with tempfile.TemporaryDirectory(prefix="optitrace_phase2_") as temp:
        db = Path(temp) / "edge.db"
        first, first_raw = raw_event(100001, run_id)
        second, second_raw = raw_event(100002, run_id)
        third, third_raw = raw_event(100003, run_id)
        late, late_raw = raw_event(100004, run_id, device_time=datetime.now(timezone.utc) - timedelta(days=3))
        # Process terminates after SQLite commit, before it can publish.
        code = ("import os; from pathlib import Path; from services.edge.collector import EdgeStore; "
                "from services.edge.vendors import VENDOR_A; import json; "
                "s=EdgeStore(Path(os.environ['EDGE_DB'])); "
                "s.ingest(VENDOR_A,json.loads(os.environ['SOURCE']),'fixture.csv',2); os._exit(41)")
        env = dict(os.environ, EDGE_DB=str(db), SOURCE=json.dumps(first))
        crashed = subprocess.run([sys.executable, "-c", code], cwd=ROOT, env=env, timeout=15)
        assert crashed.returncode == 41
        store = EdgeStore(db)
        assert store.counts().get("pending") == 1
        first_raw = store.due(1)[0][2]

        # Connection failure leaves the SQLite row pending with bounded retry.
        start = time.monotonic()
        result = publish_due(store, "localhost:19999", timeout=2, topic=topic)
        metrics["offline_failure_detection_seconds"] = time.monotonic() - start
        assert result["acked"] == 0 and store.counts().get("pending") == 1
        store.connection.execute("UPDATE outbox SET next_attempt_at=0")
        start = time.monotonic()
        assert publish_due(store, BOOTSTRAP, topic=topic)["acked"] == 1
        metrics["offline_replay_ack_seconds"] = time.monotonic() - start
        assert store.counts().get("acked") == 1

        # Broker accepts the second event; callback deliberately kills collector before SQLite update.
        store.ingest(VENDOR_A, second, "fixture.csv", 3)
        store.close()
        crash_code = ("import os; from pathlib import Path; "
                      "from services.edge.collector import EdgeStore,publish_due; "
                      "s=EdgeStore(Path(os.environ['EDGE_DB'])); "
                      "publish_due(s,os.environ['KAFKA'],topic=os.environ['TOPIC'],crash_after_ack=True)")
        env = dict(os.environ, EDGE_DB=str(db), KAFKA=BOOTSTRAP, TOPIC=topic)
        crashed = subprocess.run([sys.executable, "-c", crash_code], cwd=ROOT, env=env, timeout=30)
        assert crashed.returncode == 42
        store = EdgeStore(db)
        assert store.counts().get("pending") == 1
        assert publish_due(store, BOOTSTRAP, topic=topic)["acked"] == 1
        store.ingest(VENDOR_A, third, "fixture.csv", 4)
        assert publish_due(store, BOOTSTRAP, topic=topic)["acked"] == 1
        store.close()

        instrument_key = json.loads(first_raw)["instrument_id"].encode()
        kafka_send(topic, instrument_key, first_raw)  # byte-identical replay
        kafka_send(topic, instrument_key, late_raw)
        kafka_send(topic, instrument_key, b"{invalid-json")
        # An external sink write succeeds, then Spark dies before checkpoint commit.
        metrics["spark_crash_seconds"] = spark(topic, checkpoint, crash=True, expect=1)
        metrics["spark_restart_recovery_seconds"] = spark(topic, checkpoint)

        escaped = topic.replace("'", "''")
        def counts() -> tuple[int, int, int, int, int]:
            values = ch_query(
                "SELECT count(), countDistinct(attempt_id), "
                "countIf(validation_status='valid'), countIf(validation_status='invalid'), "
                "countIf(late_arrival=1) FROM optitrace.measurement_attempts "
                f"WHERE kafka_topic='{escaped}' FORMAT TabSeparated")
            return tuple(map(int, values.split("\t")))

        physical, distinct_attempts, valid_attempts, invalid_attempts, late_attempts = counts()
        assert distinct_attempts == 7  # first, second twice, third, replay, late, malformed
        assert physical >= 14  # same seven offsets replay after pre-checkpoint crash
        assert invalid_attempts >= 2 and late_attempts >= 2
        assert int(ch_query("SELECT count() FROM optitrace.canonical_measurements_v1 "
                            f"WHERE measurement_id IN (SELECT measurement_id FROM optitrace.measurement_attempts WHERE kafka_topic='{escaped}')")) == 4
        assert int(ch_query("SELECT count() FROM optitrace.measurement_conflicts_v1 "
                            f"WHERE measurement_id IN (SELECT measurement_id FROM optitrace.measurement_attempts WHERE kafka_topic='{escaped}')")) == 0
        assert int(ch_query("SELECT count() FROM optitrace.invalid_attempts_v1 "
                            f"WHERE startsWith(attempt_id, '{escaped}:')")) == 1
        assert derived_counts(topic, 6, 1) == (6, 1)

        # Stop the real sink, publish one more event, then verify the failed microbatch replays.
        fifth, fifth_raw = raw_event(100005, run_id)
        kafka_send(topic, instrument_key, fifth_raw)
        compose("stop", "clickhouse")
        try:
            metrics["clickhouse_outage_failed_run_seconds"] = spark(topic, checkpoint, expect=1)
        finally:
            compose("start", "clickhouse")
        deadline = time.monotonic() + 90
        while True:
            try:
                ch_query("SELECT 1")
                break
            except Exception:
                if time.monotonic() > deadline:
                    raise
                time.sleep(2)
        metrics["clickhouse_recovery_seconds"] = spark(topic, checkpoint)
        physical, distinct_attempts, valid_attempts, invalid_attempts, late_attempts = counts()
        assert distinct_attempts == 8
        canonical = int(ch_query("SELECT count() FROM optitrace.canonical_measurements_v1 "
                                 f"WHERE measurement_id IN (SELECT measurement_id FROM optitrace.measurement_attempts WHERE kafka_topic='{escaped}')"))
        quarantined = int(ch_query("SELECT count() FROM optitrace.invalid_attempts_v1 "
                                   f"WHERE startsWith(attempt_id, '{escaped}:')"))
        assert canonical == 5 and quarantined == 1
        # A different payload under one existing ID must remove it from canonical reads
        # and appear explicitly in the conflict view.
        conflicting_source = dict(first, reading="95.2500")
        conflict_event, _ = adapt(VENDOR_A, conflicting_source,
                                  json.loads(first_raw)["collector_time"])
        kafka_send(topic, instrument_key, canonical_json(conflict_event))
        metrics["conflict_recovery_seconds"] = spark(topic, checkpoint)
        canonical_after_conflict = int(ch_query(
            "SELECT count() FROM optitrace.canonical_measurements_v1 "
            f"WHERE measurement_id IN (SELECT measurement_id FROM optitrace.measurement_attempts WHERE kafka_topic='{escaped}')"))
        conflicts = int(ch_query(
            "SELECT count() FROM optitrace.measurement_conflicts_v1 "
            f"WHERE measurement_id IN (SELECT measurement_id FROM optitrace.measurement_attempts WHERE kafka_topic='{escaped}')"))
        assert canonical_after_conflict == 4 and conflicts == 1
        physical, distinct_attempts, _, _, _ = counts()
        assert distinct_attempts == 9
        metrics.update(expected_unique_valid=4, stored_unique_valid=canonical_after_conflict,
                       expected_quarantined=1, stored_quarantined=quarantined,
                       missing_valid=4 - canonical_after_conflict, physical_attempt_rows=physical,
                       distinct_kafka_attempts=distinct_attempts,
                       physical_duplicate_rows=physical - distinct_attempts,
                       conflicting_measurements=conflicts)
        output = Path(os.environ.get("OPTITRACE_PHASE2_RESULT_PATH",
                                     str(ROOT / "data" / "phase2" / "integration_result.json")))
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(metrics, indent=2, sort_keys=True), encoding="utf-8")
