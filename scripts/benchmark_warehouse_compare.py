"""Same synthetic cohort query comparison; temporary logged PostgreSQL table."""
from __future__ import annotations

import argparse
import json
import os
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

import psycopg
from psycopg import sql

from scripts.seed_dashboard import env
from scripts.benchmark_ingestion_scale import SOURCE, ch


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--size',type=int,choices=(100000,1000000),required=True)
    parser.add_argument('--topic',required=True)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    env()
    if not args.topic.startswith('phase6.scale.') or "'" in args.topic:
        raise ValueError('expected a benchmark Kafka topic')
    table='phase6_compare_'+str(args.size)+'_'+uuid.uuid4().hex[:8]
    identifier=sql.Identifier(table)
    artifact={'size':args.size,'topic':args.topic,'postgres_table':table,
              'started_at':datetime.now(timezone.utc).isoformat(),'status':'running',
              'postgres_layout':'logged heap, indexed by instrument_id after load, ANALYZE',
              'source':str(SOURCE),'queries':{}}
    first_instrument=None
    connection=psycopg.connect(os.environ['OPTITRACE_POSTGRES_DSN'],connect_timeout=10,autocommit=True)
    try:
        connection.execute('SET statement_timeout=120000')
        connection.execute(sql.SQL('CREATE TABLE {} (factory_id text NOT NULL, instrument_id text NOT NULL, device_time timestamptz NOT NULL, value numeric(20,9) NOT NULL)').format(identifier))
        started=time.perf_counter()
        with connection.cursor() as cursor, cursor.copy(sql.SQL('COPY {} (factory_id,instrument_id,device_time,value) FROM STDIN').format(identifier)) as copy:
            with SOURCE.open('r',encoding='utf-8') as source:
                for index in range(args.size):
                    event=json.loads(source.readline())
                    if first_instrument is None:
                        first_instrument=event['instrument_id']
                    copy.write_row((event['factory_id'],event['instrument_id'],event['device_time'],event['value_decimal']))
        artifact['postgres_copy_seconds']=round(time.perf_counter()-started,3)
        started=time.perf_counter()
        connection.execute(sql.SQL('CREATE INDEX ON {} (instrument_id)').format(identifier))
        connection.execute(sql.SQL('ANALYZE {}').format(identifier))
        artifact['postgres_index_analyze_seconds']=round(time.perf_counter()-started,3)
        artifact['postgres_table_bytes']=connection.execute('SELECT pg_total_relation_size(%s::regclass)',(table,)).fetchone()[0]
        escaped_topic=args.topic.replace("'","''")
        query_pairs={
          'count':(sql.SQL('SELECT count(*) n FROM {}').format(identifier),
                   f"SELECT count() n FROM optitrace.measurement_attempts WHERE kafka_topic='{escaped_topic}' AND validation_status='valid'"),
          'factory_group':(sql.SQL('SELECT factory_id,count(*) n,round(avg(value),6) mean FROM {} GROUP BY factory_id ORDER BY factory_id').format(identifier),
                   f"SELECT factory_id,count() n,round(avg(value_normalized),6) mean FROM optitrace.measurement_attempts WHERE kafka_topic='{escaped_topic}' AND validation_status='valid' GROUP BY factory_id ORDER BY factory_id"),
          'instrument_filter':(sql.SQL('SELECT count(*) n,round(avg(value),6) mean FROM {} WHERE instrument_id=%s').format(identifier),
                   f"SELECT count() n,round(avg(value_normalized),6) mean FROM optitrace.measurement_attempts WHERE kafka_topic='{escaped_topic}' AND validation_status='valid' AND instrument_id=toUUID('{first_instrument}')")
        }
        for name,(pg_query,ch_query) in query_pairs.items():
            pg_times=[]
            ch_times=[]
            pg_rows=None
            ch_rows=None
            for _ in range(4):
                started=time.perf_counter()
                pg_rows=connection.execute(pg_query,(first_instrument,) if name=='instrument_filter' else ()).fetchall()
                pg_times.append(round((time.perf_counter()-started)*1000,3))
                started=time.perf_counter()
                ch_rows=ch(ch_query,timeout=120)
                ch_times.append(round((time.perf_counter()-started)*1000,3))
            artifact['queries'][name]={'postgres_ms':pg_times,'clickhouse_ms':ch_times,
                 'postgres_rows':[[str(v) for v in row] for row in pg_rows],
                 'clickhouse_rows':ch_rows}
        artifact['sample_instrument']=first_instrument
        artifact['status']='completed'
    except Exception as exc:
        artifact['status']='failed'
        artifact['failure']={'type':type(exc).__name__,'message':str(exc)}
        raise
    finally:
        try:
            connection.execute(sql.SQL('DROP TABLE IF EXISTS {}').format(identifier))
            artifact['postgres_table_dropped']=True
        except Exception as exc:
            artifact['postgres_table_dropped']=False
            artifact['cleanup_error']=str(exc)
        connection.close()
        artifact['ended_at']=datetime.now(timezone.utc).isoformat()
        args.output.parent.mkdir(parents=True,exist_ok=True)
        args.output.write_text(json.dumps(artifact,indent=2,default=str)+'\n',encoding='utf-8')
        print(json.dumps({k:v for k,v in artifact.items() if k!='queries'},default=str))


if __name__=='__main__':
    main()
