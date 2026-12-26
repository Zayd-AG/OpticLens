"""Reproduce and categorize the 38 prior held-out drift misclassifications."""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from statistics import mean, stdev

from services.analysis.baseline import investigate
from services.analysis.evaluate import _case


PRIOR_SEEDS = (2203, 2309, 2411)


def diagnose() -> dict:
    rows = []
    for seed in PRIOR_SEEDS:
        for station in (0, 3, 7):
            for onset in (2, 6, 10):
                for magnitude in (0.12, 0.25, 0.45):
                    evidence = _case(seed, "instrument_drift", magnitude, onset, station)
                    result = investigate(evidence)
                    if result.cause == "instrument_drift":
                        continue
                    reference = evidence.current_reference
                    center = mean(evidence.baseline_reference)
                    sigma = stdev(evidence.baseline_reference)
                    n = len(reference)
                    xbar = (n - 1) / 2
                    sxx = sum((i - xbar) ** 2 for i in range(n))
                    slope = sum((i - xbar) * (v - mean(reference)) for i, v in enumerate(reference)) / sxx
                    intercept = mean(reference) - slope * xbar
                    residual = sum((v - intercept - slope * i) ** 2 for i, v in enumerate(reference))
                    slope_se = (residual / (n - 2) / sxx) ** .5
                    peer_shift = mean(evidence.matched_peer_differences)
                    detected = "instrument_drift" in result.signals or "instrument_bias" in result.signals
                    if not result.signals:
                        category = "no_anomaly_signal"
                        stage = "anomaly_detection"
                    elif not detected and "reference_ewma_candidate" in result.signals:
                        category = "ewma_and_peer_candidates_without_confirmation"
                        stage = "attribution_confirmation"
                    elif not detected:
                        category = "peer_candidate_without_reference_signal"
                        stage = "reference_detection"
                    elif abs(peer_shift) < evidence.practical_shift:
                        category = "matched_peer_gate"
                        stage = "attribution"
                    elif result.cause == "combined_faults":
                        category = "raw_variance_trend_confounding"
                        stage = "attribution"
                    elif result.cause == "instrument_bias":
                        category = "gradual_trend_labeled_abrupt_bias"
                        stage = "attribution"
                    else:
                        category = "other_attribution"
                        stage = "attribution"
                    rows.append({"seed": seed, "station": station, "onset": onset,
                                 "magnitude": magnitude, "predicted": result.cause,
                                 "signals": result.signals, "stage": stage, "category": category,
                                 "baseline_sd": sigma, "reference_mean_shift": mean(reference) - center,
                                 "slope_total": slope * (n - 1),
                                 "slope_t": slope / slope_se if slope_se else None,
                                 "peer_mean_shift": peer_shift,
                                 "reference_count": len(reference),
                                 "peer_count": len(evidence.matched_peer_differences),
                                 "certificate_valid": evidence.certificate_valid})
    return {"source_seeds": PRIOR_SEEDS, "drift_cases": 81, "failures": len(rows),
            "by_stage": dict(Counter(row["stage"] for row in rows)),
            "by_category": dict(Counter(row["category"] for row in rows)),
            "by_magnitude": {str(m): sum(row["magnitude"] == m for row in rows)
                             for m in (0.12, 0.25, 0.45)},
            "by_onset": {str(o): sum(row["onset"] == o for row in rows) for o in (2, 6, 10)},
            "cases": rows}


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = diagnose()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({k: v for k, v in result.items() if k != "cases"}, sort_keys=True))
