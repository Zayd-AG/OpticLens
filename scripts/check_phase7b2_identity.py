"""Isolated Kafka/Spark/ClickHouse material-identity and replay regression."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path

from confluent_kafka import Producer
from confluent_kafka.admin import AdminClient, NewTopic

import services.api.app  # register routers before the dashboard helper import
from services.api.dashboard import _ch
from services.edge.collector import EdgeStore
from services.edge.vendors import VENDOR_A, adapt, canonical_json
from tests.test_edge import aster_record

ROOT = Path(__file__).resolve().parents[1]


def _event(source: dict, at: str = "2026-01-01T00:00:01Z") -> dict:
    return adapt(VENDOR_A, source, at)[0]


def _count(view: str, ids: list[str]) -> int:
    return int(_ch(f"SELECT count() n FROM optitrace.{view} WHERE measurement_id IN "
                   "({ids:Array(UUID)})", {"ids": ids}, timeout=45)[0]["n"])


def main() -> None:
    if (os.getenv("OPTITRACE_PHASE7B_ISOLATED") != "1"
            or ":15432/phase7b" not in os.getenv("OPTITRACE_POSTGRES_DSN", "")
            or "127.0.0.1:18123" not in os.getenv("OPTITRACE_CLICKHOUSE_URL", "")):
        raise RuntimeError("isolated stack only")
    suffix = uuid.uuid4().hex[:12]
    topic = "phase7b2.identity." + suffix
    base = dict(aster_record(), session_id=suffix)
    with tempfile.TemporaryDirectory() as temp:
        first = EdgeStore(Path(temp) / "original.db")
        assert first.ingest(VENDOR_A, base, "source.csv", 1, "2026-01-01T00:00:01Z") == "accepted"
        a1 = json.loads(first.connection.execute("SELECT raw_payload FROM outbox").fetchone()[0])
        first.close()
        # The second store has no first outbox row: this is recollection after edge DB loss.
        replacement = EdgeStore(Path(temp) / "replacement.db")
        assert replacement.ingest(VENDOR_A, base, "source.csv", 1,
                                  "2026-01-01T00:05:01Z") == "accepted"
        a2 = json.loads(replacement.connection.execute("SELECT raw_payload FROM outbox").fetchone()[0])
        replacement.close()
        assert a1["measurement_id"] == a2["measurement_id"]
        assert a1["source_hash"] == a2["source_hash"]
        assert a1["collector_time"] != a2["collector_time"]

        alias = EdgeStore(Path(temp) / "alias.db")
        one, two = str(uuid.UUID(int=1)), str(uuid.UUID(int=2))
        for instrument in (one, two):
            alias.identity.register_instrument("F01", instrument, actor="tester")
        alias.identity.register("F01", VENDOR_A, "STATION_001", one, actor="tester")
        alias_source = dict(base, instrument_id="STATION_001", session_id=suffix+"alias")
        assert alias.ingest(VENDOR_A, alias_source, "source.csv", 2) == "accepted"
        alias.identity.register("F01", VENDOR_A, "STATION_001", two, actor="tester")
        alias.identity.resolve_conflict("F01", VENDOR_A, "STATION_001", two, actor="lead")
        try:
            alias.ingest(VENDOR_A, alias_source, "source.csv", 2)
            raise AssertionError("alias reassignment was accepted")
        except ValueError as exc:
            assert "source_reassigned_instrument" in str(exc)
        assert alias.connection.execute("SELECT count(*) FROM outbox").fetchone()[0] == 1
        alias.close()

    def source(label: str, **changes) -> dict:
        return dict(base, session_id=suffix+label, **changes)

    b = source("value")
    c = source("metadata")
    d = source("factory")
    e = source("identity")
    h = source("other")
    other = dict(h, instrument_id=str(uuid.UUID(int=9)))
    b1, b2 = _event(b), _event(dict(b, reading="95.2500"))
    c1, c2 = _event(c), _event(dict(c, lot_id="B002"))
    d1, d2 = _event(d), _event(dict(d, factory_id="F02"))
    e1 = _event(e)
    e2 = dict(e1, instrument_id=str(uuid.UUID(int=9)))  # invalid same-ID collision
    h1, h2 = _event(h), _event(other)
    assert h1["measurement_id"] != h2["measurement_id"]
    events = [a1, a2, a1, b1, b2, c1, c2, d1, d2, e1, e2, h1, h2]
    admin = AdminClient({"bootstrap.servers": "localhost:29092", "broker.address.family": "v4"})
    for name in (topic, "measurements.normalized.v1", "measurements.invalid.v1"):
        try:
            admin.create_topics([NewTopic(name, 1, 1)])[name].result(30)
        except Exception as exc:
            if "TOPIC_ALREADY_EXISTS" not in str(exc):
                raise
    producer = Producer({"bootstrap.servers": "localhost:29092", "broker.address.family": "v4",
                         "acks": "all"})
    for event in events:
        producer.produce(topic, key=event["instrument_id"].encode(), value=canonical_json(event),
                         headers={"contract_version": str(event["schema_version"]).encode()})
    producer.produce(topic, key=None, value=b"{broken", headers={"contract_version": b"1"})
    assert producer.flush(30) == 0

    compose = ["docker", "compose", "-p", "optitrace_phase7b", "-f", str(ROOT / "compose.yaml"),
               "-f", os.environ["OPTITRACE_PHASE7B_OVERRIDE"], "--env-file",
               os.environ["OPTITRACE_PHASE7B_ENV"]]
    command = compose + ["--profile", "stream", "run", "--rm", "--no-deps", "-e", "STREAM_ONCE=1",
               "-e", f"RAW_TOPIC={topic}",
               "-e", f"SPARK_CHECKPOINT_DIR=/opt/optitrace/checkpoints/{suffix}", "spark"]
    for _ in range(2):
        run = subprocess.run(command, cwd=ROOT, text=True, capture_output=True, timeout=360)
        if run.returncode:
            raise RuntimeError(run.stderr[-3000:])

    attempts = _ch("""SELECT validation_status,count() n FROM optitrace.measurement_attempts
        WHERE kafka_topic={topic:String} GROUP BY validation_status""", {"topic": topic})
    counts = {x["validation_status"]: int(x["n"]) for x in attempts}
    assert counts == {"valid": 12, "invalid": 2}, counts
    ids = {label: event["measurement_id"] for label, event in
           (("recollected", a1), ("value", b1), ("metadata", c1),
            ("factory", d1), ("identity", e1), ("other_a", h1), ("other_b", h2))}
    assert _count("canonical_measurements_v1", [ids["recollected"]]) == 0
    assert _count("canonical_measurements_v2", [ids["recollected"]]) == 1
    assert _count("canonical_measurements_v2", list(ids.values())) == 3
    assert _count("measurement_conflicts_v2", list(ids.values())) == 4
    assert _count("canonical_analysis_v3", list(ids.values())) == 3
    assert _count("canonical_measurements_v2", [ids["other_a"], ids["other_b"]]) == 2
    rows = _ch("""SELECT measurement_id,delivery_attempts,collector_time FROM
        optitrace.canonical_measurements_v2 WHERE measurement_id IN ({ids:Array(UUID)})""",
        {"ids": list(ids.values())})
    assert next(x for x in rows if x["measurement_id"] == ids["recollected"])["delivery_attempts"] == 3
    distinct = _ch("""SELECT count() n,uniqExact(attempt_id) unique_attempts,
        countIf(late_arrival=1) late FROM optitrace.measurement_attempts
        WHERE kafka_topic={topic:String}""", {"topic": topic})[0]
    assert int(distinct["n"]) == int(distinct["unique_attempts"]) == 14
    assert int(distinct["late"]) >= 12
    result = {"topic": topic, "attempts": 14, "valid": counts["valid"],
              "quarantined": counts["invalid"], "canonical": 3, "genuine_conflicts": 4,
              "time_only_recollections": 2, "kafka_duplicate_deliveries": 1,
              "checkpoint_replay": "no additional attempts", "alias_reassignment": "rejected",
              "distinct_instruments_not_merged": 2, "late_attempts": int(distinct["late"])}
    output = ROOT / "data" / "phase7b2" / "identity_real_stack.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result))


if __name__ == "__main__":
    main()
