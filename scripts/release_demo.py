"""Small, deterministic-pattern synthetic release demo on an isolated stack.

The caller must supply isolated Docker/API endpoints and a scratch output path.
No frozen evaluation input or pre-seeded anomaly report is read.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import psycopg
from confluent_kafka import Producer
from confluent_kafka.admin import AdminClient, NewTopic

from services.edge.collector import EdgeStore, publish_due
from services.edge.vendors import VENDOR_A, VENDOR_REFERENCE, adapt, canonical_json

ROOT = Path(__file__).resolve().parents[1]
PROJECT = "opticlens_phase8_demo"
FACTORY = "F808"
METRIC = "optical_transmission"


def _uid(label: str) -> uuid.UUID:
    return uuid.uuid5(uuid.NAMESPACE_URL, "opticlens-release-demo:" + label)


def _assert_isolated() -> None:
    if os.getenv("OPTICLENS_RELEASE_DEMO") != "1":
        raise RuntimeError("set OPTICLENS_RELEASE_DEMO=1 for the isolated synthetic demo")
    dsn = os.getenv("OPTITRACE_POSTGRES_DSN", "")
    ch = os.getenv("OPTITRACE_CLICKHOUSE_URL", "")
    if "127.0.0.1:15432/phase7b" not in dsn or "127.0.0.1:18123" not in ch:
        raise RuntimeError("release demo requires the isolated PostgreSQL and ClickHouse ports")
    if os.getenv("OPTICLENS_DEMO_KAFKA") != "localhost:29092":
        raise RuntimeError("release demo requires the isolated Kafka port")


def _seed_registry(anchor: datetime) -> tuple[uuid.UUID, uuid.UUID, uuid.UUID, uuid.UUID]:
    instrument, operator, maintainer, reference = (_uid(x) for x in
        ("instrument", "operator", "maintainer", "reference"))
    factory = _uid("factory")
    with psycopg.connect(os.environ["OPTITRACE_POSTGRES_DSN"], connect_timeout=5) as conn:
        conn.execute("SET statement_timeout='10000ms'")
        conn.execute("INSERT INTO factories(id,code,name) VALUES (%s,%s,'Synthetic release demo') ON CONFLICT(id) DO NOTHING",
                     (factory, FACTORY))
        conn.execute("""INSERT INTO metrics(code,canonical_unit,decimal_scale,min_value,max_value,direction)
          VALUES (%s,'percent',4,0,100,'higher') ON CONFLICT(code) DO NOTHING""", (METRIC,))
        conn.execute("""INSERT INTO instruments(id,factory_id,serial,instrument_type,installed_at)
          VALUES (%s,%s,'RELEASE-DEMO-01','optical_station',%s) ON CONFLICT(id) DO NOTHING""",
          (instrument, factory, anchor-timedelta(days=60)))
        for oid, code in ((operator, "DEMO-ENGINEER"), (maintainer, "DEMO-MAINTAINER")):
            conn.execute("INSERT INTO operators(id,factory_id,operator_code) VALUES (%s,%s,%s) ON CONFLICT(id) DO NOTHING",
                         (oid, factory, code))
        conn.execute("""INSERT INTO instrument_metric_capability
          (instrument_id,metric_code,recipe_id,effective_from)
          VALUES (%s,%s,'release-synthetic-v1',%s) ON CONFLICT DO NOTHING""",
          (instrument, METRIC, anchor-timedelta(days=60)))
        conn.execute("""INSERT INTO instrument_reference_tolerances
          (instrument_id,metric_code,tolerance,effective_from,configured_by)
          VALUES (%s,%s,0.30,%s,'release-demo') ON CONFLICT(instrument_id,metric_code) DO NOTHING""",
          (instrument, METRIC, anchor-timedelta(days=60)))
        conn.execute("""INSERT INTO reference_artefacts(id,metric_code,nominal_value,uncertainty,
          valid_from,valid_to,certificate_ref) VALUES (%s,%s,94,0.04,%s,%s,'synthetic-demo-cert')
          ON CONFLICT(id) DO NOTHING""",
          (reference, METRIC, anchor-timedelta(days=30), anchor+timedelta(days=30)))
        conn.execute("""INSERT INTO calibration_events(id,instrument_id,reference_id,performed_at,
          result,as_found,as_left,uncertainty,operator_id,certificate_ref,signed_off_at)
          VALUES (%s,%s,%s,%s,'pass',94,94,0.04,%s,'synthetic-demo-cert',%s)
          ON CONFLICT(id) DO NOTHING""", (_uid("calibration"), instrument, reference,
          anchor-timedelta(days=1), operator, anchor-timedelta(days=1)))
    return instrument, operator, maintainer, reference


def _sources(anchor: datetime, instrument: uuid.UUID, operator: uuid.UUID,
             reference: uuid.UUID) -> tuple[list[dict], list[dict]]:
    production, references = [], []
    noise = (-0.012, 0.008, -0.006, 0.014, 0.0, -0.004)
    for index in range(60):
        at = (anchor + timedelta(minutes=index)).isoformat().replace("+00:00", "Z")
        observed = 94 + noise[index % len(noise)] + (0.8 if index >= 40 else 0)
        production.append({
            "factory_id": FACTORY, "instrument_id": "Station-1",
            "session_id": "release-production", "sample_seq": str(index),
            "cycle_id": str(_uid(f"cycle-{index}")), "device_time": at,
            "product_id": f"DEMO-P{index:03}", "lot_id": "DEMO-LOT-1",
            "recipe_id": "release-synthetic-v1", "operator_id": str(operator),
            "metric_code": METRIC, "reading": f"{observed:.4f}",
            "unit": "percent", "ambient_temp_c": "22.0",
        })
        references.append({
            "factory_id": FACTORY, "instrument_id": str(instrument),
            "boot_id": str(_uid("reference-boot")), "sample_seq": index,
            "cycle_id": str(_uid(f"ref-cycle-{index}")), "device_time": at,
            "reference_id": str(reference), "operator_id": str(operator),
            "metric_code": METRIC, "reading": f"{observed:.4f}",
            "unit": "percent", "ambient_temp_c": "22.0",
        })
    return production, references


def _topic(name: str) -> None:
    admin = AdminClient({"bootstrap.servers": os.environ["OPTICLENS_DEMO_KAFKA"],
                         "broker.address.family": "v4"})
    try:
        admin.create_topics([NewTopic(name, 1, 1)])[name].result(30)
    except Exception as exc:
        if "TOPIC_ALREADY_EXISTS" not in str(exc):
            raise


def _spark(topic: str, run_key: str) -> None:
    compose = ["docker", "compose", "-p", PROJECT, "-f", str(ROOT / "compose.yaml"),
               "-f", str(ROOT / "infra/isolated/compose.override.yaml"),
               "--env-file", str(ROOT / "infra/isolated/isolated.env.example")]
    cmd = compose + ["--profile", "stream", "run", "--rm", "--no-deps",
                     "-e", "STREAM_ONCE=1", "-e", f"RAW_TOPIC={topic}",
                     "-e", f"SPARK_CHECKPOINT_DIR=/opt/optitrace/checkpoints/{run_key}", "spark"]
    result = subprocess.run(cmd, cwd=ROOT, text=True, capture_output=True, timeout=360)
    if result.returncode:
        raise RuntimeError("Spark failed: " + result.stderr[-1200:])


def _warehouse(topic: str) -> dict:
    import services.api.app  # register routers
    from services.api.dashboard import _ch
    attempts = _ch("""SELECT count() n, countIf(validation_status='invalid') invalid,
      uniqExact(attempt_id) unique_attempts FROM optitrace.measurement_attempts
      WHERE kafka_topic={topic:String}""", {"topic": topic}, timeout=45)[0]
    canonical = _ch("""SELECT count() n FROM optitrace.canonical_analysis_v3
      WHERE factory_id={factory:String} AND metric_code={metric:String}""",
      {"factory": FACTORY, "metric": METRIC}, timeout=45)[0]
    return {"attempts": int(attempts["n"]), "invalid": int(attempts["invalid"]),
            "unique_attempts": int(attempts["unique_attempts"]),
            "canonical": int(canonical["n"])}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    _assert_isolated()
    output = args.output_dir.resolve()
    if output.exists() and any(output.iterdir()):
        raise FileExistsError("demo output directory must be new or empty")
    output.mkdir(parents=True, exist_ok=True)
    # The pattern and seed are fixed; the rounded anchor keeps the cohort fresh.
    anchor = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0)-timedelta(hours=2)
    run_key = "release-" + uuid.uuid4().hex[:10]
    topic = "opticlens.release." + run_key
    instrument, operator, maintainer, reference = _seed_registry(anchor)
    production, references = _sources(anchor, instrument, operator, reference)
    store = EdgeStore(output / "edge.db")
    store.identity.register_instrument(FACTORY, str(instrument), actor="release-demo")
    for alias in ("STATION_001", "Station-1", "station_01"):
        store.identity.register(FACTORY, VENDOR_A, alias, str(instrument), actor="release-demo")
    for index, source in enumerate(production):
        if index == 1:
            source["instrument_id"] = "STATION_001"
        if index == 2:
            source["instrument_id"] = "station_01"
        assert store.ingest(VENDOR_A, source, "synthetic-vendor.csv", index+1) == "accepted"
    for index, source in enumerate(references):
        assert store.ingest(VENDOR_REFERENCE, source, "synthetic-reference.json", index+1) == "accepted"
    before = store.counts()
    assert before.get("pending") == 120, before
    store.quarantine(VENDOR_A, b"missing station", "missing_instrument_identifier",
                     "synthetic-vendor.csv", 121)
    _topic(topic)
    for name in ("measurements.normalized.v1", "measurements.invalid.v1"):
        _topic(name)
    while store.counts().get("pending", 0):
        sent = publish_due(store, os.environ["OPTICLENS_DEMO_KAFKA"],
                           batch_size=150, timeout=30, topic=topic)
        if sent["failed"]:
            raise RuntimeError("Kafka publish failed")
    after = store.counts()
    assert after.get("acked") == 120, after
    store.close()
    producer = Producer({"bootstrap.servers": os.environ["OPTICLENS_DEMO_KAFKA"], "acks": "all"})
    duplicate, _ = adapt(VENDOR_A, production[0],
                         (anchor + timedelta(hours=1)).isoformat().replace("+00:00", "Z"),
                         lambda factory, vendor, alias: str(instrument))
    producer.produce(topic, key=str(instrument).encode(), value=canonical_json(duplicate),
                     headers={"contract_version": b"2"})
    producer.produce(topic, key=None, value=b"{broken", headers={"contract_version": b"1"})
    assert producer.flush(30) == 0
    _spark(topic, run_key)
    warehouse = _warehouse(topic)
    assert warehouse == {"attempts": 122, "invalid": 1,
                         "unique_attempts": 122, "canonical": 120}, warehouse
    result = {"status": "ingested", "synthetic": True, "anchor_utc": anchor.isoformat(),
              "topic": topic, "factory": FACTORY, "instrument_id": str(instrument),
              "operator_id": str(operator), "maintainer_id": str(maintainer),
              "offline_pending_before_publish": before.get("pending"),
              "offline_acked_after_publish": after.get("acked"),
              "local_quarantine": after.get("local_quarantine", 0),
              "registered_aliases": ["STATION_001", "Station-1", "station_01"],
              "warehouse": warehouse}
    (output / "demo_result.json").write_text(json.dumps(result, indent=2)+"\n", encoding="utf-8")
    print(json.dumps(result))


if __name__ == "__main__":
    main()
