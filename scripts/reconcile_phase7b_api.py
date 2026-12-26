"""Independently compare isolated ingestion API totals to canonical ClickHouse."""
import json
import os

import httpx

import services.api.app
from services.api.dashboard import _ch

if os.getenv("OPTITRACE_PHASE7B_ISOLATED") != "1" or "127.0.0.1:18123" not in os.getenv("OPTITRACE_CLICKHOUSE_URL",""):
    raise RuntimeError("isolated reconciliation only")
response=httpx.get("http://127.0.0.1:18000/dashboard/ingestion",
    headers={"Authorization":"Bearer phase7b-benchmark-token"},timeout=30)
assert response.status_code==200,response.text
warehouse=response.json()["warehouse"]
scope=response.json()["scope"]
attempts=_ch("SELECT count() n FROM optitrace.measurement_attempts",{},timeout=30)[0]["n"]
canonical=_ch("SELECT count() n FROM optitrace.canonical_analysis_v3",{},timeout=30)[0]["n"]
window_canonical=_ch("""SELECT count() n FROM optitrace.canonical_analysis_v3 WHERE
    device_time>=parseDateTime64BestEffort({start:String}) AND
    device_time<parseDateTime64BestEffort({end:String})""",
    {"start":scope["start"],"end":scope["end"]},timeout=30)[0]["n"]
conflicts=_ch("SELECT count() n FROM optitrace.measurement_conflicts_v2",{},timeout=30)[0]["n"]
duplicates=_ch("""SELECT countIf(isNotNull(measurement_id))-
    uniqExactIf(measurement_id,isNotNull(measurement_id)) n
    FROM optitrace.measurement_attempts""",{},timeout=30)[0]["n"]
assert warehouse["attempts"]==attempts,(warehouse["attempts"],attempts)
assert warehouse["metadata_completeness"]["measurements"]==window_canonical
assert warehouse["conflicts_global"]==conflicts
assert warehouse["duplicate_deliveries"]==duplicates
result={"attempts":attempts,"canonical_measurements":canonical,
    "window_canonical_measurements":window_canonical,
    "duplicate_deliveries":duplicates,"conflicts":conflicts,
    "api_status":warehouse["status"],"reconciled":True}
target=os.getenv("OPTITRACE_RECONCILIATION_OUTPUT","data/phase7b2/api_reconciliation.json")
os.makedirs(os.path.dirname(target),exist_ok=True)
open(target,"w").write(json.dumps(result,indent=2)+"\n")
print(json.dumps(result))
