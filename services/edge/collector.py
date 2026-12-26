"""SQLite-first collector and acknowledged Kafka publisher."""

from __future__ import annotations

import csv
import hashlib
import json
import logging
import sqlite3
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from .vendors import VENDOR_A, VENDOR_B, VENDOR_REFERENCE, adapt, canonical_json
from .identity import IdentityRegistry

LOGGER = logging.getLogger("optitrace.edge")
TOPIC = "measurements.raw.v1"
MAX_EVENT_BYTES = 16 * 1024


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z")


def backoff_seconds(measurement_id: str, attempts: int) -> float:
    base = min(30.0, 0.5 * (2 ** min(attempts, 6)))
    jitter = int(hashlib.sha256(measurement_id.encode()).hexdigest()[:4], 16) / 65535 * 0.1
    return min(30.0, base * (1 + jitter))


class EdgeStore:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.connection = sqlite3.connect(path, timeout=30, isolation_level=None)
        self.connection.execute("PRAGMA journal_mode=WAL")
        self.connection.execute("PRAGMA synchronous=FULL")
        self.connection.execute("PRAGMA foreign_keys=ON")
        self.connection.executescript((Path(__file__).parent / "migrations" / "001_outbox.sql").read_text())
        self.connection.executescript((Path(__file__).parent / "migrations" / "002_identity.sql").read_text())
        self.connection.executescript((Path(__file__).parent / "migrations" / "003_source_identity.sql").read_text())
        self.identity = IdentityRegistry(self.connection)

    def close(self) -> None:
        self.connection.close()

    def ingest(self, vendor: str, source: dict[str, Any], source_file: str, source_line: int,
               collector_time: str | None = None) -> str:
        collector_time = collector_time or utc_now()
        # Identity and source hash are derived before we add a collector timestamp.
        event, source_hash = adapt(vendor, source, collector_time, self.identity.resolve)
        prior_source = self.connection.execute("""SELECT instrument_id FROM outbox
            WHERE source_hash=? LIMIT 1""",(source_hash,)).fetchone()
        if prior_source and prior_source[0] != event["instrument_id"]:
            raise ValueError("source_reassigned_instrument; explicit correction required")
        prior = self.connection.execute("SELECT source_hash FROM outbox WHERE measurement_id=?",
                                        (event["measurement_id"],)).fetchone()
        if prior:
            if prior[0] != source_hash:
                raise ValueError("same measurement identity has conflicting source fields")
            return "duplicate"
        raw = canonical_json(event)
        if len(raw) > MAX_EVENT_BYTES:
            raise ValueError("event exceeds 16 KiB raw topic limit")
        now = time.time()
        try:
            self.connection.execute("BEGIN IMMEDIATE")
            self.connection.execute(
                "INSERT INTO outbox(measurement_id,instrument_id,source_hash,raw_payload,state,created_at,next_attempt_at) "
                "VALUES(?,?,?,?,?,?,?)", (event["measurement_id"], event["instrument_id"],
                source_hash, raw, "pending", now, now))
            self.connection.execute("COMMIT")
        except Exception:
            self.connection.execute("ROLLBACK")
            raise
        LOGGER.info(json.dumps({"event": "edge_committed", "measurement_id": event["measurement_id"],
                                "source_file": source_file, "source_line": source_line}))
        return "accepted"

    def quarantine(self, vendor: str, raw: bytes, reason: str, source_file: str, source_line: int) -> None:
        # Two malformed source rows may contain identical bytes; keep both occurrences.
        identity = f"{vendor}:{source_file}:{source_line}:".encode("utf-8")
        digest = hashlib.sha256(identity + raw).hexdigest()
        self.connection.execute(
            "INSERT INTO local_quarantine(quarantine_id,vendor,source_payload,reason,source_file,source_line,first_seen_at) "
            "VALUES(?,?,?,?,?,?,?) ON CONFLICT(quarantine_id) DO NOTHING",
            (digest, vendor, raw, reason, source_file, source_line, time.time()))
        LOGGER.warning(json.dumps({"event": "edge_quarantined", "quarantine_id": digest,
                                   "reason": reason, "source_file": source_file, "source_line": source_line}))

    def due(self, limit: int) -> list[tuple[str, str, bytes]]:
        return [(str(row[0]), str(row[1]), bytes(row[2])) for row in self.connection.execute(
            "SELECT measurement_id,instrument_id,raw_payload FROM outbox "
            "WHERE state='pending' AND next_attempt_at<=? ORDER BY created_at,measurement_id LIMIT ?",
            (time.time(), limit)).fetchall()]

    def delivered(self, measurement_id: str, partition: int, offset: int) -> None:
        self.connection.execute("BEGIN IMMEDIATE")
        try:
            self.connection.execute(
                "UPDATE outbox SET state='acked',broker_acked_at=?,kafka_partition=?,kafka_offset=?,last_error=NULL "
                "WHERE measurement_id=? AND state='pending'", (time.time(), partition, offset, measurement_id))
            self.connection.execute("COMMIT")
        except Exception:
            self.connection.execute("ROLLBACK")
            raise

    def failed(self, measurement_id: str, reason: str) -> None:
        row = self.connection.execute("SELECT attempts FROM outbox WHERE measurement_id=?", (measurement_id,)).fetchone()
        if row is None:
            raise KeyError(measurement_id)
        attempts = row[0] + 1
        self.connection.execute(
            "UPDATE outbox SET attempts=?,next_attempt_at=?,last_error=? WHERE measurement_id=? AND state='pending'",
            (attempts, time.time() + backoff_seconds(measurement_id, attempts), reason[:500], measurement_id))

    def counts(self) -> dict[str, int]:
        result = {str(state): count for state, count in self.connection.execute(
            "SELECT state,count(*) FROM outbox GROUP BY state")}
        result["local_quarantine"] = self.connection.execute("SELECT count(*) FROM local_quarantine").fetchone()[0]
        return result


def _records(path: Path, vendor: str) -> Iterator[tuple[int, dict[str, Any], bytes]]:
    if vendor == VENDOR_A:
        with path.open("r", encoding="utf-8-sig", newline="") as file:
            reader = csv.DictReader(file)
            for line, row in enumerate(reader, start=2):
                if None in row:
                    raw = json.dumps(row,default=str).encode("utf-8")
                    yield line, {"_parse_error":"extra_csv_columns"}, raw
                    continue
                yield line, row, canonical_json(row)
    elif vendor in (VENDOR_B, VENDOR_REFERENCE):
        # Prism supplies one JSON object per line. A JSON array is deliberately not accepted.
        with path.open("rb") as file:
            for line, raw in enumerate(file, start=1):
                try:
                    record = json.loads(raw)
                    if not isinstance(record, dict):
                        raise ValueError("record must be a JSON object")
                except (json.JSONDecodeError, UnicodeDecodeError, ValueError) as exc:
                    yield line, {"_parse_error": str(exc)}, raw
                    continue
                yield line, record, raw
    else:
        raise ValueError(f"unsupported vendor: {vendor}")


def ingest_file(store: EdgeStore, path: Path, vendor: str) -> dict[str, int]:
    result = {"accepted": 0, "duplicate": 0, "quarantined": 0}
    for line, source, raw in _records(path, vendor):
        try:
            if "_parse_error" in source:
                raise ValueError(source["_parse_error"])
            status = store.ingest(vendor, source, str(path), line)
            result[status] += 1
        except (ValueError, TypeError, KeyError, OverflowError) as exc:
            store.quarantine(vendor, raw, str(exc), str(path), line)
            result["quarantined"] += 1
    LOGGER.info(json.dumps({"event": "file_ingested", "path": str(path), "vendor": vendor, **result}))
    return result


def publish_due(store: EdgeStore, bootstrap: str, batch_size: int = 100, timeout: float = 10.0,
                crash_after_ack: bool = False, topic: str = TOPIC) -> dict[str, int]:
    from confluent_kafka import Producer

    rows = store.due(batch_size)
    result = {"queued": len(rows), "acked": 0, "failed": 0}
    if not rows:
        return result
    producer = Producer({"bootstrap.servers": bootstrap, "broker.address.family": "v4",
                         "acks": "all", "enable.idempotence": True,
                         "max.in.flight.requests.per.connection": 5, "message.timeout.ms": int(timeout * 1000),
                         "socket.timeout.ms": int(timeout * 1000)})
    completed: set[str] = set()

    def callback(measurement_id: str):
        def on_delivery(error, message) -> None:
            completed.add(measurement_id)
            if error is not None:
                store.failed(measurement_id, str(error))
                result["failed"] += 1
                LOGGER.warning(json.dumps({"event": "kafka_delivery_failed", "measurement_id": measurement_id,
                                           "error": str(error)}))
            else:
                if crash_after_ack:
                    # Deliberate process-boundary fault injection for the real-infrastructure test.
                    import os
                    os._exit(42)
                store.delivered(measurement_id, message.partition(), message.offset())
                result["acked"] += 1
                LOGGER.info(json.dumps({"event": "kafka_acked", "measurement_id": measurement_id,
                                        "partition": message.partition(), "offset": message.offset()}))
        return on_delivery

    for measurement_id, instrument_id, payload in rows:
        try:
            version = json.loads(payload)["schema_version"]
            producer.produce(topic, value=payload, key=instrument_id.encode("utf-8"),
                             headers={"contract_version": str(version).encode()},
                             on_delivery=callback(measurement_id))
        except (BufferError, RuntimeError) as exc:
            store.failed(measurement_id, str(exc))
            completed.add(measurement_id)
            result["failed"] += 1
        producer.poll(0)
    producer.flush(timeout)
    for measurement_id, _, _ in rows:
        if measurement_id not in completed:
            store.failed(measurement_id, "delivery_timeout")
            result["failed"] += 1
    return result
