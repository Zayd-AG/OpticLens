"""Read-only Cp/Cpk screen on representative seeded warehouse cohorts."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import services.api.app  # Initialize dashboard router before its direct import.
from scripts.benchmark_phase6_phase5b import timing
from scripts.seed_dashboard import env
from services.analysis.capability import capability
from services.api.dashboard import _ch


BASE="""FROM optitrace.canonical_analysis_v2 WHERE factory_id='F901'
AND metric_code='optical_transmission' AND recipe_id='R01' AND isNull(reference_id)
AND device_time>=toDateTime64('2025-01-01 00:00:00',6,'UTC')
AND device_time<toDateTime64('2025-12-28 00:00:00',6,'UTC')"""


def cohort(kind: str) -> dict:
    key='toString(instrument_id)' if kind=='instrument' else 'lot_id'
    extra='' if kind=='instrument' else ' AND isNotNull(lot_id)'
    top=_ch(f'SELECT {key} cohort,count() n {BASE}{extra} GROUP BY cohort ORDER BY n DESC,cohort LIMIT 1',{})[0]
    predicate='toString(instrument_id)' if kind=='instrument' else 'lot_id'
    rows=_ch(f"""SELECT value_normalized value {BASE}{extra}
      AND {predicate}={{cohort:String}} ORDER BY device_time,measurement_id LIMIT 1000""",
      {'cohort':top['cohort']})
    values=[float(x['value']) for x in rows]
    baseline,current=values[:40],values[40:]
    result=capability(current,baseline,lower=93,upper=95)
    return {'cohort_type':kind,'id':top['cohort'],'n':len(values),'baseline_n':len(baseline),
            'study_n':len(current),'specification':{'lower':93,'upper':95},
            'result':result.asdict(),
            'calculation_latency':timing(lambda:capability(current,baseline,lower=93,upper=95))}


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    env()
    result={'cohorts':[cohort('instrument'),cohort('batch')],
            'limitation':'Batch pooling may combine instruments; indices are withheld when the stability screen fails.'}
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(result,indent=2))


if __name__=='__main__':
    main()
