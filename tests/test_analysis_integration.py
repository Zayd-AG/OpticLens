"""Real ClickHouse canonical reads under the stable-content identity contract."""

from __future__ import annotations

import json
import os
import uuid

import pytest

from services.analysis.warehouse import canonical_rows


pytestmark = [pytest.mark.integration,
              pytest.mark.skipif(os.getenv("OPTITRACE_PHASE3_INTEGRATION") != "1",
                                 reason="requires Docker and explicit opt-in")]


def test_canonical_warehouse_read_ignores_duplicate_and_conflict(isolated_clickhouse):
    warehouse = isolated_clickhouse
    factory = "T" + uuid.uuid4().hex[:12]
    good, rehashed, conflict, station = (str(uuid.uuid4()) for _ in range(4))
    rows = []
    # Hashes include collection time, so a hash-only difference is not a conflict.
    # A different measured value is.
    for offset, (mid, payload, value) in enumerate((
            (good, "a", "82"), (good, "a", "82"),
            (rehashed, "b", "82"), (rehashed, "c", "82"),
            (conflict, "d", "82"), (conflict, "e", "83"))):
        rows.append({"attempt_id": uuid.uuid4().hex, "measurement_id": mid,
                     "payload_hash": payload * 64, "normalized_hash": payload * 64,
                     "raw_payload": "{}", "kafka_topic": "phase3_fixture", "kafka_partition": 0,
                     "kafka_offset": offset, "schema_version": 1, "validation_version": 1,
                     "validation_status": "valid", "validation_reasons": [],
                     "instrument_id": station, "factory_id": factory,
                     "device_time": "2020-01-02 00:00:00.000000", "metric_code": "resolution",
                     "value_normalized": value + ".000000000", "canonical_unit": "lp/mm"})
    warehouse.query("INSERT INTO optitrace.measurement_attempts FORMAT JSONEachRow\n" +
                    "\n".join(json.dumps(row) for row in rows))
    found = canonical_rows(warehouse.url + "/", warehouse.user, warehouse.password, factory, "resolution",
                           "2020-01-01T00:00:00Z", "2020-01-03T00:00:00Z")
    assert sorted(row.measurement_id for row in found) == sorted([good, rehashed])
    assert all(row.value == 82 for row in found)

    # The genuine conflict is excluded and stays visible under both contracts.
    for view in ("canonical_analysis_v1", "canonical_analysis_v3", "canonical_measurements_v2"):
        assert warehouse.count(view, conflict) == 0
        assert warehouse.count(view, good) == 1
    for view in ("measurement_conflicts_v1", "measurement_conflicts_v2"):
        assert warehouse.count(view, conflict) == 1
        assert warehouse.count(view, good) == 0

    # Only the historical hash-based view treats the hash-only difference as a conflict.
    assert warehouse.count("measurement_conflicts_v1", rehashed) == 1
    assert warehouse.count("measurement_conflicts_v2", rehashed) == 0
