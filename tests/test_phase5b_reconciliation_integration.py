"""Opt-in API versus independent PostgreSQL/ClickHouse reconciliation."""
from __future__ import annotations

import json
import os
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from scripts.seed_dashboard import env
from services.edge.vendors import VENDOR_A, adapt, canonical_json
from services.stream.normalize import normalize, raw_validator
from services.stream.sink import write_clickhouse
from tests.test_edge import aster_record


@pytest.mark.skipif(os.getenv('OPTITRACE_PHASE5B_INTEGRATION') != '1',
                    reason='requires seeded PostgreSQL and ClickHouse')
def test_dashboard_reconciles_duplicate_conflict_missing_and_late_data(monkeypatch):
    env()
    from services.api.app import app
    from services.api.dashboard import _ch
    from services.api.repository import Repository

    cases=json.loads(Path('data/phase3/warehouse_acceptance/cases.json').read_text())
    case=next(c for c in reversed(cases) if c['factory_id']=='F901')
    monkeypatch.setenv('OPTITRACE_API_TOKEN','phase5b-reconcile')
    monkeypatch.setenv('OPTITRACE_API_ACTOR_ID',case['primary_operator'])
    client=TestClient(app)
    auth={'Authorization':'Bearer phase5b-reconcile'}
    validator=raw_validator(Path('contracts'))
    topic='phase5b.reconcile.'+uuid.uuid4().hex
    event_at='2023-05-01T12:00:00Z'
    collector_at='2023-05-01T12:00:01Z'
    kafka_at=datetime.now(timezone.utc)-timedelta(seconds=30)
    source=aster_record()
    source.update(factory_id='F901',instrument_id=case['suspect_id'],session_id=topic,device_time=event_at)
    missing=dict(source,sample_seq='1')
    for field in ('operator_id','lot_id','ambient_temp_c'):
        missing.pop(field)
    valid_optional,_=adapt(VENDOR_A,missing,collector_at)
    conflict_a,_=adapt(VENDOR_A,dict(source,sample_seq='2'),collector_at)
    conflict_b,_=adapt(VENDOR_A,dict(source,sample_seq='2',reading='94.3500'),collector_at)
    invalid,_=adapt(VENDOR_A,dict(source,sample_seq='3'),collector_at)
    invalid.pop('unit')
    valid_v1,_=adapt(VENDOR_A,dict(source,sample_seq='4'),collector_at)
    events=[valid_optional,valid_optional,conflict_a,conflict_b,invalid,valid_v1]
    rows=[]
    for offset,event in enumerate(events):
        row,_,_=normalize(canonical_json(event),str(event['instrument_id']).encode(),
                          topic,0,offset,kafka_at,validator,
                          [('contract_version',str(event['schema_version']).encode())])
        rows.append(row)
    assert [row['validation_status'] for row in rows]==['valid','valid','valid','valid','invalid','valid']
    assert all(row['late_arrival'] for row in rows)
    write_clickhouse(rows,os.getenv('OPTITRACE_CLICKHOUSE_URL','http://127.0.0.1:8123').rstrip('/'),
                     os.environ['CLICKHOUSE_USER'],os.environ['CLICKHOUSE_PASSWORD'])

    start='2023-05-01T00:00:00Z';end='2023-05-02T00:00:00Z'
    api=client.get(f"/dashboard/instruments/{case['suspect_id']}/measurements",
                   params={'metric_code':'optical_transmission','start':start,'end':end,'limit':100},headers=auth)
    assert api.status_code==200,api.text
    independent=_ch("""SELECT count() n,countIf(isNull(operator_id)) missing_operator,
        countIf(isNull(lot_id)) missing_batch,countIf(isNull(ambient_temp_c)) missing_environment
        FROM optitrace.canonical_analysis_v1 WHERE factory_id='F901'
        AND instrument_id={instrument:UUID} AND device_time>=parseDateTime64BestEffort({start:String})
        AND device_time<parseDateTime64BestEffort({end:String})""",
        {'instrument':case['suspect_id'],'start':start,'end':end})[0]
    assert len(api.json()['items'])==independent['n']
    ids={x['measurement_id'] for x in api.json()['items']}
    assert valid_optional['measurement_id'] in ids and valid_v1['measurement_id'] in ids
    assert conflict_a['measurement_id'] not in ids and invalid['measurement_id'] not in ids
    other=client.get('/dashboard/instruments',params={'factory_id':str(uuid.uuid5(uuid.NAMESPACE_URL,'optitrace:dashboard:F902')),'limit':1},headers=auth)
    assert other.status_code==200 and all(x['factory_id']!=str(uuid.uuid5(uuid.NAMESPACE_URL,'optitrace:dashboard:F901')) for x in other.json()['items'])

    health=client.get('/dashboard/ingestion',params={'start':start,'end':end,
        'factory_id':str(uuid.uuid5(uuid.NAMESPACE_URL,'optitrace:dashboard:F901'))},headers=auth)
    assert health.status_code==200,health.text
    completeness=health.json()['warehouse']['metadata_completeness']
    assert completeness['measurements']>=independent['n']
    assert completeness['missing_operator']>=independent['missing_operator']
    assert completeness['missing_batch']>=independent['missing_batch']
    assert completeness['missing_environment']>=independent['missing_environment']
    assert health.json()['warehouse']['conflicts_global']>=1
    day_start=(kafka_at-timedelta(minutes=2)).isoformat()
    day_end=(kafka_at+timedelta(minutes=2)).isoformat()
    ingest=client.get('/dashboard/ingestion',params={'start':day_start,'end':day_end},headers=auth)
    assert ingest.status_code==200
    ledger=_ch("""SELECT count() attempts,countIf(validation_status='invalid') invalid_attempts,
       countIf(late_arrival=1) late_attempts FROM optitrace.measurement_attempts
       WHERE ingested_at>=parseDateTime64BestEffort({start:String}) AND
       ingested_at<parseDateTime64BestEffort({end:String})""",{'start':day_start,'end':day_end})[0]
    warehouse=ingest.json()['warehouse']
    assert warehouse['attempts']==ledger['attempts']
    assert warehouse['invalid_attempts']==ledger['invalid_attempts']
    assert warehouse['late_attempts']==ledger['late_attempts']
    assert warehouse['duplicate_deliveries']>=1 and warehouse['schema_drift']['incidents']>=1
    f902=uuid.uuid5(uuid.NAMESPACE_URL,'optitrace:dashboard:F902')
    other_factory=client.get('/dashboard/ingestion',params={'start':start,'end':end,
        'factory_id':str(f902)},headers=auth)
    assert other_factory.status_code==200
    f902_count=_ch("""SELECT count() n FROM optitrace.canonical_analysis_v1 WHERE factory_id='F902'
      AND device_time>=parseDateTime64BestEffort({start:String})
      AND device_time<parseDateTime64BestEffort({end:String})""",{'start':start,'end':end})[0]['n']
    assert other_factory.json()['warehouse']['metadata_completeness']['measurements']==f902_count

    factory_id=uuid.uuid5(uuid.NAMESPACE_URL,'optitrace:dashboard:F901')
    overview=client.get('/dashboard/overview',params={'factory_id':str(factory_id),
        'start':'2025-01-01T00:00:00Z','end':'2025-12-28T00:00:00Z'},headers=auth)
    assert overview.status_code==200
    with Repository()._connect() as conn:
        expected=conn.execute('SELECT count(*) n FROM instruments WHERE factory_id=%s',(factory_id,)).fetchone()['n']
        assert overview.json()['operational']['instruments']==expected
        inv_count=conn.execute("""SELECT count(*) n FROM investigations v
          JOIN anomaly_reports a ON a.id=v.anomaly_report_id JOIN instruments i ON i.id=a.instrument_id
          WHERE i.factory_id=%s AND v.status IN ('draft','open')""",(factory_id,)).fetchone()['n']
        assert overview.json()['operational']['active_investigations']==inv_count
        page=client.get('/dashboard/instruments',params={'factory_id':str(factory_id),'limit':1,'offset':0},headers=auth).json()
        assert len(page['items'])==1 and page['has_more']
        assert page['items'][0]['serial']==conn.execute('SELECT serial FROM instruments WHERE factory_id=%s ORDER BY serial LIMIT 1',(factory_id,)).fetchone()['serial']
        approved=conn.execute("SELECT count(*) n FROM maintenance_tasks t JOIN instruments i ON i.id=t.instrument_id WHERE i.factory_id=%s AND t.status='approved'",(factory_id,)).fetchone()['n']
        tasks=client.get('/dashboard/maintenance',params={'factory_id':str(factory_id),'limit':100},headers=auth).json()['items']
        assert sum(x['status']=='approved' for x in tasks)==approved
        pending=conn.execute("""SELECT count(*) n FROM maintenance_tasks t
          JOIN instruments i ON i.id=t.instrument_id WHERE i.factory_id=%s
          AND t.status='proposed'""",(factory_id,)).fetchone()['n']
        assert overview.json()['operational']['pending_maintenance']==pending
    stats=client.get(f"/dashboard/instruments/{case['suspect_id']}/statistics",
        params={'metric_code':'optical_transmission','start':'2025-01-01T00:00:00Z',
                'end':'2025-12-28T00:00:00Z'},headers=auth)
    assert stats.status_code==200
    independent_stats=_ch("""SELECT count() n,avg(value_normalized) mean
      FROM optitrace.canonical_analysis_v1 WHERE instrument_id={instrument:UUID}
      AND factory_id='F901' AND metric_code='optical_transmission' AND isNull(reference_id)
      AND device_time>=toDateTime64('2025-01-01 00:00:00',6,'UTC')
      AND device_time<toDateTime64('2025-12-28 00:00:00',6,'UTC')""",
      {'instrument':case['suspect_id']})[0]
    assert stats.json()['n']==independent_stats['n']
    assert abs(sum(float(x['value']) for x in stats.json()['points'])/stats.json()['n']-
               float(independent_stats['mean']))<1e-9
    calibration=client.get('/dashboard/calibration',params={'factory_id':str(factory_id),'limit':100},headers=auth)
    assert calibration.status_code==200
    assert calibration.json()['items']
    with Repository()._connect() as conn:
        for item in calibration.json()['items'][:3]:
            latest=conn.execute("""SELECT r.valid_to FROM calibration_events c JOIN reference_artefacts r
              ON r.id=c.reference_id WHERE c.instrument_id=%s AND c.signed_off_at IS NOT NULL
              ORDER BY c.performed_at DESC LIMIT 1""",(item['instrument_id'],)).fetchone()
            assert item['certificate_expires_at']==latest['valid_to'].isoformat()
