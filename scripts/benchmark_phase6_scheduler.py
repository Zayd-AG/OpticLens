"""Timed calibration-rule and live durable-job checks; no maintenance writes."""
from __future__ import annotations

import argparse
import json
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path

from scripts.benchmark_phase6_phase5b import ns, timing
from scripts.seed_dashboard import env
from services.api.repository import Repository
from services.api.scheduler import collect_alerts, run_daily


def _count(db: Repository, table: str) -> int:
    assert table in ('maintenance_tasks','calibration_alerts')
    with db._connect() as conn:
        return conn.execute(f'SELECT count(*) n FROM {table}').fetchone()['n']


def in_memory() -> list[dict]:
    at=datetime(2035,1,1,12,tzinfo=timezone.utc)
    result=[]
    for count in (100,1000,5000):
        instruments=[]
        tasks=[]
        for i in range(count):
            instrument=uuid.UUID(ns(f'scheduler:instrument:{i}'))
            certificate=uuid.UUID(ns(f'scheduler:certificate:{i}'))
            instruments.append({'id':instrument,'timezone':'America/New_York',
                'calibration_id':uuid.UUID(ns(f'scheduler:cal:{i}')),
                'reference_id':certificate,'performed_at':at-timedelta(days=10),
                'result':'pass','signed_off_at':at-timedelta(days=10),
                'certificate_id':certificate,'valid_from':at-timedelta(days=20),
                'valid_to':at+timedelta(days=5)})
            tasks.append({'id':uuid.UUID(ns(f'scheduler:task:{i}')),
                'instrument_id':instrument,'timezone':'America/New_York',
                'status':'approved','due_at':at-timedelta(hours=1),
                'assignee_id':None,'scheduled_start_at':None})
        alerts=collect_alerts(instruments,tasks,{},at)
        assert len(alerts)==4*count
        result.append({'instruments':count,'tasks':count,'alerts_generated':len(alerts),
                       'rule_latency':timing(lambda:collect_alerts(instruments,tasks,{},at))})
    return result


def live() -> dict:
    env()
    db=Repository()
    first=datetime(2035,1,1,12,tzinfo=timezone.utc)
    recovery=datetime(2035,1,2,12,tzinfo=timezone.utc)
    before_tasks=_count(db,'maintenance_tasks')
    before_alerts=_count(db,'calibration_alerts')
    start=time.perf_counter_ns()
    first_result=run_daily(db,first,{})
    initial_ms=(time.perf_counter_ns()-start)/1e6
    assert first_result['status'] in ('succeeded','already_completed')
    with ThreadPoolExecutor(max_workers=2) as pool:
        started=time.perf_counter_ns()
        concurrent=list(pool.map(lambda _:run_daily(db,first,{}),range(2)))
        concurrent_ms=(time.perf_counter_ns()-started)/1e6
    repeat_start=time.perf_counter_ns()
    repeated=run_daily(db,first,{})
    repeat_ms=(time.perf_counter_ns()-repeat_start)/1e6
    assert repeated['status']=='already_completed'
    with db._connect() as conn:
        conn.execute("""INSERT INTO calibration_scheduler_runs
          (local_date,status,worker_id,lease_until) VALUES (%s,'running',%s,%s)
          ON CONFLICT(local_date) DO UPDATE SET status='running',
          lease_until=excluded.lease_until""",
          (recovery.date(),uuid.uuid4(),recovery-timedelta(hours=1)))
    recovered_start=time.perf_counter_ns()
    recovered=run_daily(db,recovery,{})
    recovery_ms=(time.perf_counter_ns()-recovered_start)/1e6
    assert recovered['status']=='succeeded'
    with db._connect() as conn:
        duplicate=conn.execute("SELECT count(*)-count(DISTINCT fingerprint) n FROM calibration_alerts").fetchone()['n']
        run=conn.execute("SELECT status,attempt_count FROM calibration_scheduler_runs WHERE local_date=%s",
                         (recovery.date(),)).fetchone()
    after_tasks=_count(db,'maintenance_tasks')
    after_alerts=_count(db,'calibration_alerts')
    assert duplicate==0 and before_tasks==after_tasks
    assert run['status']=='succeeded' and run['attempt_count']>=2
    return {'scan_date_utc':first.date().isoformat(),'first_result':first_result,
            'first_execution_ms':initial_ms,'concurrent_results':concurrent,
            'two_concurrent_calls_wall_ms':concurrent_ms,'repeat_result':repeated,
            'repeat_execution_ms':repeat_ms,'expired_lease_recovery_result':recovered,
            'expired_lease_recovery_ms':recovery_ms,
            'alert_count_before':before_alerts,'alert_count_after':after_alerts,
            'alerts_inserted':after_alerts-before_alerts,
            'duplicate_fingerprints':duplicate,'maintenance_tasks_before':before_tasks,
            'maintenance_tasks_after':after_tasks}


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    result={'in_memory':in_memory(),'live_postgres':live()}
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(result,indent=2,default=str)+'\n',encoding='utf-8')
    print(json.dumps(result,indent=2,default=str))


if __name__=='__main__':
    main()
