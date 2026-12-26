"""Supplemental synthetic benchmarks for accepted Phase 5B behavior.

Truth lives only in this harness. Do not import it into analytics or the API.
No accepted statistical parameters or final evaluation files are modified.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import logging
import random
import statistics
import tempfile
import time
import uuid
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

from services.analysis.capability import capability
from services.analysis.forecast import ReferencePoint, forecast
from services.edge.collector import EdgeStore
from services.edge.vendors import VENDOR_A, adapt, canonical_json
from services.stream.normalize import normalize, raw_validator

ROOT = Path(__file__).resolve().parents[1]
logging.getLogger('optitrace.edge').setLevel(logging.ERROR)
FROZEN = ROOT / 'data/phase5b/fresh_evaluation_v2.json'
FROZEN_HASH = 'be9095a6fae4e701bc8318c27a9ae55d652aaf7226d58141bff0ca0fae531daa'
SEED = 62026


def ns(value: str) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_URL, 'phase6-supplemental:'+value))


def timing(fn, repeats: int = 3) -> dict:
    fn()  # warm-up
    values = []
    for _ in range(repeats):
        start = time.perf_counter_ns()
        fn()
        values.append((time.perf_counter_ns()-start)/1e6)
    return {'samples_ms': values, 'median_ms': statistics.median(values),
            'min_ms': min(values), 'max_ms': max(values)}


def source(block: int, index: int, instrument: str, factory: str = 'F901', *,
           reading: str = '94.2500') -> dict:
    return {'factory_id': factory, 'instrument_id': instrument,
            'session_id': f'phase6-bench-{block}', 'sample_seq': str(index),
            'cycle_id': ns(f'cycle:{block}:{index}'),
            'device_time': '2024-01-01T00:00:00Z', 'product_id': f'P{block:05d}',
            'lot_id': 'B001', 'recipe_id': 'R01', 'operator_id': ns('operator'),
            'metric_code': 'optical_transmission', 'reading': reading,
            'unit': 'percent', 'ambient_temp_c': '22.0'}


def quality(size: int) -> dict:
    validator = raw_validator(ROOT/'contracts')
    one, two, other = ns('instrument:one'), ns('instrument:two'), ns('instrument:other-factory')
    records: list[tuple[bytes | None, str, str | None, str | None]] = []
    resolution = Counter()
    quarantine = Counter()
    with tempfile.TemporaryDirectory() as temp:
        store = EdgeStore(Path(temp)/'edge.db')
        for factory, instrument in (('F901',one),('F901',two),('F902',other)):
            store.identity.register_instrument(factory,instrument,actor='benchmark-engineer')
        for alias in ('STATION_001','Station-1','station_01'):
            store.identity.register('F901',VENDOR_A,alias,one,actor='benchmark-engineer')
        store.identity.register('F902',VENDOR_A,'STATION_001',other,actor='benchmark-engineer')
        store.identity.register('F901',VENDOR_A,'AMBIG',one,actor='benchmark-engineer')
        store.identity.register('F901',VENDOR_A,'AMBIG',two,actor='benchmark-engineer')
        for i in range(size):
            block, kind = divmod(i,12)
            aliases = ('STATION_001','Station-1','station_01')
            if kind in (10,11):
                original = source(block,block*12,aliases[0])
                if kind == 11:
                    original['reading'] = '94.3500'
                expected = one
            elif kind == 4:
                original = source(block,i,'STATION_001','F902')
                expected = other
            else:
                identifier = (aliases[kind] if kind in (0,1,2) else
                              'UNKNOWN' if kind == 5 else 'AMBIG' if kind == 6 else one)
                original = source(block,i,identifier)
                expected = one
            if kind == 3:
                for field in ('operator_id','lot_id','ambient_temp_c'):
                    original.pop(field)
            invalid = kind in (5,6,7,8,9)
            try:
                event,_ = adapt(VENDOR_A,original,'2024-01-01T00:00:01Z',store.identity.resolve)
                if kind in (0,1,2,4,10,11):
                    resolution['known'] += 1
                    resolution['correct' if event['instrument_id']==expected else 'incorrect_merge'] += 1
                if kind == 7:
                    event['schema_version'] = 99
                elif kind == 8:
                    event['sample_seq'] = str(event['sample_seq'])
                elif kind == 9:
                    event['unit'] = 'degree'
                records.append((canonical_json(event),'invalid' if invalid else 'valid',
                                event['measurement_id'],expected))
            except ValueError as exc:
                assert kind in (5,6), (kind,str(exc))
                raw = canonical_json(original)
                store.quarantine(VENDOR_A,raw,str(exc),'phase6-benchmark',i)
                quarantine[str(exc)] += 1
                records.append((None,'invalid',None,expected))
        assert store.counts()['local_quarantine'] == sum(quarantine.values())
        store.close()
    assert len(records)==size
    now = datetime(2024,1,2,tzinfo=timezone.utc)
    raw_records = [(i,raw,label,identity,expected) for i,(raw,label,identity,expected) in enumerate(records) if raw]

    def parse_only():
        for _,raw,_,_,_ in raw_records:
            json.loads(raw)
            hashlib.sha256(raw).digest()

    def parse_hash_schema():
        for _,raw,_,_,_ in raw_records:
            parsed=json.loads(raw)
            hashlib.sha256(raw).digest()
            list(validator.iter_errors(parsed))

    def validated():
        for i,raw,_,_,_ in raw_records:
            event = json.loads(raw)
            normalize(raw,str(event['instrument_id']).encode(),'phase6.quality',0,i,now,validator,
                      [('contract_version',str(event['schema_version']).encode())])

    parse_time = timing(parse_only)
    schema_time = timing(parse_hash_schema)
    validation_time = timing(validated)
    outcomes = Counter()
    accepted_by_id: dict[str,set[str]] = defaultdict(set)
    expected_by_id: dict[str,set[str]] = defaultdict(set)
    meta = Counter()
    for i,raw,label,identity,expected in raw_records:
        event=json.loads(raw)
        row,_,_=normalize(raw,str(event['instrument_id']).encode(),'phase6.quality',0,i,now,validator,
                          [('contract_version',str(event['schema_version']).encode())])
        actual='valid' if row['validation_status']=='valid' else 'invalid'
        outcomes['correct_decision' if actual==label else 'incorrect_decision']+=1
        outcomes['actual_'+actual]+=1
        outcomes['expected_'+label]+=1
        if actual=='valid':
            accepted_by_id[identity].add(row['payload_hash'])
            for field in ('operator_id','lot_id','ambient_temp_c'):
                meta['missing_'+field]+=row[field] is None
        if label=='valid':
            expected_by_id[identity].add(hashlib.sha256(raw).hexdigest())
    outcomes['expected_invalid'] += sum(raw is None for raw,*_ in records)
    outcomes['actual_invalid'] += sum(raw is None for raw,*_ in records)
    outcomes['correct_decision'] += sum(raw is None for raw,*_ in records)
    canonical={key for key,hashes in accepted_by_id.items() if len(hashes)==1}
    expected_canonical={key for key,hashes in expected_by_id.items() if len(hashes)==1}
    assert canonical==expected_canonical
    assert outcomes['incorrect_decision']==0
    assert resolution['incorrect_merge']==0
    expected_valid=outcomes['expected_valid']
    expected_invalid=outcomes['expected_invalid']
    return {'size':size,'expected_valid_attempts':expected_valid,'expected_invalid_attempts':expected_invalid,
            'valid_acceptance_rate':outcomes['actual_valid']/expected_valid,
            'invalid_rejection_rate':outcomes['actual_invalid']/expected_invalid,
            'correct_station_resolution_rate':resolution['correct']/resolution['known'],
            'incorrect_station_merges':resolution['incorrect_merge'],
            'quarantine_accuracy':outcomes['correct_decision']/size,
            'edge_quarantine_reasons':dict(quarantine),
            'metadata_missing_among_valid_attempts':dict(meta),
            'canonical_expected':len(expected_canonical),'canonical_actual':len(canonical),
            'canonical_id_mismatches':len(canonical.symmetric_difference(expected_canonical)),
            'parse_hash_only':parse_time,'parse_hash_plus_schema':schema_time,
            'schema_validation_increment_ms':schema_time['median_ms']-parse_time['median_ms'],
            'full_normalize':validation_time,
            'validation_overhead_ratio_to_parse_hash_proxy':validation_time['median_ms']/parse_time['median_ms']}


def forecast_benchmark() -> dict:
    frozen_bytes=FROZEN.read_bytes()
    assert hashlib.sha256(frozen_bytes).hexdigest()==FROZEN_HASH
    saved=json.loads(frozen_bytes)
    rng=random.Random(SEED+1)
    start=datetime(2026,1,1,tzinfo=timezone.utc)
    cohorts=[]
    for i in range(30):
        slope=0.004 if i%3==0 else 0
        values=[slope*j+rng.gauss(0,0.04) for j in range(60)]
        cohorts.append([ReferencePoint(start+timedelta(days=j),v) for j,v in enumerate(values)])
    latency=timing(lambda:[forecast(points,0.30) for points in cohorts])
    short=[ReferencePoint(start+timedelta(days=j),0.01*j) for j in range(8)]
    insufficient=forecast(short,0.30)
    assert insufficient.status=='insufficient_history'
    counts=saved['forecast']['future_crossing']
    eligible=sum(saved['forecast']['selected_or_abstained'].get(x,0) for x in ('last','mean','linear','smooth'))
    return {'frozen_result_sha256':FROZEN_HASH,'final_cases':saved['forecast']['cases'],
            'eligible':eligible,'abstained':saved['forecast']['cases']-eligible,
            'selected_or_abstained':saved['forecast']['selected_or_abstained'],
            'heldout_method_horizon':saved['forecast']['test_scores_by_method_horizon'],
            'selected_policy_future_crossing':counts,
            'precision':counts.get('true_positive',0)/max(1,counts.get('true_positive',0)+counts.get('false_positive',0)),
            'recall':counts.get('true_positive',0)/max(1,counts.get('true_positive',0)+counts.get('false_negative',0)),
            'short_history_status':insufficient.status,'latency_30_histories':latency,
            'median_ms_per_history':latency['median_ms']/len(cohorts),
            'forecast_driven_maintenance_actions':0}


def capability_benchmark() -> dict:
    result=[]
    for n in (40,400,4000):
        baseline=[9.,11.]*20
        values=[9.,11.]*(n//2)
        expected_sigma=2/1.128
        expected_cp=20/(6*expected_sigma)
        expected_cpk=10/(3*expected_sigma)
        measured=capability(values,baseline,lower=0,upper=20)
        assert measured.status=='available'
        assert abs(measured.cp-expected_cp)<1e-12
        assert abs(measured.cpk-expected_cpk)<1e-12
        result.append({'cohort':'synthetic_instrument' if n!=400 else 'synthetic_batch',
                       'n':n,'status':measured.status,'cp':measured.cp,'cpk':measured.cpk,
                       'absolute_cp_error':abs(measured.cp-expected_cp),
                       'absolute_cpk_error':abs(measured.cpk-expected_cpk),
                       'latency':timing(lambda:capability(values,baseline,lower=0,upper=20))})
    insufficient=capability([9.,11.]*4,[9.,11.]*20,lower=0,upper=20)
    unstable=capability([16.]*40,[9.,11.]*20,lower=0,upper=20)
    assert insufficient.status=='insufficient_data' and unstable.status=='unstable'
    return {'stable_cohorts':result,'insufficient_status':insufficient.status,
            'unstable_status':unstable.status,'unstable_indices_withheld':unstable.cp is None and unstable.cpk is None}


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    result={'benchmark':'phase6_supplemental_phase5b_v1','seed':SEED,
            'data_quality':[quality(size) for size in (120,1200,6000)],
            'forecast':forecast_benchmark(),'capability':capability_benchmark()}
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8')
    print(json.dumps({'data_quality':[{k:v for k,v in item.items() if k not in ('parse_hash_only','full_normalize')}
                                  for item in result['data_quality']],
                      'forecast_latency':result['forecast']['latency_30_histories'],
                      'capability':result['capability']},indent=2))


if __name__=='__main__':
    main()
