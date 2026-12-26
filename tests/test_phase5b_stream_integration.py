"""Opt-in Kafka/Spark/ClickHouse raw V2 compatibility and quarantine check."""
import json
import os
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from confluent_kafka import Producer

from services.edge.vendors import VENDOR_A, adapt, canonical_json
from tests.test_edge import aster_record
from tests.test_phase2_integration import BOOTSTRAP, ch_query, compose, spark


@pytest.mark.skipif(os.getenv('OPTITRACE_PHASE5B_STREAM_INTEGRATION')!='1',
                    reason='requires local Kafka/Spark/ClickHouse')
def test_v2_optional_metadata_and_breaking_drift_reach_warehouse():
    topic='phase5b.v2.'+uuid.uuid4().hex[:12]
    compose('exec','-T','kafka','/opt/kafka/bin/kafka-topics.sh','--bootstrap-server','kafka:9092',
            '--create','--topic',topic,'--partitions','1','--replication-factor','1')
    now=datetime.now(timezone.utc)-timedelta(seconds=10)
    source=aster_record()
    source.update(session_id=topic,device_time=now.isoformat().replace('+00:00','Z'))
    for field in ('operator_id','lot_id','ambient_temp_c'):
        source.pop(field)
    valid,_=adapt(VENDOR_A,source,(now+timedelta(seconds=1)).isoformat().replace('+00:00','Z'))
    invalid_source=dict(source,sample_seq='8')
    invalid,_=adapt(VENDOR_A,invalid_source,(now+timedelta(seconds=1)).isoformat().replace('+00:00','Z'))
    invalid['schema_version']=99
    producer=Producer({'bootstrap.servers':BOOTSTRAP,'broker.address.family':'v4','acks':'all',
                       'enable.idempotence':True})
    for event in (valid,invalid):
        producer.produce(topic,key=event['instrument_id'].encode(),value=canonical_json(event),
                         headers={'contract_version':str(event['schema_version']).encode()})
    assert producer.flush(20)==0
    spark(topic,'phase5b_'+uuid.uuid4().hex[:12])
    rows=json.loads(ch_query("SELECT validation_status,validation_reasons,schema_version,operator_id,lot_id "
        f"FROM optitrace.measurement_attempts WHERE kafka_topic='{topic}' ORDER BY kafka_offset FORMAT JSON"))['data']
    assert len(rows)==2
    assert rows[0]['validation_status']=='valid' and rows[0]['schema_version']==2
    assert rows[0]['operator_id'] is None and rows[0]['lot_id'] is None
    assert rows[1]['validation_status']=='invalid'
    assert 'unsupported_schema_version' in rows[1]['validation_reasons']
    canonical=ch_query("SELECT count() FROM optitrace.canonical_analysis_v1 "
        f"WHERE measurement_id=toUUID('{valid['measurement_id']}')")
    assert canonical=='1'
