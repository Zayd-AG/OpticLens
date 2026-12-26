"""Real broker stop/restart with one durable edge record and recovery."""
from __future__ import annotations

import argparse
import json
import subprocess
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

from services.edge.collector import EdgeStore,publish_due
from services.edge.vendors import VENDOR_A
from scripts.benchmark_ingestion_scale import ROOT,command,kafka_count,ch
from scripts.seed_dashboard import env
from tests.test_edge import aster_record


def now():
    return datetime.now(timezone.utc).isoformat()


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    env()
    suffix=uuid.uuid4().hex[:10]
    topic='phase6.kafka.outage.'+suffix
    checkpoint=topic.replace('.','_')
    database=ROOT/'data/phase6'/('kafka_outage_'+suffix+'.db')
    args.output.parent.mkdir(parents=True,exist_ok=True)
    result={'topic':topic,'checkpoint':checkpoint,'edge_db':str(database.relative_to(ROOT)),
            'started_at':now(),'status':'running'}
    stopped=False
    try:
        command('docker','compose','exec','-T','kafka','/opt/kafka/bin/kafka-topics.sh',
            '--bootstrap-server','kafka:9092','--create','--topic',topic,
            '--partitions','3','--replication-factor','1',timeout=90)
        source=aster_record('600001')
        source['session_id']='phase6-kafka-'+suffix
        source['device_time']=now()
        store=EdgeStore(database)
        result['ingest_status']=store.ingest(VENDOR_A,source,'phase6-kafka-outage',1)
        result['before_stop_counts']=store.counts()
        started=time.perf_counter()
        command('docker','compose','stop','kafka',timeout=90)
        stopped=True
        result['broker_stop_seconds']=round(time.perf_counter()-started,3)
        started=time.perf_counter()
        result['publish_during_outage']=publish_due(store,'localhost:19092',timeout=2,topic=topic)
        result['failure_detection_seconds']=round(time.perf_counter()-started,3)
        result['during_outage_counts']=store.counts()
        started=time.perf_counter()
        command('docker','compose','start','kafka',timeout=90)
        stopped=False
        deadline=time.perf_counter()+90
        while True:
            try:
                kafka_count(topic)
                break
            except Exception:
                if time.perf_counter()>deadline:
                    raise
                time.sleep(1)
        result['broker_recovery_seconds']=round(time.perf_counter()-started,3)
        store.connection.execute('UPDATE outbox SET next_attempt_at=0 WHERE state=\'pending\'')
        started=time.perf_counter()
        result['publish_after_recovery']=publish_due(store,'localhost:19092',timeout=20,topic=topic)
        result['ack_after_recovery_seconds']=round(time.perf_counter()-started,3)
        result['after_recovery_counts']=store.counts()
        store.close()
        result['kafka_offsets']=kafka_count(topic)
        spark_log=args.output.resolve().with_suffix('.spark.log')
        started=time.perf_counter()
        with spark_log.open('w',encoding='utf-8') as output:
            spark=subprocess.run(['docker','compose','--profile','stream','run','--rm','--no-deps',
                 '-e','STREAM_ONCE=1','-e',f'RAW_TOPIC={topic}',
                 '-e',f'SPARK_CHECKPOINT_DIR=/opt/optitrace/checkpoints/{checkpoint}','spark'],
                 cwd=ROOT,stdout=output,stderr=subprocess.STDOUT,timeout=300)
        result['spark_seconds']=round(time.perf_counter()-started,3)
        result['spark_exit_code']=spark.returncode
        result['spark_log']=str(spark_log.relative_to(ROOT))
        result['warehouse']=ch(f"SELECT count() attempts,countIf(validation_status='valid') valid,uniqExact(measurement_id) ids FROM optitrace.measurement_attempts WHERE kafka_topic='{topic}'")[0]
        result['status']='completed' if (result['during_outage_counts'].get('pending')==1 and
            result['after_recovery_counts'].get('acked')==1 and result['kafka_offsets']==1 and
            result['warehouse']['valid']==1 and result['warehouse']['ids']==1) else 'failed_reconciliation'
    except Exception as exc:
        result['status']='failed'
        result['failure']={'type':type(exc).__name__,'message':str(exc)}
        raise
    finally:
        if stopped:
            try:
                command('docker','compose','start','kafka',timeout=90)
            except Exception as exc:
                result['cleanup_error']=str(exc)
        result['ended_at']=now()
        args.output.write_text(json.dumps(result,indent=2,default=str)+'\n',encoding='utf-8')
        print(json.dumps({k:v for k,v in result.items() if k!='warehouse'},default=str))


if __name__=='__main__':
    main()
