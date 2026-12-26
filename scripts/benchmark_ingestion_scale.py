"""Reproducible edge→Kafka→Spark→ClickHouse synthetic scale run.

Reads operational simulator events only. The restricted truth tree is never opened.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import logging
import os
import shutil
import subprocess
import threading
import time
import urllib.parse
import urllib.request
import uuid
from datetime import datetime, timezone
from pathlib import Path

from confluent_kafka import Consumer, TopicPartition

from scripts.seed_dashboard import env
from services.edge.collector import EdgeStore, publish_due
from services.edge.vendors import VENDOR_A

ROOT=Path(__file__).resolve().parents[1]
SOURCE=ROOT/'data/operational/large_acceptance/measurements.ndjson'
EXPECTED_SOURCE_SHA256='0db1a155b4834057c2c96852b3889ffcfabc4034b967f452a47fb0b026221fca'
logging.getLogger('optitrace.edge').setLevel(logging.ERROR)


def command(*args: str, timeout: int = 120) -> subprocess.CompletedProcess[str]:
    result=subprocess.run(args,cwd=ROOT,text=True,capture_output=True,timeout=timeout)
    if result.returncode:
        raise RuntimeError(f'{args[0]} command failed ({result.returncode}): {result.stderr[-1000:]}')
    return result


def ch(sql: str, timeout: int = 180):
    url=os.getenv('OPTITRACE_CLICKHOUSE_URL','http://127.0.0.1:8123').rstrip('/')
    auth=base64.b64encode(f"{os.environ['CLICKHOUSE_USER']}:{os.environ['CLICKHOUSE_PASSWORD']}".encode()).decode()
    request=urllib.request.Request(url+'/?query='+urllib.parse.quote(sql+' FORMAT JSON'),
                                   headers={'Authorization':'Basic '+auth})
    with urllib.request.urlopen(request,timeout=timeout) as response:
        return json.loads(response.read())['data']


def kafka_count(topic: str) -> int:
    consumer=Consumer({'bootstrap.servers':'localhost:19092','group.id':'phase6-watermark-'+uuid.uuid4().hex,
                       'broker.address.family':'v4'})
    try:
        meta=consumer.list_topics(topic=topic,timeout=20).topics[topic]
        total=0
        for partition in meta.partitions:
            low,high=consumer.get_watermark_offsets(TopicPartition(topic,partition),timeout=20)
            total+=high-low
        return total
    finally:
        consumer.close()


def volume_bytes(service: str, path: str) -> int | None:
    try:
        output=command('docker','compose','exec','-T',service,'du','-sb',path,timeout=60).stdout
        return int(output.split()[0])
    except Exception:
        return None


def resource_monitor(stop: threading.Event, samples: list[dict]):
    while not stop.is_set():
        sample={'at':datetime.now(timezone.utc).isoformat(),
                'disk_free_bytes':shutil.disk_usage(ROOT).free}
        try:
            result=command('docker','stats','--no-stream','--format','{{json .}}',
                           'optitrace-clickhouse-1','optitrace-kafka-1','optitrace-postgres-1',timeout=35)
            sample['docker']=[json.loads(x) for x in result.stdout.splitlines() if x.strip()]
        except Exception as exc:
            sample['docker_error']=type(exc).__name__
        samples.append(sample)
        stop.wait(15)


def source_record(event: dict, session: str) -> dict:
    return {'factory_id':event['factory_id'],'instrument_id':event['instrument_id'],
            'session_id':session,'sample_seq':str(event['sample_seq']),
            'cycle_id':event['cycle_id'],'device_time':event['device_time'],
            'product_id':event['product_id'],'lot_id':event['lot_id'],
            'recipe_id':event['recipe_id'],'operator_id':event['operator_id'],
            'metric_code':event['metric_code'],'reading':event['value_decimal'],
            'unit':event['unit'],'ambient_temp_c':event['ambient_temp_c']}


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--size',type=int,choices=(100000,1000000),required=True)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    env()
    if not SOURCE.exists():
        raise FileNotFoundError(SOURCE)
    if shutil.disk_usage(ROOT).free < 20*1024**3:
        raise RuntimeError('less than 20 GiB free before scale run')
    suffix=uuid.uuid4().hex[:10]
    topic=f'phase6.scale.{args.size}.{suffix}'
    session=f'phase6-scale-{args.size}-{suffix}'
    checkpoint=f'phase6_scale_{args.size}_{suffix}'
    run_dir=ROOT/'data/phase6'/f'scale_{args.size}_{suffix}'
    run_dir.mkdir(parents=True,exist_ok=False)
    progress=run_dir/'progress.jsonl'
    artifact={'size':args.size,'topic':topic,'checkpoint':checkpoint,'session':session,
              'source_path':str(SOURCE.relative_to(ROOT)),
              'source_manifest_sha256_expected':EXPECTED_SOURCE_SHA256,
              'started_at':datetime.now(timezone.utc).isoformat(),
              'run_directory':str(run_dir.relative_to(ROOT)),
              'status':'running','stages':{},'resource_samples':[]}

    def record(stage: str, details: dict):
        artifact['stages'][stage]=details
        with progress.open('a',encoding='utf-8') as f:
            f.write(json.dumps({'at':datetime.now(timezone.utc).isoformat(),'stage':stage,**details},default=str)+'\n')
        args.output.parent.mkdir(parents=True,exist_ok=True)
        args.output.write_text(json.dumps(artifact,indent=2,default=str)+'\n',encoding='utf-8')
        print(stage,json.dumps(details,default=str),flush=True)

    samples=[]
    stop=threading.Event()
    monitor=threading.Thread(target=resource_monitor,args=(stop,samples),daemon=True)
    monitor.start()
    overall=time.perf_counter()
    try:
        before={service:volume_bytes(service,path) for service,path in
                (('kafka','/var/lib/kafka/data'),('clickhouse','/var/lib/clickhouse'),
                 ('postgres','/var/lib/postgresql/data'))}
        record('storage_before',before)
        command('docker','compose','exec','-T','kafka','/opt/kafka/bin/kafka-topics.sh',
                '--bootstrap-server','kafka:9092','--create','--topic',topic,
                '--partitions','24','--replication-factor','1',timeout=90)
        record('topic_created',{'topic':topic,'partitions':24})
        store=EdgeStore(run_dir/'edge.db')
        source_hash=hashlib.sha256()
        started=time.perf_counter()
        chunk_start=started
        with SOURCE.open('rb') as stream:
            for index in range(args.size):
                line=stream.readline()
                if not line:
                    raise RuntimeError(f'source ended at {index}')
                source_hash.update(line)
                event=json.loads(line)
                status=store.ingest(VENDOR_A,source_record(event,session),'phase6-scale',index,
                                    datetime.now(timezone.utc).isoformat())
                if status!='accepted':
                    raise RuntimeError(f'edge {status} at event {index}')
                if (index+1)%10000==0:
                    elapsed=time.perf_counter()-chunk_start
                    record('edge_progress',{'accepted':index+1,'last_10000_seconds':elapsed})
                    chunk_start=time.perf_counter()
        edge_seconds=time.perf_counter()-started
        counts=store.counts()
        assert counts.get('pending')==args.size
        if args.size==1000000 and source_hash.hexdigest()!=EXPECTED_SOURCE_SHA256:
            raise RuntimeError('one-million source SHA-256 changed')
        record('edge_complete',{'seconds':edge_seconds,'events_per_second':args.size/edge_seconds,
                                'source_prefix_sha256':source_hash.hexdigest(),
                                'outbox_counts':counts,'sqlite_bytes':(run_dir/'edge.db').stat().st_size})

        started=time.perf_counter()
        batches=0
        while True:
            status=store.counts()
            if status.get('pending',0)==0:
                break
            delivery=publish_due(store,'localhost:19092',batch_size=5000,timeout=30,topic=topic)
            batches+=1
            if batches%10==0 or delivery['failed']:
                record('publish_progress',{'batches':batches,'acked_total':store.counts().get('acked',0),
                                           'last_batch':delivery})
            if delivery['queued']==0:
                time.sleep(1)
            if time.perf_counter()-started>3600:
                raise TimeoutError('edge publish exceeded one hour')
        publish_seconds=time.perf_counter()-started
        counts=store.counts()
        assert counts.get('acked')==args.size
        store.close()
        offsets=kafka_count(topic)
        record('publish_complete',{'seconds':publish_seconds,'events_per_second':args.size/publish_seconds,
                                   'batches':batches,'outbox_counts':counts,'kafka_offsets':offsets})
        assert offsets==args.size

        spark_log=run_dir/'spark.log'
        started=time.perf_counter()
        with spark_log.open('w',encoding='utf-8') as log:
            spark=subprocess.run(['docker','compose','--profile','stream','run','--rm','--no-deps',
                '-e','STREAM_ONCE=1','-e',f'RAW_TOPIC={topic}',
                '-e',f'SPARK_CHECKPOINT_DIR=/opt/optitrace/checkpoints/{checkpoint}',
                'spark'],cwd=ROOT,text=True,stdout=log,stderr=subprocess.STDOUT,timeout=7200)
        spark_seconds=time.perf_counter()-started
        record('spark_complete',{'seconds':spark_seconds,'exit_code':spark.returncode,
                                 'log':str(spark_log.relative_to(ROOT))})
        if spark.returncode:
            raise RuntimeError(f'Spark exited {spark.returncode}; inspect {spark_log}')
        safe_topic=topic.replace("'",'')
        raw=ch(f"""SELECT count() attempts,countIf(validation_status='valid') valid,
          countIf(validation_status='invalid') invalid,
          uniqExact(measurement_id) distinct_ids,
          quantilesTDigest(0.5,0.95,0.99)(dateDiff('millisecond',collector_time,ingested_at)) collector_to_warehouse_ms
          FROM optitrace.measurement_attempts WHERE kafka_topic='{safe_topic}'""")[0]
        canonical=ch(f"""SELECT count() n FROM optitrace.canonical_measurements_v1
          WHERE measurement_id IN (SELECT measurement_id FROM optitrace.measurement_attempts
          WHERE kafka_topic='{safe_topic}')""",timeout=300)[0]['n']
        reconciled=(raw['attempts']==args.size and raw['valid']==args.size and raw['invalid']==0
                    and raw['distinct_ids']==args.size and canonical==args.size)
        record('warehouse_reconciliation',{'attempts':raw,'canonical_count':canonical,
                                           'all_equal_expected':reconciled})
        if not reconciled:
            raise RuntimeError('warehouse reconciliation failed')
        after={service:volume_bytes(service,path) for service,path in
               (('kafka','/var/lib/kafka/data'),('clickhouse','/var/lib/clickhouse'),
                ('postgres','/var/lib/postgresql/data'))}
        record('storage_after',after)
        artifact['status']='completed'
    except Exception as exc:
        artifact['status']='failed'
        artifact['failure']={'type':type(exc).__name__,'message':str(exc)}
        record('failure',artifact['failure'])
        raise
    finally:
        stop.set()
        monitor.join(timeout=2)
        artifact['resource_samples']=samples
        artifact['total_seconds']=time.perf_counter()-overall
        artifact['ended_at']=datetime.now(timezone.utc).isoformat()
        args.output.write_text(json.dumps(artifact,indent=2,default=str)+'\n',encoding='utf-8')


if __name__=='__main__':
    main()
