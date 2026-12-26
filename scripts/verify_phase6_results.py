"""Read-only cross-artifact checks and predeclared 10M stretch gate."""
from __future__ import annotations

import argparse
import json
import statistics
from decimal import Decimal
from pathlib import Path


def read(path: Path):
    return json.loads(path.read_text())


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--directory',type=Path,default=Path('data/phase6'))
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    root=args.directory
    result={'scale':{},'query_comparison':{},'api':{},'stretch_10m':{}}
    for label,size in (('100k',100000),('1m',1000000)):
        summary=read(root/f'scale_{label}_summary.json')
        sample=read(root/f'scale_{label}_id_temporal_sample.json')
        warehouse=summary['stages']['warehouse_reconciliation']
        counts=warehouse['attempts']
        result['scale'][label]={'source_size':size,'status':summary['status'],
          'outbox_acknowledged':summary['stages']['publish_complete']['outbox_counts']['acked'],
          'kafka_offsets':summary['stages']['publish_complete']['kafka_offsets'],
          'warehouse_attempts':counts['attempts'],'warehouse_valid':counts['valid'],
          'warehouse_invalid':counts['invalid'],'warehouse_distinct_ids':counts['distinct_ids'],
          'canonical_count':warehouse['canonical_count'],'sample_ids_match':sample['all_matched'],
          'all_counts_match':summary['status']=='completed' and sample['all_matched'] and
            summary['stages']['publish_complete']['outbox_counts']['acked']==size and
            summary['stages']['publish_complete']['kafka_offsets']==size and
            counts['attempts']==counts['valid']==counts['distinct_ids']==warehouse['canonical_count']==size and
            counts['invalid']==0}
        compare=read(root/f'warehouse_compare_{label}.json')
        checks={}
        for name,query in compare['queries'].items():
            pg=query['postgres_rows']
            ch=query['clickhouse_rows']
            if name=='count':
                equal=int(pg[0][0])==int(ch[0]['n'])==size
            elif name=='factory_group':
                equal=[(x[0],int(x[1]),Decimal(x[2])) for x in pg]==[
                   (x['factory_id'],x['n'],Decimal(str(x['mean']))) for x in ch]
            else:
                equal=int(pg[0][0])==int(ch[0]['n']) and Decimal(pg[0][1])==Decimal(str(ch[0]['mean']))
            checks[name]={'equal':equal,'postgres_median_ms':round(statistics.median(query['postgres_ms']),3),
                         'clickhouse_median_ms':round(statistics.median(query['clickhouse_ms']),3)}
        result['query_comparison'][label]=checks
    for label,path in (('during_1m','api_concurrency_during_1m.json'),('after_1m','api_concurrency_after_1m.json')):
        api=read(root/path)
        result['api'][label]={level:{'requests':value['requests'],'non_200':value['non_200'],
                     'p95_ms':value['p95_ms'],'requests_per_second':value['requests_per_second']}
                    for level,value in api['levels'].items()}
    scale=read(root/'scale_1m_summary.json')
    resources=read(root/'scale_1m_resources.json')
    under_30_minutes=scale['total_seconds']<1800
    disk_at_least_40=resources['disk_min_free_gib']>=40
    result['stretch_10m']={'under_30_minutes':under_30_minutes,
      'disk_at_least_40_gib':disk_at_least_40,
      'eligible':result['scale']['1m']['all_counts_match'] and under_30_minutes and disk_at_least_40,
      'decision':'skip' if not under_30_minutes or not disk_at_least_40 else 'eligible',
      'one_million_total_seconds':scale['total_seconds'],
      'minimum_disk_free_gib':resources['disk_min_free_gib']}
    result['all_reconciled']=all(x['all_counts_match'] for x in result['scale'].values()) and all(
       check['equal'] for group in result['query_comparison'].values() for check in group.values())
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps({'all_reconciled':result['all_reconciled'],
          'stretch_10m':result['stretch_10m']},default=str))
    if not result['all_reconciled']:
        raise SystemExit(1)


if __name__=='__main__':
    main()
