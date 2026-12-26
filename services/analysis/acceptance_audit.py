"""Read-only Phase 3 acceptance audit; truth is opened only after decisions exist."""

from __future__ import annotations

import argparse
import hashlib
import inspect
import json
from pathlib import Path

from .baseline import investigate
from .evaluate_remediation import _observations
from .improved import investigate_v2
from .warehouse_cohorts import build_case_evidence


FORBIDDEN = {"truth", "fault_ids", "true_quality", "ground_truth", "cause",
             "magnitude", "onset", "seed", "scenario_split"}


def audit(operational_dir: Path, truth_dir: Path, decisions_path: Path,
          warehouse_score_path: Path, direct_score_path: Path) -> dict:
    op = operational_dir.resolve()
    restricted = truth_dir.resolve()
    if op == restricted or op in restricted.parents or restricted in op.parents:
        raise ValueError("operational and truth directories must be disjoint")
    cases = json.loads((op / "cases.json").read_text(encoding="utf-8"))
    manifest = json.loads((op / "manifest.json").read_text(encoding="utf-8"))
    if any(FORBIDDEN & set(case) for case in cases):
        raise ValueError("truth-like key in operational case metadata")
    physical = 0
    for factory, expected in manifest["rows_by_factory"].items():
        path = op / f"{factory}.ndjson"
        digest = hashlib.sha256()
        count = 0
        with path.open("rb") as source:
            for raw in source:
                digest.update(raw)
                count += 1
                row = json.loads(raw)
                if FORBIDDEN & set(row):
                    raise ValueError("truth-like key in warehouse attempt")
                if FORBIDDEN & set(json.loads(row["raw_payload"])):
                    raise ValueError("truth-like key in source payload")
        if count != expected or digest.hexdigest() != manifest["operational_hashes"][factory]:
            raise ValueError("operational row count/hash mismatch")
        physical += count
    decisions = json.loads(decisions_path.read_text(encoding="utf-8"))["decisions"]
    if len(cases) != len(decisions) or len(decisions) != 2187:
        raise ValueError("case count mismatch")
    truth = {r["case_id"]: r for r in json.loads((restricted / "truth.json").read_text(encoding="utf-8"))}
    decision_by_id = {r["case_id"]: r for r in decisions}
    if set(truth) != set(decision_by_id):
        raise ValueError("case identity mismatch")
    mismatches = []
    eligible = 0
    for case_id, hidden in truth.items():
        old, improved, _ = _observations(hidden["seed"], hidden["station"], hidden["onset"],
                                         hidden["magnitude"], hidden["frequency"], hidden["truth"])
        record = decision_by_id[case_id]
        predictions = {"original": investigate(old).cause,
                       "improved_no_reference": investigate_v2(improved, with_reference=False).cause,
                       "improved_reference": investigate_v2(improved, with_reference=True).cause}
        if any(record[name]["cause"] != prediction for name, prediction in predictions.items()):
            mismatches.append(case_id)
        # This predicate is fixed by the freeze and contains no predictions.
        eligible += (hidden["truth"] == "instrument_drift" and hidden["magnitude"] >= .25 and
                     hidden["onset"] <= 6 and hidden["frequency"] <= 2 and
                     record["certificate_valid"] and record["reference_count"] >= 8)
    direct = json.loads(direct_score_path.read_text(encoding="utf-8"))
    warehouse = json.loads(warehouse_score_path.read_text(encoding="utf-8"))
    aggregate_equal = all(warehouse["variants"][name] == direct["variants"][name]
                          for name in ("original", "improved_no_reference", "improved_reference"))
    if mismatches or not aggregate_equal or eligible != 50:
        raise ValueError("warehouse/direct parity or eligibility failed")
    for function in (investigate, investigate_v2, build_case_evidence):
        source = inspect.getsource(function)
        if "truth.json" in source or "fault_ids" in source or "true_quality" in source:
            raise ValueError("ground-truth reference in detector")
    coverage = {}
    for name, result in warehouse["variants"].items():
        coverage[name] = {"overall_recall_drift": result["metrics"]["instrument_drift"]["recall"],
                          "eligible_recall_drift": result["eligible_strong_drift"]["recall"],
                          "attributed_false_alert_rate": result["attributed_false_positive_rate"],
                          "abstention_rate": result["abstention_rate"],
                          "classification_coverage": 1 - result["abstention_rate"],
                          "observable_drift_coverage": eligible / 243}
    return {"operational_rows_audited": physical, "cases": len(decisions),
            "per_case_prediction_mismatches": len(mismatches),
            "all_aggregate_metrics_equal": aggregate_equal,
            "eligible_cases_from_predicate": eligible,
            "truth_file_outside_operational_directory": True,
            "no_truth_like_fields_in_operational_rows": True,
            "detector_source_has_no_truth_file_access": True,
            "coverage": coverage}


def main() -> None:
    parser = argparse.ArgumentParser()
    for name in ("operational-dir", "truth-dir", "decisions", "warehouse-score", "direct-score", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    args = parser.parse_args()
    result = audit(args.operational_dir, args.truth_dir, args.decisions, args.warehouse_score,
                   args.direct_score)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({k: v for k, v in result.items() if k != "coverage"}, sort_keys=True))


if __name__ == "__main__":
    main()

