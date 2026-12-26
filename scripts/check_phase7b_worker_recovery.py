"""Opt-in real PostgreSQL idle/queued outage check in isolated Phase 7B Compose."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import uuid
from pathlib import Path

from services.api.repository import Repository

ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    if os.getenv("OPTITRACE_PHASE7B_ISOLATED") != "1" or ":15432/phase7b" not in os.getenv("OPTITRACE_POSTGRES_DSN", ""):
        raise RuntimeError("isolated worker test only")
    base = ["docker","compose","-p","optitrace_phase7b","-f",str(ROOT/"compose.yaml"),
        "-f",os.environ["OPTITRACE_PHASE7B_OVERRIDE"],"--env-file",os.environ["OPTITRACE_PHASE7B_ENV"]]
    db = Repository()
    os.environ["OPTITRACE_ANOMALY_SCAN_ENABLED"] = "0"
    logs = ROOT / "data" / "phase7b" / "worker_outage.log"
    logs.parent.mkdir(parents=True,exist_ok=True)
    with logs.open("w",encoding="utf-8") as log:
        worker = subprocess.Popen([sys.executable,"-m","services.api.jobs"],cwd=ROOT,
                                  env=os.environ.copy(),stdout=log,stderr=subprocess.STDOUT)
        try:
            time.sleep(2)
            assert worker.poll() is None,"worker exited before outage"
            stopped = time.monotonic()
            subprocess.run(base+["stop","postgres"],cwd=ROOT,check=True,capture_output=True,timeout=45)
            time.sleep(3)
            assert worker.poll() is None,"idle worker exited during database outage"
            subprocess.run(base+["start","--wait","postgres"],cwd=ROOT,check=True,capture_output=True,timeout=90)
            with db._connect() as conn:
                conn.execute("SELECT 1").fetchone()
            recovered = time.monotonic()-stopped
        finally:
            worker.terminate()
            worker.wait(timeout=10)
        # A queued investigation survives a second outage and is picked up on restart.
        inv = uuid.uuid5(uuid.NAMESPACE_URL,"phase7b:p7b-smoke-7103-0:investigation")
        job = uuid.uuid4()
        with db._connect() as conn:
            previous = conn.execute("""SELECT start_at,baseline_end_at,end_at
                FROM investigation_jobs WHERE investigation_id=%s LIMIT 1""",(inv,)).fetchone()
            assert previous,"development smoke fixture missing"
            conn.execute("""INSERT INTO investigation_jobs(id,investigation_id,method,
                start_at,baseline_end_at,end_at) VALUES (%s,%s,'deterministic_rule',%s,%s,%s)""",
                (job,inv,previous["start_at"],previous["baseline_end_at"],previous["end_at"]))
        subprocess.run(base+["stop","postgres"],cwd=ROOT,check=True,capture_output=True,timeout=45)
        worker = subprocess.Popen([sys.executable,"-m","services.api.jobs"],cwd=ROOT,
                                  env=os.environ.copy(),stdout=log,stderr=subprocess.STDOUT)
        try:
            time.sleep(3)
            assert worker.poll() is None,"worker exited while queued job was inaccessible"
            start = time.monotonic()
            subprocess.run(base+["start","--wait","postgres"],cwd=ROOT,check=True,capture_output=True,timeout=90)
            deadline = time.monotonic()+35
            status = None
            while time.monotonic()<deadline:
                with db._connect() as conn:
                    status = conn.execute("SELECT status FROM investigation_jobs WHERE id=%s",(job,)).fetchone()["status"]
                if status == "succeeded":
                    break
                time.sleep(0.5)
            assert status == "succeeded",status
            duration = time.monotonic()-start
            with db._connect() as conn:
                runs = conn.execute("SELECT count(*) n FROM investigation_agent_runs WHERE job_id=%s",(job,)).fetchone()["n"]
                attempts = conn.execute("SELECT count(*) n FROM investigation_job_attempts WHERE job_id=%s",(job,)).fetchone()["n"]
            assert runs == 1 and attempts == 1,(runs,attempts)
            print(json.dumps({"idle_outage_recovery_seconds":round(recovered,3),
                "queued_completion_after_restart_seconds":round(duration,3),
                "completed_runs":runs,"attempts":attempts,"log":str(logs)}))
        finally:
            worker.terminate()
            worker.wait(timeout=10)


if __name__ == "__main__":
    main()
