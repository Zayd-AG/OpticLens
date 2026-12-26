"""Fresh seeded diagnostics for Phase 5B only; Phase 3/4 freezes stay intact."""
from __future__ import annotations

import argparse
import json
import random
from collections import Counter
from datetime import datetime, timedelta, timezone
from math import sqrt
from pathlib import Path
from statistics import mean, median

from services.analysis.change_point import estimate_onset
from services.analysis.forecast import ReferencePoint, forecast


def evaluate() -> dict:
    start = datetime(2026,1,1,tzinfo=timezone.utc)
    forecast_cases = []
    aggregate = {method:{h:[] for h in ('1','3','5')}
                 for method in ('last','mean','linear','smooth')}
    warnings = Counter()
    chosen = Counter()
    for kind in ('steady','trend','abrupt'):
        for seed in range(6101,6141):
            rng = random.Random(f'phase5b-forecast:{kind}:{seed}')
            slope = 0.0047 if kind == 'trend' else 0
            series = [slope*i + (0.35 if kind == 'abrupt' and i>=40 else 0)
                      + rng.gauss(0,0.04) for i in range(65)]
            history = [ReferencePoint(start+timedelta(days=i),x) for i,x in enumerate(series[:60])]
            result = forecast(history,0.30)
            chosen[result.selected_method or result.status] += 1
            if result.status == 'available':
                for method,scored in result.backtest['test'].items():
                    for horizon,metrics in scored.items():
                        aggregate[method][horizon].append(metrics)
                actual_cross = any(abs(x)>=0.30 for x in series[60:65])
                predicted_cross = result.crossing_step is not None
                warnings['true_positive' if predicted_cross and actual_cross else
                         'false_positive' if predicted_cross else
                         'false_negative' if actual_cross else 'true_negative'] += 1
            forecast_cases.append({'kind':kind,'seed':seed,'status':result.status,
                'selected_method':result.selected_method,'crossing_step':result.crossing_step})
    scores = {}
    for method,horizons in aggregate.items():
        scores[method] = {}
        for horizon,items in horizons.items():
            count = sum(x['n'] for x in items)
            if count:
                mae = sum(x['mae']*x['n'] for x in items)/count
                rmse = sqrt(sum(x['rmse']**2*x['n'] for x in items)/count)
                scores[method][horizon] = {'predictions':count,'mae':mae,'rmse':rmse,
                    'false_warnings':sum(x['false_warnings'] for x in items),
                    'crossing_hits':sum(x['crossing_hits'] for x in items),
                    'crossing_misses':sum(x['crossing_misses'] for x in items)}
    change_cases = []
    for kind in ('clean','abrupt'):
        for magnitude in ((0.,) if kind=='clean' else (1.5,2.5)):
            for seed in range(7101,7161):
                rng = random.Random(f'phase5b-change:{kind}:{magnitude}:{seed}')
                baseline=[rng.gauss(0,1) for _ in range(40)]
                onset = 20 if seed%2 else 40
                current=[rng.gauss(0,1)+(magnitude if kind=='abrupt' and i>=onset else 0)
                         for i in range(80)]
                result=estimate_onset(baseline,current)
                change_cases.append({'kind':kind,'magnitude_sigma':magnitude,'seed':seed,
                    'onset':onset if kind=='abrupt' else None,'status':result.status,
                    'first_alarm':result.first_alarm_index,'estimated_onset':result.onset_index})
    clean=[x for x in change_cases if x['kind']=='clean']
    changes=[x for x in change_cases if x['kind']=='abrupt']
    detected=[x for x in changes if x['first_alarm'] is not None]
    localized=[x for x in detected if x['estimated_onset'] is not None]
    return {
      'evaluation':'fresh_phase5b_synthetic_final_v2',
      'forecast':{'cases':len(forecast_cases),'selected_or_abstained':dict(chosen),
                  'test_scores_by_method_horizon':scores,'future_crossing':dict(warnings),
                  'individual_cases':forecast_cases},
      'change_point':{'cases':len(change_cases),
                      'clean_false_alert_rate':sum(x['first_alarm'] is not None for x in clean)/len(clean),
                      'abrupt_detection_rate':len(detected)/len(changes),
                      'median_detection_delay':median(x['first_alarm']-x['onset'] for x in detected),
                      'median_localization_error':median(abs(x['estimated_onset']-x['onset']) for x in localized),
                      'by_magnitude':{str(m):{'n':sum(x['magnitude_sigma']==m for x in changes),
                          'detected':sum(x['magnitude_sigma']==m and x['first_alarm'] is not None for x in changes)}
                          for m in (1.5,2.5)},'individual_cases':change_cases}}


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    result=evaluate()
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8')
    print(json.dumps({k:{x:y for x,y in v.items() if x!='individual_cases'} for k,v in result.items() if isinstance(v,dict)},indent=2))


if __name__=='__main__':
    main()
