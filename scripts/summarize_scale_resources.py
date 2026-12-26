"""Reduce raw host/container samples without discarding the raw observations."""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path


def mib(value: str) -> float:
    token=value.split('/')[0].strip()
    match=re.fullmatch(r'([0-9.]+)([KMGTP]i?B)',token)
    if not match:
        raise ValueError(token)
    factor={'KB':1e3/2**20,'MB':1e6/2**20,'GB':1e9/2**20,
            'KiB':1/1024,'MiB':1,'GiB':1024,'TiB':1024**2,'TB':1e12/2**20,
            'PiB':1024**3,'PB':1e15/2**20}
    return float(match.group(1))*factor[match.group(2)]


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--summary',type=Path,required=True)
    parser.add_argument('--container-jsonl',type=Path)
    parser.add_argument('--host-jsonl',type=Path)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    summary=json.loads(args.summary.read_text())
    rows=[]
    if args.container_jsonl:
        for line in args.container_jsonl.read_text().splitlines():
            item=json.loads(line)
            rows.append({'stage':item['stage'],'container':item['container'],
                 'cpu_percent':float(item['cpu'].strip('%')),
                 'memory_mib':mib(item['memory'])})
    else:
        for sample in summary['resource_samples']:
            for item in sample.get('docker',[]):
                rows.append({'stage':'all','container':item['Name'],
                  'cpu_percent':float(item['CPUPerc'].strip('%')),
                  'memory_mib':mib(item['MemUsage'])})
    grouped={}
    for row in rows:
        key=row['container']
        group=grouped.setdefault(key,{'samples':0,'peak_cpu_percent':0,'peak_memory_mib':0})
        group['samples']+=1
        group['peak_cpu_percent']=max(group['peak_cpu_percent'],row['cpu_percent'])
        group['peak_memory_mib']=max(group['peak_memory_mib'],row['memory_mib'])
    host=[]
    if args.host_jsonl:
        host=[json.loads(line) for line in args.host_jsonl.read_text().splitlines()]
    disk=[x['disk_free_bytes'] for x in summary['resource_samples']]
    before=summary['stages']['storage_before']
    after=summary['stages'].get('storage_after',{})
    result={'size':summary['size'],'topic':summary['topic'],'status':summary['status'],
       'container_peaks':grouped,'container_samples':len(rows),
       'host_samples':len(host),'host_peak_cpu_percent':max((x['cpu_percent'] for x in host),default=None),
       'host_min_free_physical_gib':round(min((x['free_physical_kib'] for x in host),default=0)/1024**2,3) if host else None,
       'disk_min_free_gib':round(min(disk)/1024**3,3) if disk else None,
       'volume_bytes_before':before,'volume_bytes_after':after,
       'volume_growth_bytes':{name:after[name]-value for name,value in before.items() if name in after and value is not None and after[name] is not None},
       'sampling_limitations':'Docker CPU% uses multi-core convention; 100K excludes transient Spark process; samples can miss peaks.' if not args.container_jsonl else '15-second samples can miss peaks; other host activity shares resources.'}
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(result,default=str))


if __name__=='__main__':
    main()
