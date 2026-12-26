"""Populate only the isolated Phase 7B warehouse with scale-test attempts.

This direct warehouse load measures query behavior, not ingestion throughput.
"""
import os
import time
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from urllib.error import HTTPError

if os.getenv("OPTITRACE_PHASE7B_ISOLATED") != "1" or "127.0.0.1:18123" not in os.getenv("OPTITRACE_CLICKHOUSE_URL",""):
    raise RuntimeError("isolated scale load only")
query="""INSERT INTO optitrace.measurement_attempts
(attempt_id,measurement_id,payload_hash,normalized_hash,raw_payload,kafka_topic,
kafka_partition,kafka_offset,schema_version,validation_version,validation_status,
instrument_id,factory_id,device_time,metric_code,value_normalized,canonical_unit)
SELECT concat('phase7b-scale-',toString(number)),
toUUID(concat('00000000-0000-4000-8000-',right(concat('000000000000',toString(number%1000000)),12))),
hex(SHA256(toString(number%1000000))),hex(SHA256(toString(number%1000000))),
'{}','phase7b.scale',0,number,1,1,'valid',
toUUID(concat('11111111-1111-4111-8111-',right(concat('000000000000',toString(number%80)),12))),
concat('S',toString(number%3)),now64(6)-toIntervalSecond(number%2592000),
'optical_transmission',94+(number%100)*0.001,'percent'
FROM numbers(1723565) SETTINGS max_insert_block_size=10000"""
started=time.perf_counter()
request=Request(os.environ["OPTITRACE_CLICKHOUSE_URL"].rstrip('/')+'/?'+urlencode({"max_execution_time":240}),
    data=query.encode(),headers={"X-ClickHouse-User":os.environ["CLICKHOUSE_USER"],
                                 "X-ClickHouse-Key":os.environ["CLICKHOUSE_PASSWORD"]})
try:
    with urlopen(request,timeout=260) as response:
        response.read()
except HTTPError as exc:
    raise RuntimeError(exc.read().decode(errors="replace")[:1500]) from exc
print({"inserted_attempts":1723565,"unique_measurement_ids":1000000,
       "direct_warehouse_load_seconds":round(time.perf_counter()-started,3)})
