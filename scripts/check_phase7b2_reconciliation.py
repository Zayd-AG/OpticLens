"""API-to-ledger reconciliation on corrected scale and identity fault fixtures."""
from __future__ import annotations

import json
import os
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi.testclient import TestClient

import services.api.app
from services.api.app import app
from services.api.dashboard import _ch, _ingestion_data
from services.api.repository import Repository

ROOT=Path(__file__).resolve().parents[1]


def _factory(db: Repository, code: str, instrument: uuid.UUID) -> uuid.UUID:
    with db._connect() as conn:
        row=conn.execute("SELECT id FROM factories WHERE code=%s",(code,)).fetchone()
        identity=row["id"] if row else uuid.uuid5(uuid.NAMESPACE_URL,"phase7b2:factory:"+code)
        if not row:
            conn.execute("INSERT INTO factories(id,code,name) VALUES (%s,%s,%s)",
                         (identity,code,"Isolated "+code))
        conn.execute("""INSERT INTO instruments(id,factory_id,serial,instrument_type,installed_at)
          VALUES (%s,%s,%s,'test_instrument',%s) ON CONFLICT(id) DO NOTHING""",
          (instrument,identity,"phase7b2-"+str(instrument)[:8],datetime.now(timezone.utc)-timedelta(days=40)))
    return identity


def _get(client, path):
    response=client.get(path,headers={"Authorization":"Bearer phase7b-benchmark-token"})
    assert response.status_code==200,(path,response.status_code,response.text[:500])
    return response.json()


def main():
    if (os.getenv("OPTITRACE_PHASE7B_ISOLATED")!="1"
            or ":15432/phase7b" not in os.getenv("OPTITRACE_POSTGRES_DSN", "")):
        raise RuntimeError("isolated PostgreSQL only")
    os.environ["OPTITRACE_API_TOKEN"]="phase7b-benchmark-token"
    db=Repository()
    scale_instrument=uuid.UUID("11111111-1111-4111-8111-000000000000")
    fixture_instrument=uuid.UUID(int=1)
    scale_factory=_factory(db,"S0",scale_instrument)
    fixture_factory=_factory(db,"F01",fixture_instrument)
    client=TestClient(app)
    outcome={}

    os.environ["OPTITRACE_CLICKHOUSE_URL"]="http://127.0.0.1:28123"
    _ingestion_data.cache_clear()
    scale=_get(client,"/dashboard/ingestion")["warehouse"]
    assert scale["status"]=="available"
    assert scale["attempts"]==1723565 and scale["duplicate_deliveries"]==723565
    assert scale["metadata_completeness"]["measurements"]==1000000
    assert scale["conflicts_global"]==0 and scale["invalid_attempts"]==0
    scoped=_get(client,f"/dashboard/ingestion?factory_id={scale_factory}")["warehouse"]
    expected=_ch("""SELECT count() attempts,uniqExact(measurement_id) measurements
      FROM optitrace.measurement_attempts WHERE factory_id='S0'""",{})[0]
    assert scoped["attempts"]==expected["attempts"]
    assert scoped["metadata_completeness"]["measurements"]==expected["measurements"]
    start=(datetime.now(timezone.utc)-timedelta(days=1)).isoformat().replace("+00:00","Z")
    end=(datetime.now(timezone.utc)+timedelta(days=1)).isoformat().replace("+00:00","Z")
    history=_get(client,f"/dashboard/instruments/{scale_instrument}/measurements?metric_code=optical_transmission&start={start}&end={end}")
    assert history["items"] and history["items"][0]["measurement_id"]=="00000000-0000-4000-8000-000000000000"
    assert history["items"][0]["delivery_attempts"]==2
    empty=_get(client,f"/dashboard/instruments/{scale_instrument}/measurements?metric_code=optical_transmission&start=2010-01-01T00:00:00Z&end=2010-01-02T00:00:00Z")
    assert not empty["items"]
    outcome["corrected_scale"]={"attempts":scale["attempts"],"canonical":scale["metadata_completeness"]["measurements"],
        "duplicates":scale["duplicate_deliveries"],"conflicts":scale["conflicts_global"],
        "invalid":scale["invalid_attempts"],"factory_attempts":scoped["attempts"],
        "factory_canonical":scoped["metadata_completeness"]["measurements"],
        "instrument_page_rows":len(history["items"]),"first_measurement_attempts":history["items"][0]["delivery_attempts"],
        "empty_date_count":len(empty["items"])}

    # Use the earlier isolated Kafka/Spark ledger for quarantine, late arrival
    # and genuine conflict checks. It also contains the intentionally flawed
    # old direct-load scale fixture; scope by test topic and factory.
    os.environ["OPTITRACE_CLICKHOUSE_URL"]="http://127.0.0.1:18123"
    _ingestion_data.cache_clear()
    topic=json.loads((ROOT/"data/phase7b2/identity_real_stack.json").read_text())["topic"]
    direct=_ch("""SELECT count() attempts,countIf(validation_status='invalid') invalid,
      countIf(late_arrival=1) late FROM optitrace.measurement_attempts
      WHERE kafka_topic={topic:String}""",{"topic":topic})[0]
    assert direct=={"attempts":14,"invalid":2,"late":13},direct
    ids=_ch("""SELECT groupUniqArray(measurement_id) ids FROM optitrace.measurement_attempts
      WHERE kafka_topic={topic:String} AND isNotNull(measurement_id)""",{"topic":topic})[0]["ids"]
    canonical=_ch("SELECT count() n FROM optitrace.canonical_analysis_v3 WHERE measurement_id IN ({ids:Array(UUID)})",
                  {"ids":ids})[0]["n"]
    conflicts=_ch("SELECT count() n FROM optitrace.measurement_conflicts_v2 WHERE measurement_id IN ({ids:Array(UUID)})",
                  {"ids":ids})[0]["n"]
    assert canonical==3 and conflicts==4
    fixture_history=_get(client,f"/dashboard/instruments/{fixture_instrument}/measurements?metric_code=optical_transmission&start=2026-01-01T00:00:00Z&end=2026-01-02T00:00:00Z")
    assert any(x["delivery_attempts"]==3 for x in fixture_history["items"]),fixture_history
    outcome["identity_topic"]={"physical_attempts":direct["attempts"],"invalid":direct["invalid"],
        "late":direct["late"],"canonical":canonical,"genuine_conflicts":conflicts,
        "instrument_history_contains_recollection":True,"factory_id":str(fixture_factory)}
    target=ROOT/"data/phase7b2/reconciliation.json"
    target.write_text(json.dumps(outcome,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(outcome))


if __name__=="__main__":
    main()
