"""Opt-in live PostgreSQL idempotency and concurrent scan check."""
import os
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import pytest

from scripts.seed_dashboard import env
from services.api.repository import Repository
from services.api.scheduler import run_daily


@pytest.mark.skipif(os.getenv('OPTITRACE_PHASE5B_INTEGRATION') != '1',
                    reason='requires local seeded PostgreSQL')
def test_repeated_and_concurrent_daily_scan_do_not_duplicate_alerts():
    env()
    db = Repository()
    at = datetime(2028, 2, 29, 12, tzinfo=timezone.utc)
    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = list(pool.map(lambda _: run_daily(db,at,{}),range(2)))
    assert any(x['status'] in ('succeeded','already_completed') for x in outcomes)
    assert run_daily(db,at,{})['status'] == 'already_completed'
    with db._connect() as conn:
        duplicate = conn.execute("SELECT count(*)-count(DISTINCT fingerprint) n FROM calibration_alerts").fetchone()['n']
        assert duplicate == 0
        row = conn.execute("SELECT status,error_code FROM calibration_scheduler_runs WHERE local_date=%s",
                           (at.date(),)).fetchone()
        assert row == {'status':'succeeded','error_code':None}
    recovery_day=datetime(2028,3,1,12,tzinfo=timezone.utc)
    with db._connect() as conn:
        conn.execute("""INSERT INTO calibration_scheduler_runs
          (local_date,status,worker_id,lease_until) VALUES (%s,'running',%s,%s)
          ON CONFLICT(local_date) DO UPDATE SET status='running',lease_until=excluded.lease_until""",
          (recovery_day.date(),uuid.uuid4(),recovery_day-timedelta(hours=1)))
    assert run_daily(db,recovery_day,{})['status']=='succeeded'
    with db._connect() as conn:
        recovered=conn.execute("SELECT status,attempt_count FROM calibration_scheduler_runs WHERE local_date=%s",
                               (recovery_day.date(),)).fetchone()
        assert recovered['status']=='succeeded' and recovered['attempt_count']>=2
