"""Seeded held-out screening study with truth kept outside investigate()."""

from __future__ import annotations

import argparse
import json
import random
from collections import Counter
from dataclasses import asdict, replace
from pathlib import Path

from .baseline import CAUSES, Evidence, investigate
from .ewma import ewma


def _case(seed: int, cause: str, magnitude: float, onset: int, station: int) -> Evidence:
    rng = random.Random(seed * 100003 + station * 997 + onset)
    base = tuple(rng.gauss(0, 0.08) for _ in range(40))
    current = [rng.gauss(0, 0.08) for _ in range(16)]
    peer = [rng.gauss(0, 0.04) for _ in range(12)]
    batch = [rng.gauss(0, 0.04) for _ in range(12)]
    operator = [rng.gauss(0, 0.04) for _ in range(12)]
    slope, slope_se = None, None
    if cause == "instrument_drift":
        current = [x + magnitude * max(0, i - onset) / max(1, 15 - onset) for i, x in enumerate(current)]
        peer = [x + magnitude for x in peer]
    elif cause == "instrument_bias":
        current = [x + magnitude for x in current]
        peer = [x + magnitude for x in peer]
    elif cause == "increased_noise":
        current = [x * (1 + 10 * magnitude) for x in current]
    elif cause == "defective_batch":
        batch = [x + magnitude for x in batch]
    elif cause == "environmental_effect":
        slope, slope_se = magnitude, 0.03
    elif cause == "operator_bias":
        operator = [x + magnitude for x in operator]
    elif cause == "combined_faults":
        current = [x + magnitude for x in current]
        batch = [x + magnitude for x in batch]
    elif cause == "insufficient_evidence":
        # A shifted production peer with no certified reference is ambiguous.
        peer = [x + magnitude for x in peer]
    elif cause != "normal_control":
        raise ValueError(cause)
    return Evidence(base, tuple(current), 8, 4, True, tuple(peer), tuple(batch),
                    slope, slope_se, tuple(operator), cause != "insufficient_evidence", 0.1)


def evaluate(seeds: tuple[int, ...] = (2203, 2309, 2411)) -> dict:
    if len(set(seeds)) != len(seeds):
        raise ValueError("seeds must be distinct")
    cases: list[tuple[str, str, int | None]] = []
    for seed in seeds:
        for station in (0, 3, 7):
            for onset in (2, 6, 10):
                for magnitude in (0.12, 0.25, 0.45):
                    for truth in CAUSES:
                        evidence = _case(seed, truth, magnitude, onset, station)
                        predicted = investigate(evidence).cause
                        delay = None
                        if truth in ("instrument_drift", "instrument_bias"):
                            for end in range(max(onset + 1, 8), 17):
                                partial = replace(evidence, current_reference=evidence.current_reference[:end])
                                if investigate(partial).cause == truth:
                                    delay = end - onset
                                    break
                        cases.append((truth, predicted, delay))
    labels = list(CAUSES)
    matrix = {actual: {pred: sum(a == actual and p == pred for a, p, _ in cases)
                       for pred in labels} for actual in labels}
    counts = Counter(a for a, _, _ in cases)
    metrics = {}
    for label in labels:
        tp = matrix[label][label]
        predicted_count = sum(matrix[actual][label] for actual in labels)
        metrics[label] = {"precision": tp / predicted_count if predicted_count else None,
                          "recall": tp / counts[label] if counts[label] else None,
                          "support": counts[label]}
    false_alarms = sum(p != "normal_control" for a, p, _ in cases if a == "normal_control")
    actionable_false_alarms = sum(p not in ("normal_control", "insufficient_evidence")
                                  for a, p, _ in cases if a == "normal_control")
    delays = [d for a, p, d in cases if a in ("instrument_drift", "instrument_bias") and d is not None]
    return {"seeds": seeds, "cases": len(cases), "design": "3 stations x 3 onset positions x 3 magnitudes per seed and cause",
            "magnitudes": (0.12, 0.25, 0.45), "onsets": (2, 6, 10), "confusion": matrix,
            "metrics": metrics, "normal_candidate_rate": false_alarms / counts["normal_control"],
            "normal_false_positive_rate": actionable_false_alarms / counts["normal_control"],
            "detection_delay_observed_mean": sum(delays) / len(delays) if delays else None,
            "detection_delay_observed_n": len(delays),
            "detection_delay_censored_n": sum(a in ("instrument_drift", "instrument_bias") for a, _, _ in cases) - len(delays),
            "ewma_tradeoff": ewma_tradeoff(seeds)}


def ewma_tradeoff(seeds: tuple[int, ...]) -> dict[str, dict]:
    """Independent 40-session sequences: 20 stable, then 20 shifted by 0.6 sigma."""
    result = {}
    for smoothing in (0.1, 0.2, 0.4):
        for width in (2.5, 3.0):
            false_cases = 0
            delays = []
            for seed in seeds:
                for replicate in range(100):
                    rng = random.Random(seed * 100003 + replicate)
                    values = [rng.gauss(0, 1) for _ in range(20)] + [rng.gauss(0.6, 1) for _ in range(20)]
                    flags = ewma(values, 0, 1, smoothing, width)
                    false_cases += any(p.alarm for p in flags[:20])
                    detected = next((i - 19 for i, p in enumerate(flags[20:], 20) if p.alarm), None)
                    if detected is not None:
                        delays.append(detected)
            n = len(seeds) * 100
            result[f"lambda={smoothing},L={width}"] = {
                "stable_sequence_false_alarm_rate": false_cases / n,
                "detected": len(delays), "censored": n - len(delays),
                "mean_detected_delay_sessions": sum(delays) / len(delays) if delays else None}
    return result


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = evaluate()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"cases": result["cases"], "false_positive_rate": result["normal_false_positive_rate"]}))


if __name__ == "__main__":
    main()

