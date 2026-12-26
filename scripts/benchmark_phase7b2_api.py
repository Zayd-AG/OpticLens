"""Functional API benchmark on the isolated corrected-material 1M fixture."""
import asyncio
import json
import os
from pathlib import Path

import services.api.app  # initialize routers before dashboard helper import
from scripts.benchmark_api_model import api_run
from services.api.dashboard import _ch

if (os.getenv("OPTITRACE_PHASE7B2_ISOLATED") != "1"
        or "127.0.0.1:28123" not in os.getenv("OPTITRACE_CLICKHOUSE_URL", "")):
    raise RuntimeError("fresh isolated warehouse only")

levels = tuple(int(value) for value in os.getenv("OPTITRACE_PHASE7B2_API_LEVELS", "1,4,16").split(","))
outcome = asyncio.run(api_run("http://127.0.0.1:18001", "phase7b-benchmark-token", levels))
outcome["conditions"] = {"method": "localhost HTTP; five mixed routes; 60 calls per level",
    "fixture": "direct-load 1M IDs; each replay has identical material fields",
    "not_ingestion_throughput": True, "cache": "15-second aligned ingestion snapshot",
    "attempts": _ch("SELECT count() n FROM optitrace.measurement_attempts", {}, timeout=30)[0]["n"],
    "canonical_v2": _ch("SELECT count() n FROM optitrace.canonical_analysis_v3", {}, timeout=30)[0]["n"],
    "conflicts_v2": _ch("SELECT count() n FROM optitrace.measurement_conflicts_v2", {}, timeout=30)[0]["n"]}
target = Path(os.getenv("OPTITRACE_PHASE7B2_API_OUTPUT", "data/phase7b2/api_1m_mixed.json"))
target.parent.mkdir(parents=True, exist_ok=True)
target.write_text(json.dumps(outcome, indent=2) + "\n", encoding="utf-8")
print(json.dumps({"conditions": outcome["conditions"],
    "levels": {k:{name:value for name,value in v.items() if name!="observations"}
               for k,v in outcome["levels"].items()}}))
