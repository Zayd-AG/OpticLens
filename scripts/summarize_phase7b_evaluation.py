"""Score every persisted Phase 7B case, including failed attempts."""
import json
from collections import Counter
from pathlib import Path

source=Path("data/phase7b/operational_workflow_fresh.jsonl")
rows=[json.loads(line) for line in source.read_text(encoding="utf-8").splitlines()]
assert len(rows)==162 and len({r["case_id"] for r in rows})==162
labels=sorted({r["truth"] for r in rows})
matrix={actual:{pred:sum(r["truth"]==actual and
    (r["prediction"] if r["prediction"] is not None else "job_failure")==pred for r in rows)
                for pred in labels+["job_failure"]} for actual in labels}
classes={}
for label in labels:
    tp=matrix[label][label]
    support=sum(matrix[label].values())
    predicted=sum(matrix[actual][label] for actual in labels)
    classes[label]={"support":support,"precision":tp/predicted if predicted else None,
                    "recall":tp/support if support else None}
correct=sum(r["truth"]==r["prediction"] for r in rows)
abstentions=sum(r["prediction"]=="insufficient_evidence" for r in rows)
classified=[r for r in rows if r["prediction"] not in ("insufficient_evidence",None)]
drift=[r for r in rows if r["truth"]=="instrument_drift"]
observable=[r for r in drift if r["observable_drift"]]
clean=[r for r in rows if r["truth"]=="no_signal"]
summary={"cases":len(rows),"completed":sum(r["job_status"]=="succeeded" for r in rows),
    "accuracy":correct/len(rows),"correct":correct,"abstentions":abstentions,
    "abstention_rate":abstentions/len(rows),"coverage":len(classified)/len(rows),
    "classified_accuracy":sum(r["truth"]==r["prediction"] for r in classified)/len(classified),
    "incorrect_attribution":sum(r["truth"]!=r["prediction"] for r in classified),
    "instrument_drift_recall":sum(r["prediction"]=="instrument_drift" for r in drift)/len(drift),
    "observable_drift_cases":len(observable),
    "observable_drift_recall":sum(r["prediction"]=="instrument_drift" for r in observable)/len(observable),
    "clean_false_alerts":sum(r["prediction"] not in ("no_signal","insufficient_evidence",None) for r in clean),
    "clean_false_alert_rate":sum(r["prediction"] not in ("no_signal","insufficient_evidence",None) for r in clean)/len(clean),
    "per_class":classes,"confusion":matrix}
target=source.with_name("operational_workflow_summary.json")
target.write_text(json.dumps(summary,indent=2,sort_keys=True)+"\n",encoding="utf-8")
print(json.dumps({k:summary[k] for k in ("cases","completed","accuracy","coverage",
    "abstention_rate","classified_accuracy","instrument_drift_recall",
    "observable_drift_recall","clean_false_alert_rate")},indent=2))
