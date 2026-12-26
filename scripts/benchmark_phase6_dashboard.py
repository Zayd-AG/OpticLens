"""Warehouse-backed API reconciliation at frozen supplemental workload sizes."""
from __future__ import annotations

import argparse
import json
import os
import statistics
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx

from scripts.seed_dashboard import env
import services.api.app  # Initialize the registered dashboard router first.
from services.api.dashboard import _ch
from services.edge.vendors import VENDOR_A, adapt, canonical_json
from services.stream.normalize import normalize, raw_validator
from services.stream.sink import write_clickhouse

ROOT=Path(__file__).resolve().parents[1]


def timed_get(client: httpx.Client, path: str, params: dict, repeats: int = 3):
    samples=[]
    value=None
    for _ in range(repeats):
        started=time.perf_counter_ns()
        response=client.get(path,params=params)
        samples.append((time.perf_counter_ns()-started)/1e6)
        response.raise_for_status()
        value=response.json()
    return value,{'samples_ms':samples,'median_ms':statistics.median(samples)}


def workload(size: int, client: httpx.Client, instrument: str, factory_id: str) -> dict:
    # January/February/March 2022 are disjoint event-time windows and outside
    # accepted Phase 3/4/5B evaluation windows. A unique boot avoids collision
    # if the benchmark is rerun; labels never appear in a warehouse payload.
    month={120:1,600:2,1200:3}[size]
    begin=datetime(2022,month,1,tzinfo=timezone.utc)
    end=begin+timedelta(days=1)
    session='phase6-dashboard-'+str(uuid.uuid4())
    validator=raw_validator(ROOT/'contracts')
    ingested=datetime.now(timezone.utc)-timedelta(seconds=20)
    prepared=[]
    injected={'base':size,'duplicate':0,'conflict':0,'invalid_unit':0,'missing_optional':0}
    for i in range(size):
        device=begin+timedelta(seconds=i)
        source={'factory_id':'F901','instrument_id':instrument,
                'session_id':session,'sample_seq':str(i),
                'cycle_id':str(uuid.uuid5(uuid.NAMESPACE_URL,f'{session}:{i}')),
                'device_time':device.isoformat().replace('+00:00','Z'),
                'product_id':f'P{i:06d}','lot_id':'B001','recipe_id':'R01',
                'operator_id':str(uuid.uuid5(uuid.NAMESPACE_URL,'phase6-benchmark-operator')),
                'metric_code':'optical_transmission',
                'reading':f'{94.2+(i%7)*0.001:.4f}',
                'unit':'percent','ambient_temp_c':'22.0'}
        if i%10==1:
            for field in ('operator_id','lot_id','ambient_temp_c'):
                source.pop(field)
            injected['missing_optional']+=1
        event,_=adapt(VENDOR_A,source,(device+timedelta(seconds=1)).isoformat().replace('+00:00','Z'))
        if i%20==0:
            event['unit']='degree'
            injected['invalid_unit']+=1
        prepared.append(event)
        if i%25==3:
            prepared.append(event.copy())
            injected['duplicate']+=1
        if i%50==2:
            conflict_source=dict(source,reading='94.9000')
            conflict,_=adapt(VENDOR_A,conflict_source,
                             (device+timedelta(seconds=1)).isoformat().replace('+00:00','Z'))
            prepared.append(conflict)
            injected['conflict']+=1
    rows=[]
    for offset,event in enumerate(prepared):
        row,_,_=normalize(canonical_json(event),str(event['instrument_id']).encode(),
                          session,0,offset,ingested,validator,
                          [('contract_version',str(event['schema_version']).encode())])
        rows.append(row)
    assert sum(x['validation_status']=='invalid' for x in rows)==injected['invalid_unit']
    assert all(x['late_arrival'] for x in rows)
    started=time.perf_counter_ns()
    for at in range(0,len(rows),500):
        write_clickhouse(rows[at:at+500],os.getenv('OPTITRACE_CLICKHOUSE_URL','http://127.0.0.1:8123').rstrip('/'),
                         os.environ['CLICKHOUSE_USER'],os.environ['CLICKHOUSE_PASSWORD'])
    insert_ms=(time.perf_counter_ns()-started)/1e6

    window={'start':begin.isoformat(),'end':end.isoformat(),'factory_id':factory_id}
    independent=_ch("""SELECT count() measurements,countIf(isNull(operator_id)) missing_operator,
      countIf(isNull(lot_id) AND isNull(reference_id)) missing_batch,
      countIf(isNull(ambient_temp_c)) missing_environment
      FROM optitrace.canonical_analysis_v1 WHERE factory_id='F901'
      AND device_time>=parseDateTime64BestEffort({start:String})
      AND device_time<parseDateTime64BestEffort({end:String})""",
      {'start':window['start'],'end':window['end']})[0]
    independent_ids={x['measurement_id'] for x in _ch("""SELECT measurement_id
      FROM optitrace.canonical_analysis_v1 WHERE factory_id='F901'
      AND instrument_id={instrument:UUID}
      AND device_time>=parseDateTime64BestEffort({start:String})
      AND device_time<parseDateTime64BestEffort({end:String}) LIMIT 10000""",
      {'instrument':instrument,'start':window['start'],'end':window['end']})}
    health,health_time=timed_get(client,'/dashboard/ingestion',window)
    metadata=health['warehouse']['metadata_completeness']
    matching={key:metadata[key]==independent[key] for key in
              ('measurements','missing_operator','missing_batch','missing_environment')}
    assert all(matching.values()),(metadata,independent)
    ids=set()
    page_times=[]
    offset=0
    while True:
        page,elapsed=timed_get(client,f'/dashboard/instruments/{instrument}/measurements',
                               {'metric_code':'optical_transmission','start':window['start'],
                                'end':window['end'],'limit':500,'offset':offset},repeats=1)
        page_times.extend(elapsed['samples_ms'])
        ids.update(x['measurement_id'] for x in page['items'])
        if not page['has_more']:
            break
        offset+=500
    assert ids==independent_ids
    expected=size-injected['invalid_unit']-injected['conflict']
    assert len(ids)==expected,(len(ids),expected)
    return {'primary_events':size,'attempt_rows':len(rows),'injected':injected,
            'kafka_topic':session,'factory_id':factory_id,'instrument_id':instrument,
            'event_start':window['start'],'event_end':window['end'],
            'warehouse_insert_ms':insert_ms,
            'independent_warehouse':independent,
            'api_metadata':metadata,'metadata_field_matches':matching,
            'canonical_expected':expected,'canonical_independent':len(independent_ids),
            'api_paginated_measurements':len(ids),'canonical_id_mismatches':len(ids.symmetric_difference(independent_ids)),
            'ingestion_api_latency':health_time,
            'measurement_page_latency_ms':page_times,
            'measurement_page_median_ms':statistics.median(page_times)}


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    env()
    token=os.environ.get('PHASE6_BENCHMARK_TOKEN')
    if not token:
        raise RuntimeError('PHASE6_BENCHMARK_TOKEN must be set for local API reads')
    factory_id=str(uuid.uuid5(uuid.NAMESPACE_URL,'optitrace:dashboard:F901'))
    with httpx.Client(base_url='http://127.0.0.1:8000',
                      headers={'Authorization':'Bearer '+token},timeout=30) as client:
        inventory=client.get('/dashboard/instruments',params={'factory_id':factory_id,'limit':1})
        inventory.raise_for_status()
        instrument=inventory.json()['items'][0]['id']
        result={'benchmark':'phase6_supplemental_dashboard_v1',
                'sizes':[workload(size,client,instrument,factory_id) for size in (120,600,1200)]}
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(result,indent=2,default=str)+'\n',encoding='utf-8')
    print(json.dumps({'sizes':[{k:v for k,v in item.items() if k not in ('kafka_topic','measurement_page_latency_ms')}
                                for item in result['sizes']]},indent=2,default=str))


if __name__=='__main__':
    main()
