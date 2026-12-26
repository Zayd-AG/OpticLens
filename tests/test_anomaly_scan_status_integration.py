"""Scan outcomes persisted in a real, throwaway PostgreSQL database."""
import os
import uuid

import pytest

import services.api.app
from services.api import anomaly_scan, dashboard
from services.api.repository import Repository

pytestmark = [pytest.mark.integration,
              pytest.mark.skipif(os.getenv("OPTITRACE_ISOLATED_INTEGRATION") != "1",
                                 reason="requires Docker and OPTITRACE_ISOLATED_INTEGRATION=1")]


def test_each_outcome_is_distinguishable_after_the_worker_records_it(isolated_postgres, monkeypatch):
    monkeypatch.setenv("OPTITRACE_POSTGRES_DSN", isolated_postgres)
    db = Repository()

    def outcome():
        status = dashboard._screening_status(db)
        return status["outcome"], status["detail"]

    assert outcome() == ("not_recorded", None)
    candidate = {"factory_id": "F01", "instrument_id": str(uuid.uuid4()),
                 "metric_code": "optical_transmission"}

    monkeypatch.setattr(anomaly_scan, "_ch", lambda *a, **k: [])
    anomaly_scan.scan_and_record(db)
    assert outcome() == ("completed", None)

    monkeypatch.setattr(anomaly_scan, "_ch", lambda *a, **k: [candidate] * 501)
    anomaly_scan.scan_and_record(db)
    assert outcome() == ("aborted", "cohort_cap_exceeded")

    # One candidate whose cohort is too small to screen.
    monkeypatch.setattr(anomaly_scan, "_ch", lambda *a, **k: [candidate])
    anomaly_scan.scan_and_record(db)
    assert outcome() == ("completed_with_skips", None)

    def outage(*args, **kwargs):
        raise dashboard.WarehouseUnavailable("down")
    monkeypatch.setattr(anomaly_scan, "_ch", outage)
    with pytest.raises(dashboard.WarehouseUnavailable):
        anomaly_scan.scan_and_record(db)
    assert outcome() == ("failed", "WarehouseUnavailable")
    with db._connect() as conn:
        assert conn.execute("SELECT count(*) n FROM anomaly_scan_status").fetchone()["n"] == 1


def test_missing_migration_is_reported_as_not_recorded(isolated_postgres, monkeypatch):
    monkeypatch.setenv("OPTITRACE_POSTGRES_DSN", isolated_postgres)
    db = Repository()
    with db._connect() as conn:
        conn.execute("DROP TABLE anomaly_scan_status")
    assert dashboard._screening_status(db)["outcome"] == "not_recorded"
