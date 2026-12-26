"""Finish read-only reconciliation after the preserved wrapper path failure."""
from __future__ import annotations

import argparse
import json
from datetime import datetime,timezone
from pathlib import Path

from scripts.seed_dashboard import env
from scripts.benchmark_ingestion_scale import ch


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--attempt',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    env()
    attempt=json.loads(args.attempt.read_text())
    if attempt['failure']['type']!='ValueError' or 'not in the subpath' not in attempt['failure']['message']:
        raise ValueError('expected preserved wrapper path failure')
    topic=attempt['topic']
    if not topic.startswith('phase6.kafka.outage.'):
        raise ValueError('unexpected topic')
    warehouse=ch(f"SELECT count() attempts,countIf(validation_status='valid') valid,uniqExact(measurement_id) ids FROM optitrace.measurement_attempts WHERE kafka_topic='{topic}'")[0]
    log=args.attempt.with_suffix('.spark.log')
    result={'original_attempt':str(args.attempt),'topic':topic,
            'original_attempt_status':attempt['status'],
            'original_spark_exit_code':attempt['spark_exit_code'],
            'spark_log_exists':log.exists(),'warehouse':warehouse,
            'edge_pending_during_outage':attempt['during_outage_counts'].get('pending'),
            'edge_acked_after_recovery':attempt['after_recovery_counts'].get('acked'),
            'kafka_offsets':attempt['kafka_offsets'],
            'verified':attempt['spark_exit_code']==0 and log.exists() and
              warehouse['attempts']==warehouse['valid']==warehouse['ids']==1 and
              attempt['during_outage_counts'].get('pending')==1 and
              attempt['after_recovery_counts'].get('acked')==attempt['kafka_offsets']==1,
            'at':datetime.now(timezone.utc).isoformat()}
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(result))


if __name__=='__main__':
    main()
