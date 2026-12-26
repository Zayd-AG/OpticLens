"""Read-only API concurrency and local Ollama development inference benchmark."""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import statistics
import subprocess
import threading
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

import httpx

from scripts.seed_dashboard import env


def percentile(values: list[float], q: float) -> float | None:
    if not values:
        return None
    values=sorted(values)
    at=(len(values)-1)*q
    lo=int(at)
    return round(values[lo]+(values[min(lo+1,len(values)-1)]-values[lo])*(at-lo),3)


async def api_run(base: str, token: str) -> dict:
    headers={'Authorization':'Bearer '+token}
    async with httpx.AsyncClient(base_url=base,headers=headers,timeout=20.0) as client:
        factories=(await client.get('/dashboard/factories')).json()['items']
        instruments=(await client.get('/dashboard/instruments',params={'limit':1})).json()['items']
        paths=['/dashboard/overview','/dashboard/instruments?limit=25',
               '/dashboard/ingestion','/dashboard/calibration-alerts?limit=25']
        if instruments:
            paths.append('/dashboard/instruments/'+str(instruments[0]['id']))
        result={'factories':len(factories),'sample_instrument_id':str(instruments[0]['id']) if instruments else None,
                'paths':paths,'levels':{}}
        for concurrency in (1,4,16):
            semaphore=asyncio.Semaphore(concurrency)
            observations=[]
            async def request(i: int):
                path=paths[i%len(paths)]
                async with semaphore:
                    started=time.perf_counter()
                    try:
                        response=await client.get(path)
                        observations.append({'path':path,'status':response.status_code,
                          'ms':round((time.perf_counter()-started)*1000,3),
                          'bytes':len(response.content)})
                    except Exception as exc:
                        observations.append({'path':path,'error':type(exc).__name__,
                          'ms':round((time.perf_counter()-started)*1000,3)})
            started=time.perf_counter()
            await asyncio.gather(*(request(i) for i in range(60)))
            elapsed=time.perf_counter()-started
            times=[x['ms'] for x in observations]
            result['levels'][str(concurrency)]={'requests':len(observations),'wall_seconds':round(elapsed,3),
              'requests_per_second':round(len(observations)/elapsed,3),'p50_ms':percentile(times,.5),
              'p95_ms':percentile(times,.95),'p99_ms':percentile(times,.99),
              'non_200':sum(x.get('status')!=200 for x in observations),
              'observations':observations}
        return result


def gpu_probe() -> dict:
    try:
        output=subprocess.run(['nvidia-smi','--query-gpu=name,memory.total,memory.used,utilization.gpu',
            '--format=csv,noheader,nounits'],capture_output=True,text=True,timeout=5)
        return {'returncode':output.returncode,'rows':output.stdout.strip().splitlines()}
    except Exception as exc:
        return {'error':type(exc).__name__}


def ollama_run(base: str) -> dict:
    def post(path: str, data: dict, timeout=300):
        request=urllib.request.Request(base+path,data=json.dumps(data).encode(),
            headers={'Content-Type':'application/json'})
        with urllib.request.urlopen(request,timeout=timeout) as response:
            return json.load(response)
    with urllib.request.urlopen(base+'/api/tags',timeout=10) as response:
        tags=json.load(response)
    matches=[m for m in tags.get('models',[]) if m.get('name')=='qwen3:14b']
    result={'endpoint':base,'model':'qwen3:14b','model_found':bool(matches),
            'digest':matches[0].get('digest') if matches else None,
            'details':matches[0].get('details') if matches else None,'gpu_before':gpu_probe(),'runs':[]}
    if not matches:
        return result
    prompts=[
      'In 80 words, explain why an EWMA signal is evidence of change but not proof of a specific root cause.',
      'In 80 words, identify missing evidence when two stations disagree on one matched part without a certified reference.',
      'In 80 words, explain why a process with unstable control chart signals should not receive a reliable Cpk claim.'
    ]
    for prompt in prompts:
        before=gpu_probe()
        started=time.perf_counter()
        try:
            reply=post('/api/chat',{'model':'qwen3:14b','stream':False,'messages':[
                {'role':'user','content':prompt}],
                'options':{'temperature':0,'num_ctx':8192,'num_predict':256}},timeout=300)
            elapsed=time.perf_counter()-started
            result['runs'].append({'status':'completed','wall_seconds':round(elapsed,3),
                'prompt_eval_count':reply.get('prompt_eval_count'),'eval_count':reply.get('eval_count'),
                'total_duration_ns':reply.get('total_duration'),
                'load_duration_ns':reply.get('load_duration'),
                'eval_duration_ns':reply.get('eval_duration'),
                'tokens_per_second':round(reply['eval_count']/(reply['eval_duration']/1e9),3)
                    if reply.get('eval_count') and reply.get('eval_duration') else None,
                'output_chars':len(reply.get('message',{}).get('content','')),
                'gpu_before':before,'gpu_after':gpu_probe()})
        except Exception as exc:
            result['runs'].append({'status':'failed','error_type':type(exc).__name__,
                'error':str(exc),'wall_seconds':round(time.perf_counter()-started,3)})
    return result


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--mode',choices=('api','ollama'),required=True)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    env()
    if args.mode=='api':
        data=asyncio.run(api_run(os.getenv('OPTITRACE_API_URL','http://127.0.0.1:8000'),
          os.environ['OPTITRACE_API_TOKEN']))
    else:
        data=ollama_run(os.getenv('OPTITRACE_OLLAMA_URL','http://127.0.0.1:11434').rstrip('/'))
    data['at']=datetime.now(timezone.utc).isoformat()
    data['mode']=args.mode
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(data,indent=2)+'\n',encoding='utf-8')
    print(json.dumps({k:v for k,v in data.items() if k not in ('levels','runs')},default=str))


if __name__=='__main__':
    main()
