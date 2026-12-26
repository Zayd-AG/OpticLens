"""Opt-in malformed-record replay check on the isolated Phase 7B Spark stack."""
from __future__ import annotations

import json
import os
import subprocess
import uuid
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from confluent_kafka import Producer
from confluent_kafka.admin import AdminClient, NewTopic

from services.edge.vendors import VENDOR_A, adapt, canonical_json
from tests.test_edge import aster_record

ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    if os.getenv("OPTITRACE_PHASE7B_ISOLATED") != "1":
        raise RuntimeError("isolated stack opt-in required")
    suffix = uuid.uuid4().hex[:12]
    topic = "phase7b.malformed." + suffix
    bootstrap = "localhost:29092"
    admin = AdminClient({"bootstrap.servers":bootstrap,"broker.address.family":"v4"})
    for name in (topic,"measurements.normalized.v1","measurements.invalid.v1"):
        try:
            admin.create_topics([NewTopic(name,1,1)])[name].result(30)
        except Exception as exc:
            if "TOPIC_ALREADY_EXISTS" not in str(exc):
                raise
    source = aster_record()
    source["session_id"] = suffix
    event,_ = adapt(VENDOR_A,source,"2026-01-01T00:00:01Z")
    malformed = dict(event,device_time=1767225600)
    key = event["instrument_id"].encode()
    producer = Producer({"bootstrap.servers":bootstrap,"broker.address.family":"v4",
                         "acks":"all"})
    for value in (canonical_json(malformed),b"{broken",canonical_json(event)):
        producer.produce(topic,key=key,value=value,headers={"contract_version":b"1"})
    assert producer.flush(20) == 0
    base = ["docker","compose","-p","optitrace_phase7b","-f",str(ROOT/"compose.yaml"),
        "-f",os.environ["OPTITRACE_PHASE7B_OVERRIDE"],"--env-file",os.environ["OPTITRACE_PHASE7B_ENV"]]
    command = base + ["--profile","stream","run","--rm","--no-deps","-e","STREAM_ONCE=1",
        "-e",f"RAW_TOPIC={topic}","-e",f"SPARK_CHECKPOINT_DIR=/opt/optitrace/checkpoints/{suffix}","spark"]
    first = subprocess.run(command,cwd=ROOT,text=True,capture_output=True,timeout=360)
    if first.returncode:
        raise RuntimeError("Spark failed: " + first.stderr[-2500:])
    second = subprocess.run(command,cwd=ROOT,text=True,capture_output=True,timeout=360)
    if second.returncode:
        raise RuntimeError("Spark checkpoint replay failed: " + second.stderr[-2500:])
    query = """SELECT validation_status,count() n FROM optitrace.measurement_attempts
      WHERE kafka_topic={topic:String} GROUP BY validation_status FORMAT JSONEachRow"""
    url = "http://127.0.0.1:18123/?"+urlencode({"param_topic":topic})
    req = Request(url,data=query.encode(),headers={"X-ClickHouse-User":os.environ["CLICKHOUSE_USER"],
                                            "X-ClickHouse-Key":os.environ["CLICKHOUSE_PASSWORD"]})
    with urlopen(req,timeout=30) as response:
        counts = {row["validation_status"]:row["n"] for row in
                  (json.loads(line) for line in response.read().splitlines())}
    assert counts == {"invalid":2,"valid":1},counts
    print(json.dumps({"topic":topic,"attempts":counts,"checkpoint_replay":"stable",
                      "canonical_valid":1}))


if __name__ == "__main__":
    main()
