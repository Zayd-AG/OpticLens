"""Opt-in real Kafka/Spark/ClickHouse reference-event ingestion fixture."""

from __future__ import annotations

import json
import os
import uuid
from datetime import datetime, timedelta, timezone

import pytest

from services.edge.vendors import VENDOR_REFERENCE, adapt
from tests.test_phase2_integration import ch_query, compose, kafka_send, spark


pytestmark = [pytest.mark.integration,
              pytest.mark.skipif(os.getenv("OPTITRACE_REFERENCE_INTEGRATION") != "1",
                                 reason="requires local Kafka/Spark/ClickHouse and explicit opt-in")]


def test_reference_event_ingests_and_invalid_context_is_quarantined():
    topic = "reference.phase3." + uuid.uuid4().hex[:12]
    compose("exec", "-T", "kafka", "/opt/kafka/bin/kafka-topics.sh", "--bootstrap-server", "kafka:9092",
            "--create", "--topic", topic, "--partitions", "1", "--replication-factor", "1")
    stamp = (datetime.now(timezone.utc) - timedelta(minutes=2)).isoformat().replace("+00:00", "Z")
    source = {"factory_id": "F01", "instrument_id": str(uuid.uuid4()), "boot_id": str(uuid.uuid4()),
              "sample_seq": 0, "cycle_id": str(uuid.uuid4()), "device_time": stamp,
              "reference_id": str(uuid.uuid4()), "operator_id": str(uuid.uuid4()),
              "metric_code": "optical_transmission", "reading": "94.1000", "unit": "percent",
              "ambient_temp_c": "22.000"}
    event, _ = adapt(VENDOR_REFERENCE, source, stamp)
    raw = json.dumps(event, sort_keys=True, separators=(",", ":")).encode()
    kafka_send(topic, event["instrument_id"].encode(), raw)
    bad_source = dict(source, sample_seq=1, cycle_id=str(uuid.uuid4()))
    bad, _ = adapt(VENDOR_REFERENCE, bad_source, stamp)
    bad["product_id"] = "P-INVALID"
    kafka_send(topic, bad["instrument_id"].encode(), json.dumps(bad, sort_keys=True, separators=(",", ":")).encode())
    spark(topic, "reference_" + uuid.uuid4().hex[:12])
    query = ("SELECT toString(reference_id) FROM optitrace.canonical_measurements_v1 "
             f"WHERE measurement_id = toUUID('{event['measurement_id']}')")
    assert ch_query(query) == event["reference_id"]
    invalid = ("SELECT count() FROM optitrace.measurement_attempts "
               f"WHERE measurement_id = toUUID('{bad['measurement_id']}') AND validation_status='invalid'")
    assert ch_query(invalid) == "1"
    assert ch_query("SELECT count() FROM optitrace.canonical_measurements_v1 "
                    f"WHERE measurement_id = toUUID('{bad['measurement_id']}')") == "0"

