"""Compare isolated scanner report coverage to the separate synthetic scorer."""
import json
import os
from collections import Counter
from pathlib import Path

import psycopg

from services.agent.evaluate import _id

if os.getenv("OPTITRACE_PHASE7B_ISOLATED") != "1" or ":15432/phase7b" not in os.getenv("OPTITRACE_POSTGRES_DSN",""):
    raise RuntimeError("isolated scorer only")
cases=[json.loads(line) for line in Path("data/phase7b/operational_workflow_fresh.jsonl").read_text().splitlines()]
labels={_id(row["case_id"],"instrument"):row["truth"] for row in cases}
with psycopg.connect(os.environ["OPTITRACE_POSTGRES_DSN"]) as connection:
    ids={str(row[0]) for row in connection.execute("""SELECT instrument_id FROM anomaly_reports
        WHERE algorithm_version='spc_individuals_v1'""")}
counts=Counter(labels[identity] for identity in ids if identity in labels)
result={"reports":len(ids),"by_truth":dict(counts),
    "clean_cases_with_report":counts["no_signal"],
    "clean_report_rate":counts["no_signal"]/sum(x["truth"]=="no_signal" for x in cases)}
Path("data/phase7b/anomaly_scan_score.json").write_text(json.dumps(result,indent=2)+"\n")
print(json.dumps(result))
