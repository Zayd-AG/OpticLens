"""Spot-check edge measurement identities against warehouse attempts."""
from __future__ import annotations

import argparse
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from scripts.seed_dashboard import env
from scripts.benchmark_ingestion_scale import ROOT,ch


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--summary',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    env()
    summary=json.loads(args.summary.read_text())
    db=ROOT/summary['run_directory']/'edge.db'
    with sqlite3.connect(db) as connection:
        ids=[row[0] for row in connection.execute("SELECT measurement_id FROM outbox WHERE state='acked' ORDER BY measurement_id LIMIT 100")]
    if len(ids)!=100:
        raise RuntimeError('fewer than 100 acknowledged IDs')
    literal=','.join("'"+value.replace("'",'')+"'" for value in ids)
    topic=summary['topic'].replace("'",'')
    warehouse=ch(f"SELECT uniqExact(measurement_id) n FROM optitrace.measurement_attempts WHERE kafka_topic='{topic}' AND measurement_id IN ({literal})")[0]
    canonical=ch(f"SELECT count() n FROM optitrace.canonical_measurements_v1 WHERE measurement_id IN ({literal})")[0]
    temporal=ch(f"SELECT countIf(late_arrival=1) late_arrivals,countIf(validation_status='time_untrusted') time_untrusted FROM optitrace.measurement_attempts WHERE kafka_topic='{topic}'")[0]
    result={'topic':summary['topic'],'sample_size':100,
            'edge_acknowledged':100,'warehouse_distinct':warehouse['n'],
            'canonical':canonical['n'],'all_matched':warehouse['n']==canonical['n']==100,
            'late_arrival_attempts':temporal['late_arrivals'],
            'time_untrusted_attempts':temporal['time_untrusted'],
            'at':datetime.now(timezone.utc).isoformat()}
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(result))


if __name__=='__main__':
    main()
