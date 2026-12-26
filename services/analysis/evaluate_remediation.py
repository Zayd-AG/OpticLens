"""Three-split synthetic case evaluation for Phase 3 remediation.

Truth exists only in this scorer. Neither detector accepts a label or fault
parameter. Operational arrays emulate session-aggregated reference and matched
part observations; the simulator integration is tested separately.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import random
from collections import Counter
from dataclasses import replace
from pathlib import Path

from .baseline import CAUSES, Evidence, investigate
from .environment import regress
from .improved import EvidenceV2, investigate_v2


SPLITS = {"development": (3101, 3203, 3307),
          "tuning": (4103, 4201, 4307),
          "final": (5101, 5209, 5303)}
MAGNITUDES = (0.12, 0.25, 0.45)
FREQUENCIES = (1, 2, 4)
ONSETS = (2, 6, 10)
STATIONS = (0, 3, 7)


def _observations(seed: int, station: int, onset: int, magnitude: float,
                  frequency: int, cause: str) -> tuple[Evidence, EvidenceV2, tuple[int, ...]]:
    # Independent generator seed. No truth field is passed to either method.
    rng = random.Random(seed * 100003 + station * 997 + onset * 47 + int(magnitude * 100) * 13
                        + frequency * 719 + CAUSES.index(cause) * 7919)
    baseline = tuple(rng.gauss(0, 0.08) for _ in range(40))
    current_full = [rng.gauss(0, 0.08) for _ in range(16)]
    peer_baseline = tuple(rng.gauss(0, 0.055) for _ in range(24))
    peer_current = [rng.gauss(0, 0.055) for _ in range(16)]
    batch = [rng.gauss(0, 0.05) for _ in range(12)]
    operator = [rng.gauss(0, 0.05) for _ in range(12)]
    temperatures = [19.5 + i * 0.25 + rng.gauss(0, 0.2) for i in range(16)]
    env_y = [rng.gauss(0, 0.06) for _ in range(16)]
    if cause in ("instrument_drift", "combined_faults"):
        for i in range(16):
            contribution = magnitude * max(0, i - onset) / max(1, 15 - onset)
            current_full[i] += contribution
            peer_current[i] += contribution
    if cause == "instrument_bias":
        current_full = [x + magnitude for x in current_full]
        peer_current = [x + magnitude for x in peer_current]
    if cause == "increased_noise":
        current_full = [x * (1 + 9 * magnitude) for x in current_full]
    if cause in ("defective_batch", "combined_faults"):
        batch = [x + magnitude for x in batch]
    if cause == "operator_bias":
        operator = [x + magnitude for x in operator]
    if cause == "environmental_effect":
        env_y = [y + 0.08 * (t - 21.5) * (magnitude / 0.25) for y, t in zip(env_y, temperatures)]
    if cause == "insufficient_evidence":
        peer_current = [x + magnitude for x in peer_current]
    regression = regress(env_y, {"temperature_c": temperatures})
    slope, slope_se = regression.coefficients[1], regression.standard_errors[1]
    # A minority of cases have an expired certificate; missing sessions and
    # sparse cadence are independent of cause. They must remain in denominators.
    expired = rng.random() < 0.08 or cause == "insufficient_evidence"
    missing = {i for i in range(16) if rng.random() < 0.08}
    indexes = tuple(i for i in range(0, 16, frequency) if i not in missing)
    current = tuple(current_full[i] for i in indexes)
    peer = tuple(peer_current)
    cert_valid = not expired
    original = Evidence(baseline, current, 40, len(current), True,
                        peer, tuple(batch), slope, slope_se, tuple(operator), cert_valid, 0.1)
    improved = EvidenceV2(baseline, current, peer_baseline, peer, cert_valid, 0.04,
                          tuple(batch), tuple(operator), slope, slope_se, 0.1)
    return original, improved, indexes


def _summary(rows: list[dict]) -> dict:
    labels = list(CAUSES)
    matrix = {actual: {pred: sum(r["truth"] == actual and r["prediction"] == pred for r in rows)
                       for pred in labels} for actual in labels}
    metrics = {}
    for label in labels:
        tp = matrix[label][label]
        support = sum(matrix[label].values())
        predicted = sum(matrix[a][label] for a in labels)
        metrics[label] = {"precision": tp / predicted if predicted else None,
                          "recall": tp / support if support else None, "support": support}
    clean = [r for r in rows if r["truth"] == "normal_control"]
    drift = [r for r in rows if r["truth"] == "instrument_drift"]
    strong = [r for r in drift if r["magnitude"] >= 0.25 and r["onset"] <= 6 and
              r["frequency"] <= 2 and r["certificate_valid"] and r["reference_count"] >= 8]
    delays = [r["delay"] for r in drift if r["delay"] is not None]
    return {"cases": len(rows), "confusion": matrix, "metrics": metrics,
            "attributed_false_positive_rate": sum(r["prediction"] not in ("normal_control", "insufficient_evidence")
                                                  for r in clean) / len(clean),
            "clean_abstention_rate": sum(r["prediction"] == "insufficient_evidence" for r in clean) / len(clean),
            "abstention_rate": sum(r["prediction"] == "insufficient_evidence" for r in rows) / len(rows),
            "anomaly_detection_recall_drift": sum(r["anomaly"] for r in drift) / len(drift),
            "drift_attribution_accuracy": sum(r["prediction"] == "instrument_drift" for r in drift) / len(drift),
            "eligible_strong_drift": {"n": len(strong), "correct": sum(r["prediction"] == "instrument_drift" for r in strong),
                                      "recall": sum(r["prediction"] == "instrument_drift" for r in strong) / len(strong) if strong else None},
            "delay": {"observed_n": len(delays), "censored_n": len(drift) - len(delays),
                      "mean_detected_sessions": sum(delays) / len(delays) if delays else None},
            "by_magnitude": {str(m): {"n": sum(r["magnitude"] == m and r["truth"] == "instrument_drift" for r in drift),
                                      "correct": sum(r["magnitude"] == m and r["prediction"] == "instrument_drift" for r in drift)}
                             for m in MAGNITUDES},
            "by_reference_frequency": {str(f): {"n": sum(r["frequency"] == f and r["truth"] == "instrument_drift" for r in drift),
                                              "correct": sum(r["frequency"] == f and r["prediction"] == "instrument_drift" for r in drift),
                                              "abstained": sum(r["frequency"] == f and r["prediction"] == "insufficient_evidence" for r in drift)}
                                       for f in FREQUENCIES},
            "by_seed": {str(seed): {"clean_n": sum(r["seed"] == seed and r["truth"] == "normal_control" for r in clean),
                                   "clean_attributed_false": sum(r["seed"] == seed and r["truth"] == "normal_control" and
                                                                 r["prediction"] not in ("normal_control", "insufficient_evidence") for r in clean),
                                   "eligible_strong_drift_n": sum(r["seed"] == seed for r in strong),
                                   "eligible_strong_drift_correct": sum(r["seed"] == seed and r["prediction"] == "instrument_drift" for r in strong)}
                        for seed in sorted({r["seed"] for r in rows})}}


def evaluate(split: str) -> dict:
    if split not in SPLITS:
        raise ValueError("split must be development, tuning or final")
    variants = {"original": [], "improved_no_reference": [], "improved_reference": []}
    for seed in SPLITS[split]:
        for station in STATIONS:
            for onset in ONSETS:
                for magnitude in MAGNITUDES:
                    for frequency in FREQUENCIES:
                        for cause in CAUSES:
                            original, evidence, indexes = _observations(seed, station, onset, magnitude, frequency, cause)
                            predictions = {"original": investigate(original),
                                           "improved_no_reference": investigate_v2(evidence, with_reference=False),
                                           "improved_reference": investigate_v2(evidence, with_reference=True)}
                            for name, result in predictions.items():
                                prediction = result.cause
                                anomaly = bool(result.signals) if name == "original" else result.anomaly_detected
                                delay = None
                                if cause == "instrument_drift" and name != "improved_no_reference":
                                    for count in range(8, len(indexes) + 1):
                                        if name == "original":
                                            partial = replace(original, current_reference=original.current_reference[:count],
                                                              reference_sessions_current=count)
                                            test = investigate(partial)
                                            found = test.cause == "instrument_drift"
                                        else:
                                            partial = replace(evidence, current_reference=evidence.current_reference[:count])
                                            found = investigate_v2(partial, with_reference=True).cause == "instrument_drift"
                                        if found:
                                            delay = max(0, indexes[count - 1] - onset + 1)
                                            break
                                variants[name].append({"truth": cause, "prediction": prediction,
                                                       "anomaly": anomaly, "delay": delay,
                                                       "seed": seed,
                                                       "magnitude": magnitude, "frequency": frequency,
                                                       "onset": onset, "station": station,
                                                       "certificate_valid": evidence.reference_certificate_valid,
                                                       "reference_count": len(evidence.current_reference)})
    return {"split": split, "seeds": SPLITS[split],
            "algorithm_version": "phase3-remediation-1",
            "improved_source_sha256": hashlib.sha256(Path(__file__).with_name("improved.py").read_bytes()).hexdigest(),
            "evaluation_source_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
            "design": {"stations": STATIONS, "onsets": ONSETS, "magnitudes": MAGNITUDES,
                       "reference_frequency_sessions": FREQUENCIES, "causes": CAUSES},
            "variants": {name: _summary(rows) for name, rows in variants.items()}}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--split", required=True, choices=SPLITS)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = evaluate(args.split)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({name: {"false_positive": val["attributed_false_positive_rate"],
                             "drift_recall": val["metrics"]["instrument_drift"]["recall"],
                             "eligible_strong_drift": val["eligible_strong_drift"]}
                      for name, val in result["variants"].items()}, sort_keys=True))
