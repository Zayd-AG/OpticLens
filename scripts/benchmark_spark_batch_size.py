"""Isolated benchmark-only Spark offset-cap comparison on 100K replayed payloads."""
from __future__ import annotations

import argparse
import json
import sqlite3
import subprocess
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

from confluent_kafka import Producer

from scripts.seed_dashboard import env
from scripts.benchmark_ingestion_scale import ROOT, command, ch, kafka_count


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--source-summary',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    env()
    baseline=json.loads(args.source_summary.read_text())
    if baseline.get('size')!=100000 or baseline.get('status')!='completed':
        raise ValueError('completed 100K baseline required')
    database=ROOT/baseline['run_directory']/'edge.db'
    topic='phase6.offsets10000.'+uuid.uuid4().hex[:10]
    checkpoint=topic.replace('.','_')
    artifact={'topic':topic,'checkpoint':checkpoint,'max_offsets_per_trigger':10000,
              'source_edge_db':str(database.relative_to(ROOT)),
              'baseline_topic':baseline['topic'],
              'baseline_spark_seconds':baseline['stages']['spark_complete']['seconds'],
              'started_at':datetime.now(timezone.utc).isoformat(),'status':'running'}
    args.output.parent.mkdir(parents=True,exist_ok=True)
    try:
        command('docker','compose','exec','-T','kafka','/opt/kafka/bin/kafka-topics.sh',
            '--bootstrap-server','kafka:9092','--create','--topic',topic,
            '--partitions','24','--replication-factor','1',timeout=90)
        producer=Producer({'bootstrap.servers':'localhost:19092','broker.address.family':'v4',
                           'acks':'all','enable.idempotence':True,'message.timeout.ms':60000})
        errors=[]
        def on_delivery(error,message):
            if error:
                errors.append(str(error))
        started=time.perf_counter()
        with sqlite3.connect(database) as db:
            rows=db.execute("SELECT instrument_id,raw_payload FROM outbox WHERE state='acked'")
            for index,(instrument_id,payload) in enumerate(rows,1):
                producer.produce(topic,key=instrument_id.encode(),value=payload,
                    headers={'contract_version':b'1'},on_delivery=on_delivery)
                producer.poll(0)
                if index%10000==0:
                    producer.flush(60)
        producer.flush(60)
        artifact['publish_seconds']=round(time.perf_counter()-started,3)
        artifact['published']=index
        artifact['publish_errors']=errors[:10]
        artifact['kafka_offsets']=kafka_count(topic)
        if index!=100000 or errors or artifact['kafka_offsets']!=100000:
            raise RuntimeError('replay publish did not reconcile')
        log=args.output.resolve().with_suffix('.spark.log')
        started=time.perf_counter()
        with log.open('w',encoding='utf-8') as output:
            spark=subprocess.run(['docker','compose','--profile','stream','run','--rm','--no-deps',
                '-e','STREAM_ONCE=1','-e',f'RAW_TOPIC={topic}',
                '-e',f'SPARK_CHECKPOINT_DIR=/opt/optitrace/checkpoints/{checkpoint}',
                '-e','MAX_OFFSETS_PER_TRIGGER=10000','spark'],cwd=ROOT,
                stdout=output,stderr=subprocess.STDOUT,timeout=1800)
        artifact['spark_seconds']=round(time.perf_counter()-started,3)
        artifact['spark_exit_code']=spark.returncode
        artifact['spark_log']=str(log.relative_to(ROOT))
        if spark.returncode:
            raise RuntimeError('benchmark-only Spark run failed')
        safe=topic.replace("'",'')
        artifact['warehouse']=ch(f"SELECT count() attempts,countIf(validation_status='valid') valid,uniqExact(measurement_id) distinct_ids FROM optitrace.measurement_attempts WHERE kafka_topic='{safe}'")[0]
        if artifact['warehouse']['attempts']!=100000 or artifact['warehouse']['valid']!=100000 or artifact['warehouse']['distinct_ids']!=100000:
            raise RuntimeError('benchmark-only warehouse run did not reconcile')
        artifact['speedup_vs_baseline']=round(baseline['stages']['spark_complete']['seconds']/artifact['spark_seconds'],3)
        artifact['status']='completed'
    except Exception as exc:
        artifact['status']='failed'
        artifact['failure']={'type':type(exc).__name__,'message':str(exc)}
        raise
    finally:
        artifact['ended_at']=datetime.now(timezone.utc).isoformat()
        args.output.write_text(json.dumps(artifact,indent=2,default=str)+'\n',encoding='utf-8')
        print(json.dumps({k:v for k,v in artifact.items() if k!='warehouse'},default=str))


if __name__=='__main__':
    main()
