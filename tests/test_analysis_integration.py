"""Real ClickHouse canonical-read and conflict isolation fixture."""

from __future__ import annotations

import json
import os
import uuid
from pathlib import Path
from urllib.request import Request, urlopen

import pytest

from services.analysis.warehouse import canonical_rows


pytestmark = [pytest.mark.integration,
              pytest.mark.skipif(os.getenv("OPTITRACE_PHASE3_INTEGRATION") != "1",
                                 reason="requires local ClickHouse and explicit opt-in")]


def _credentials() -> tuple[str, str]:
    env = {}
    for line in (Path(__file__).resolve().parents[1] / ".env").read_text(encoding="utf-8").splitlines():
        if "=" in line and not line.lstrip().startswith("#"):
            key, value = line.split("=", 1)
            env[key] = value.strip().strip('"')
    return env["CLICKHOUSE_USER"], env["CLICKHOUSE_PASSWORD"]


def _query(sql: str, user: str, password: str) -> str:
    request = Request("http://localhost:8123", data=sql.encode(),
                      headers={"X-ClickHouse-User": user, "X-ClickHouse-Key": password})
    with urlopen(request, timeout=30) as response:
        return response.read().decode()


def test_canonical_warehouse_read_ignores_duplicate_and_conflict():
    user, password = _credentials()
    factory = "T" + uuid.uuid4().hex[:12]
    good, conflict, station = str(uuid.uuid4()), str(uuid.uuid4()), str(uuid.uuid4())
    rows = []
    for offset, mid, payload in ((0, good, "a"), (1, good, "a"),
                                  (2, conflict, "b"), (3, conflict, "c")):
        rows.append({"attempt_id": uuid.uuid4().hex, "measurement_id": mid,
                     "payload_hash": payload * 64, "normalized_hash": payload * 64,
                     "raw_payload": "{}", "kafka_topic": "phase3_fixture", "kafka_partition": 0,
                     "kafka_offset": offset, "schema_version": 1, "validation_version": 1,
                     "validation_status": "valid", "validation_reasons": [],
                     "instrument_id": station, "factory_id": factory,
                     "device_time": "2020-01-02 00:00:00.000000", "metric_code": "resolution",
                     "value_normalized": "82.000000000", "canonical_unit": "lp/mm"})
    _query("INSERT INTO optitrace.measurement_attempts FORMAT JSONEachRow\n" +
           "\n".join(json.dumps(row) for row in rows), user, password)
    found = canonical_rows("http://localhost:8123", user, password, factory, "resolution",
                           "2020-01-01T00:00:00Z", "2020-01-03T00:00:00Z")
    assert [row.measurement_id for row in found] == [good]
    assert found[0].value == 82
    count = _query("SELECT count() FROM optitrace.measurement_conflicts_v1 WHERE measurement_id = toUUID('" +
                   conflict + "')", user, password)
    assert count.strip() == "1"
    context_good = _query("SELECT count() FROM optitrace.canonical_analysis_v1 WHERE measurement_id = toUUID('" +
                          good + "')", user, password)
    context_conflict = _query("SELECT count() FROM optitrace.canonical_analysis_v1 WHERE measurement_id = toUUID('" +
                              conflict + "')", user, password)
    assert context_good.strip() == "1"
    assert context_conflict.strip() == "0"

