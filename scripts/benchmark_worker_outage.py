"""Controlled local PostgreSQL outage reproduction; does not change worker code."""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import psycopg

from scripts.seed_dashboard import env

ROOT=Path(__file__).resolve().parents[1]
PRIOR_JOB='629b4bdb-7d4b-477d-b907-ed8d066995a3'


def utc():
    return datetime.now(timezone.utc).isoformat()


def docker(*args: str):
    result=subprocess.run(['docker','compose',*args],cwd=ROOT,capture_output=True,text=True,timeout=90)
    if result.returncode:
        raise RuntimeError(f'docker compose {args} failed: {result.stderr[-1000:]}')
    return result


def snapshot():
    with psycopg.connect(os.environ['OPTITRACE_POSTGRES_DSN'],connect_timeout=5) as db:
        states={status:count for status,count in db.execute('SELECT status,count(*) FROM investigation_jobs GROUP BY status')}
        attempts=db.execute('SELECT count(*) FROM investigation_job_attempts').fetchone()[0]
        runs=db.execute('SELECT count(*) FROM investigation_agent_runs WHERE job_id IS NOT NULL').fetchone()[0]
        duplicate_runs=db.execute('SELECT count(*) FROM (SELECT job_id FROM investigation_agent_runs WHERE job_id IS NOT NULL GROUP BY job_id HAVING count(*)>1) d').fetchone()[0]
        prior=db.execute('SELECT id,status,attempt_count,result_run_id,created_at,updated_at FROM investigation_jobs WHERE id=%s',(PRIOR_JOB,)).fetchone()
        prior_attempts=db.execute('SELECT attempt,outcome,error_code,started_at,finished_at FROM investigation_job_attempts WHERE job_id=%s ORDER BY attempt',(PRIOR_JOB,)).fetchall()
        return {'states':states,'attempt_count':attempts,'run_count':runs,'duplicate_run_jobs':duplicate_runs,
                'prior_queued_job':list(map(str,prior)) if prior else None,
                'prior_job_attempts':[[str(v) for v in row] for row in prior_attempts]}


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    args.output=args.output.resolve()
    env()
    args.output.parent.mkdir(parents=True,exist_ok=True)
    log=args.output.with_name(args.output.stem+'_worker_failure.log')
    recovery_log=args.output.with_name(args.output.stem+'_worker_recovery.log')
    artifact={'started_at':utc(),'failure_log':str(log.relative_to(ROOT)),
              'recovery_log':str(recovery_log.relative_to(ROOT)),'status':'running'}
    stopped=False
    worker=None
    with log.open('w',encoding='utf-8') as output:
        try:
            artifact['before']=snapshot()
            worker=subprocess.Popen([sys.executable,'-m','scripts.serve_worker'],cwd=ROOT,
                stdout=output,stderr=subprocess.STDOUT,creationflags=subprocess.CREATE_NO_WINDOW)
            artifact['test_worker_pid']=worker.pid
            time.sleep(3)
            artifact['worker_alive_before_stop']=worker.poll() is None
            started=time.perf_counter()
            docker('stop','postgres')
            stopped=True
            artifact['postgres_stopped_at']=utc()
            artifact['postgres_stop_seconds']=round(time.perf_counter()-started,3)
            try:
                artifact['worker_exit_code']=worker.wait(timeout=30)
                artifact['worker_exit_after_stop_seconds']=round(time.perf_counter()-started,3)
            except subprocess.TimeoutExpired:
                artifact['worker_exit_code']=None
                artifact['worker_still_alive_after_30_seconds']=True
        except Exception as exc:
            artifact['status']='failed'
            artifact['error']={'type':type(exc).__name__,'message':str(exc)}
        finally:
            if stopped:
                started=time.perf_counter()
                try:
                    docker('start','postgres')
                    for _ in range(40):
                        try:
                            artifact['after']=snapshot()
                            artifact['postgres_ready_at']=utc()
                            artifact['postgres_recovery_seconds']=round(time.perf_counter()-started,3)
                            break
                        except psycopg.Error:
                            time.sleep(1)
                    else:
                        artifact['recovery_error']='PostgreSQL not queryable within 40 seconds'
                except Exception as exc:
                    artifact['recovery_error']=str(exc)
    if 'after' in artifact:
        with recovery_log.open('w',encoding='utf-8') as output:
            recovery=subprocess.Popen([sys.executable,'-m','scripts.serve_worker'],cwd=ROOT,
                stdout=output,stderr=subprocess.STDOUT,creationflags=subprocess.CREATE_NO_WINDOW)
        time.sleep(3)
        artifact['recovery_worker_pid']=recovery.pid
        artifact['recovery_worker_alive_after_3_seconds']=recovery.poll() is None
        artifact['status']='completed' if artifact.get('worker_exit_code') is not None else 'partial'
    artifact['ended_at']=utc()
    args.output.write_text(json.dumps(artifact,indent=2,default=str)+'\n',encoding='utf-8')
    print(json.dumps({k:v for k,v in artifact.items() if k not in ('before','after')},default=str))


if __name__=='__main__':
    main()
