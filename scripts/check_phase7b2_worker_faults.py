"""Opt-in real PostgreSQL interruption and fenced worker recovery checks."""
from __future__ import annotations

import json
import os
import re
import signal
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path

import psycopg
import services.api.app  # initialize router imports before jobs
import services.api.jobs as jobs_module
from services.api.jobs import claim, complete, execute
from services.api.repository import Conflict, Repository

ROOT = Path(__file__).resolve().parents[1]


def _wait(predicate, seconds=65):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        result = predicate()
        if result:
            return result
        time.sleep(0.2)
    raise TimeoutError("isolated worker condition not reached")


def _kill_tree(pid: int) -> None:
    # The Windows virtual-environment launcher creates a second Python process.
    # Killing only its shim would leave an unsupervised worker consuming jobs.
    subprocess.run(["taskkill","/T","/F","/PID",str(pid)],capture_output=True,timeout=15)


def _job(db):
    inv = uuid.uuid5(uuid.NAMESPACE_URL, "phase7b:p7b-smoke-7103-0:investigation")
    job = uuid.uuid4()
    with db._connect() as conn:
        previous = conn.execute("""SELECT start_at,baseline_end_at,end_at
          FROM investigation_jobs WHERE investigation_id=%s LIMIT 1""",(inv,)).fetchone()
        assert previous, "development smoke fixture missing"
        conn.execute("""INSERT INTO investigation_jobs(id,investigation_id,method,start_at,
          baseline_end_at,end_at) VALUES (%s,%s,'deterministic_rule',%s,%s,%s)""",
          (job,inv,previous["start_at"],previous["baseline_end_at"],previous["end_at"]))
    return job


def _state(db, job):
    with db._connect() as conn:
        return conn.execute("SELECT * FROM investigation_jobs WHERE id=%s",(job,)).fetchone()


def _assert_one(db, job):
    with db._connect() as conn:
        row=conn.execute("""SELECT j.status,j.attempt_count,j.lease_owner,j.lease_until,
          (SELECT count(*) FROM investigation_agent_runs r WHERE r.job_id=j.id) runs,
          (SELECT count(*) FROM investigation_job_attempts a WHERE a.job_id=j.id AND a.finished_at IS NULL) open_attempts
          FROM investigation_jobs j WHERE j.id=%s""",(job,)).fetchone()
    assert row["status"]=="succeeded" and row["runs"]==1 and row["open_attempts"]==0,row
    assert row["lease_owner"] is None and row["lease_until"] is None,row
    return {"attempts":row["attempt_count"],"runs":row["runs"],"open_attempts":row["open_attempts"]}


def main():
    if os.getenv("OPTITRACE_PHASE7B_ISOLATED")!="1" or ":15432/phase7b" not in os.getenv("OPTITRACE_POSTGRES_DSN",""):
        raise RuntimeError("isolated PostgreSQL only")
    db=Repository()
    env=os.environ.copy()
    env["OPTITRACE_ANOMALY_SCAN_ENABLED"]="0"
    compose=["docker","compose","-p","optitrace_phase7b","-f",str(ROOT/"compose.yaml"),
             "-f",env["OPTITRACE_PHASE7B_OVERRIDE"],"--env-file",env["OPTITRACE_PHASE7B_ENV"]]
    results={}
    with tempfile.TemporaryDirectory() as temp:
        folder=Path(temp)
        for point in ("after_snapshot","before_result_commit"):
            job=_job(db)
            marker=folder/(point+".marker")
            release=folder/(point+".release")
            local_env=dict(env,OPTITRACE_PHASE7B2_FAULT_POINT=point,
                OPTITRACE_PHASE7B2_FAULT_JOB=str(job),OPTITRACE_PHASE7B2_FAULT_MARKER=str(marker),
                OPTITRACE_PHASE7B2_FAULT_RELEASE=str(release))
            with (folder/(point+".log")).open("w",encoding="utf-8") as log:
                worker=subprocess.Popen([sys.executable,"-m","services.api.jobs"],cwd=ROOT,
                    env=local_env,stdout=log,stderr=subprocess.STDOUT)
                try:
                    try:
                        _wait(lambda: marker.exists() or worker.poll() is not None)
                    except TimeoutError as exc:
                        raise RuntimeError({"job_status":_state(db,job)["status"],
                            "worker_exit":worker.poll(),
                            "worker_log_tail":(folder/(point+".log")).read_text(encoding="utf-8")[-1500:]}) from exc
                    assert marker.exists(), {"job_status":_state(db,job)["status"],
                        "worker_exit":worker.poll(),
                        "worker_log_tail":(folder/(point+".log")).read_text(encoding="utf-8")[-1500:]}
                    assert _state(db,job)["status"]=="running"
                    subprocess.run(compose+["stop","postgres"],check=True,capture_output=True,timeout=45)
                    release.touch()
                    time.sleep(1)
                    assert worker.poll() is None, f"worker exited at {point}"
                    restarted=time.monotonic()
                    subprocess.run(compose+["start","--wait","postgres"],check=True,capture_output=True,timeout=90)
                    _wait(lambda:_state(db,job)["status"]=="succeeded",65)
                    assert worker.poll() is None
                    results[point]={"recovery_after_restart_seconds":round(time.monotonic()-restarted,3),
                                    **_assert_one(db,job),"worker_survived":True}
                finally:
                    if worker.poll() is None:
                        _kill_tree(worker.pid);worker.wait(timeout=10)
                    subprocess.run(compose+["start","--wait","postgres"],capture_output=True,timeout=90)

        # A real process death is supervised. Forcing the remaining lease to
        # expire is a test-only clock shortcut; production recovery may wait 15m.
        job=_job(db)
        marker=folder/"supervisor.marker"
        release=folder/"supervisor.release"
        local_env=dict(env,OPTITRACE_PHASE7B2_FAULT_POINT="after_snapshot",
            OPTITRACE_PHASE7B2_FAULT_JOB=str(job),OPTITRACE_PHASE7B2_FAULT_MARKER=str(marker),
            OPTITRACE_PHASE7B2_FAULT_RELEASE=str(release))
        with (folder/"supervisor.log").open("w+",encoding="utf-8") as output:
            supervisor=subprocess.Popen([sys.executable,"-m","scripts.supervise_worker"],cwd=ROOT,
                env=local_env,stdout=output,stderr=subprocess.STDOUT)
            try:
                _wait(marker.exists)
                output.flush()
                text=(folder/"supervisor.log").read_text(encoding="utf-8")
                pids=re.findall(r"worker started pid=(\d+)",text)
                assert pids,text
                _kill_tree(int(pids[-1]))
                release.touch()
                with db._connect() as conn:
                    conn.execute("UPDATE investigation_jobs SET lease_until=now()-interval '1 second' WHERE id=%s",(job,))
                started=time.monotonic()
                _wait(lambda:_state(db,job)["status"]=="succeeded",65)
                output.flush()
                restarts=len(re.findall(r"worker started pid=(\d+)",
                    (folder/"supervisor.log").read_text(encoding="utf-8")))
                assert restarts>=2 and supervisor.poll() is None,restarts
                results["supervisor_terminated_child"]={"forced_lease_recovery_seconds":round(time.monotonic()-started,3),
                    "worker_starts":restarts,**_assert_one(db,job)}
            finally:
                _kill_tree(supervisor.pid);supervisor.wait(timeout=20)

        # Competing claims, stale owner fencing and repeated lease exhaustion
        # are deterministic PostgreSQL transitions, not outage measurements.
        job=_job(db)
        old_owner,new_owner=uuid.uuid4(),uuid.uuid4()
        old=claim(db,old_owner)
        assert old and old["id"]==job
        assert claim(db,new_owner) is None
        with db._connect() as conn:
            conn.execute("UPDATE investigation_jobs SET lease_until=now()-interval '1 second' WHERE id=%s",(job,))
        new=claim(db,new_owner)
        assert new and new["id"]==job
        try:
            complete(db,old,old_owner,{},None)
            raise AssertionError("stale owner completed")
        except Conflict:
            pass
        execute(db,new,new_owner)
        results["competing_and_stale"]={"stale_owner_rejected":True,**_assert_one(db,job)}

        # This is a simulated lost transaction reply, distinct from stopping
        # PostgreSQL in the two tests above. The first completion really commits.
        reply_job=_job(db)
        reply_owner=uuid.uuid4()
        reply_claim=claim(db,reply_owner)
        assert reply_claim and reply_claim["id"]==reply_job
        original_complete=jobs_module.complete
        injected=[False]
        def lost_reply(*args,**kwargs):
            result=original_complete(*args,**kwargs)
            if not injected[0]:
                injected[0]=True
                raise psycopg.OperationalError("isolated simulated lost commit reply")
            return result
        jobs_module.complete=lost_reply
        try:
            execute(db,reply_claim,reply_owner)
        finally:
            jobs_module.complete=original_complete
        assert injected[0]
        results["simulated_lost_commit_reply"]={"first_commit_succeeded":True,
            **_assert_one(db,reply_job)}

        exhausted=_job(db)
        for _ in range(4):
            owner=uuid.uuid4()
            row=claim(db,owner)
            assert row and row["id"]==exhausted
            with db._connect() as conn:
                conn.execute("UPDATE investigation_jobs SET lease_until=now()-interval '1 second' WHERE id=%s",(exhausted,))
        assert claim(db,uuid.uuid4()) is None
        with db._connect() as conn:
            row=conn.execute("""SELECT j.status,j.error_code,j.lease_owner,j.lease_until,
              (SELECT count(*) FROM investigation_job_attempts a WHERE a.job_id=j.id AND a.finished_at IS NULL) open_attempts,
              (SELECT count(*) FROM audit_records a WHERE a.entity_id=j.id AND a.action='investigation_job.failed') failed_audits
              FROM investigation_jobs j WHERE j.id=%s""",(exhausted,)).fetchone()
        assert row["status"]=="failed" and row["error_code"]=="lease_losses_exhausted",row
        assert row["lease_owner"] is None and row["lease_until"] is None and row["open_attempts"]==0,row
        assert row["failed_audits"]==1,row
        results["repeated_lease_exhaustion"]={"attempts":4,"failed_audits":1,"open_attempts":0}

    output=ROOT/"data"/"phase7b2"/"worker_faults.json"
    output.parent.mkdir(parents=True,exist_ok=True)
    output.write_text(json.dumps(results,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(results))


if __name__=="__main__":
    main()
