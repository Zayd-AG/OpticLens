"""Corrected API benchmark on the isolated 1M canonical warehouse."""
import asyncio
import json
import os
import subprocess
import threading
import time
from pathlib import Path

from scripts.benchmark_api_model import api_run

if os.getenv("OPTITRACE_PHASE7B_ISOLATED") != "1":
    raise RuntimeError("isolated benchmark only")
samples=[]
stop=threading.Event()


def sample():
    while not stop.is_set():
        try:
            result=subprocess.run(["docker","stats","--no-stream","--format","{{json .}}",
                "optitrace_phase7b-clickhouse-1","optitrace_phase7b-postgres-1"],
                capture_output=True,text=True,timeout=10)
            if result.returncode==0:
                samples.append({"at":time.time(),"containers":[json.loads(x)
                                for x in result.stdout.splitlines()]})
        except Exception:
            pass
        stop.wait(2)


sampler=threading.Thread(target=sample,daemon=True)
sampler.start()
try:
    levels=tuple(int(x) for x in os.getenv("OPTITRACE_PHASE7B_API_LEVELS","1,4,16").split(","))
    outcome=asyncio.run(api_run("http://127.0.0.1:18000","phase7b-benchmark-token",levels))
finally:
    stop.set()
    sampler.join(timeout=12)
outcome["resource_samples"]=samples
outcome["conditions"]={"warehouse_attempts":1755075,"scale_unique_ids":1000000,
    "additional_evaluation_rows":31510,"method":"localhost HTTP; mixed five routes; 60 calls per concurrency",
    "cache":"15-second bounded ingestion snapshot"}
target=Path(os.getenv("OPTITRACE_PHASE7B_API_OUTPUT","data/phase7b/api_1m_corrected.json"))
target.write_text(json.dumps(outcome,indent=2)+"\n",encoding="utf-8")
print(json.dumps({level:{key:value for key,value in result.items() if key!="observations"}
                  for level,result in outcome["levels"].items()},indent=2))
