"""Held-out Phase 4 comparison with a strict real-model opt-in.

Synthetic truth remains in this scorer. The snapshot and agent modules receive
only operational readings, certificate context, and incident scope.
"""

from __future__ import annotations

import argparse
import json
import statistics
import time
import uuid
from dataclasses import asdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

from services.analysis.baseline import CAUSES as SOURCE_CAUSES
from services.analysis.warehouse import AnalysisMeasurement
from services.analysis.warehouse_fixture import OperationalCase, make_case

from .investigate import CAUSES, AgentRunError, InvalidReport, deterministic, run_model
from .providers import from_environment
from .tools import Incident, Snapshot

SPLITS = {"development": (6101, 6209, 6307),
          "final": (8101, 8207, 8309)}
MAGNITUDES = (0.12, 0.25, 0.45)
FREQUENCIES = (1, 4)
LABELS = tuple(sorted(CAUSES))
LABEL_MAP = {"increased_noise": "measurement_noise",
             "defective_batch": "manufacturing_batch",
             "normal_control": "no_signal"}
NS = uuid.UUID("ed11365a-7712-4e93-93ac-e9383e0c3020")


def _id(case: str, name: str) -> str:
    return str(uuid.uuid5(NS, case + ":" + name))


def _snapshot(case_id: str, case: OperationalCase) -> Snapshot:
    """Build operational context without a fault label or injected parameters."""
    start = datetime(2026, 1, 1, tzinfo=timezone.utc)
    middle, end = start + timedelta(hours=2), start + timedelta(hours=5)
    factory, instrument, peer, reference = (_id(case_id, x) for x in
        ("factory", "instrument", "peer", "reference"))
    incident = Incident(_id(case_id, "report"), factory, instrument,
        "optical_transmission", start.isoformat(), middle.isoformat(), end.isoformat())
    rows = []
    def add(name, station, when, value, product=None, lot=None, ref=None, operator=None, temp=None):
        rows.append(AnalysisMeasurement(_id(case_id, name), station, factory,
            when.isoformat(), product, lot, incident.metric_code,
            94.0 + value, "percent", ref, operator, temp))
    for i, value in enumerate(case.improved.baseline_reference):
        add(f"reference-base-{i}", instrument, start + timedelta(minutes=i),
            value, ref=reference, temp=21.0)
    for j, (i, value) in enumerate(zip(case.current_indexes, case.improved.current_reference)):
        add(f"reference-current-{j}", instrument, middle + timedelta(minutes=i),
            value, ref=reference, temp=21.0)
    for i, diff in enumerate(case.improved.matched_peer_baseline):
        t = start + timedelta(minutes=60+i)
        product = _id(case_id, f"base-product-{i}")
        add(f"product-base-target-{i}", instrument, t, diff, product, "control")
        add(f"product-base-peer-{i}", peer, t, 0.0, product, "control")
    for i, diff in enumerate(case.improved.matched_peer_current):
        t = middle + timedelta(minutes=30+i)
        product = _id(case_id, f"current-product-{i}")
        add(f"product-target-{i}", instrument, t, diff, product, "current")
        add(f"product-peer-{i}", peer, t, 0.0, product, "current")
    for i, shift in enumerate(case.improved.batch_peer_differences):
        t = middle + timedelta(minutes=60+i)
        product = _id(case_id, f"batch-product-{i}")
        add(f"batch-target-{i}", instrument, t, shift, product, "suspect")
        add(f"batch-peer-{i}", peer, t, shift, product, "suspect")
    for i, shift in enumerate(case.improved.operator_differences):
        t = middle + timedelta(minutes=75+i)
        add(f"operator-a-{i}", instrument, t, shift,
            _id(case_id, f"operator-a-product-{i}"), "operator-check",
            operator=_id(case_id, "operator-a"))
        add(f"operator-b-{i}", instrument, t, 0.0,
            _id(case_id, f"operator-b-product-{i}"), "operator-check",
            operator=_id(case_id, "operator-b"))
    for i, value in enumerate(case.environmental_values):
        add(f"environment-{i}", instrument, middle + timedelta(minutes=90+i),
            value, _id(case_id, f"env-product-{i}"), "environment",
            temp=case.temperatures[i])
    valid_to = end + timedelta(days=1) if case.improved.reference_certificate_valid else middle
    cert = {"id": reference, "metric_code": incident.metric_code,
            "nominal_value": 94.0, "uncertainty": 0.04,
            "valid_from": (start-timedelta(days=1)).isoformat(),
            "valid_to": valid_to.isoformat(), "certificate_ref": "synthetic-fixture"}
    calibration = {"id": _id(case_id, "calibration"), "reference_id": reference,
                   "performed_at": start.isoformat(), "signed_off_at": start.isoformat(),
                   "result": "pass"}
    return Snapshot(incident,
        {"id": instrument, "serial": "synthetic-"+instrument[:8],
         "instrument_type": "optical", "status": "active",
         "installed_at": (start-timedelta(days=365)).isoformat()},
        (calibration,), (cert,), (), tuple(rows), max(r.device_time for r in rows))


def _metrics(rows: list[dict]) -> dict:
    confusion = {actual: {pred: sum(r["truth"] == actual and r["prediction"] == pred for r in rows)
                          for pred in LABELS} for actual in LABELS}
    by_class = {}
    for label in LABELS:
        tp = confusion[label][label]
        support = sum(confusion[label].values())
        predicted = sum(confusion[actual][label] for actual in LABELS)
        by_class[label] = {"precision": tp/predicted if predicted else None,
                           "recall": tp/support if support else None,
                           "support": support}
    latencies = sorted(r["latency_ms"] for r in rows)
    costs = [r["estimated_api_cost_usd"] for r in rows]
    return {"cases": len(rows), "accuracy": sum(r["truth"] == r["prediction"] for r in rows)/len(rows),
            "per_class": by_class, "confusion": confusion,
            "abstention_rate": sum(r["prediction"] == "insufficient_evidence" for r in rows)/len(rows),
            "unsupported_factual_claim_attempts": sum(r["unsupported_claim"] for r in rows),
            "invalid_output_count": sum(r["invalid_report"] for r in rows),
            "provider_or_budget_error_count": sum(r["error"] and not r["invalid_report"] for r in rows),
            "accepted_evidence_reference_correctness": 1.0 if any(not r["error"] for r in rows) else None,
            "mean_latency_ms": statistics.mean(latencies),
            "p95_latency_ms": latencies[int(0.95*(len(latencies)-1))],
            "mean_tool_call_count": statistics.mean(r["tool_call_count"] for r in rows),
            "input_tokens": sum(r["input_tokens"] for r in rows),
            "output_tokens": sum(r["output_tokens"] for r in rows),
            "estimated_api_cost_usd": sum(costs) if all(c is not None for c in costs) else None}


def evaluate(*, split: str = "final", real_model: bool = False,
             max_cases: int | None = None) -> dict:
    if split not in SPLITS:
        raise ValueError("unknown evaluation split")
    provider = from_environment() if real_model else None
    methods = ("deterministic_rule", "fixed_summary_llm", "tool_calling_llm")
    rows = {method: [] for method in methods}
    n = 0
    for seed_index, seed in enumerate(SPLITS[split]):
        onset = (2, 6, 10)[seed_index]
        for cause in SOURCE_CAUSES:
            for magnitude in MAGNITUDES:
                for frequency in FREQUENCIES:
                    case_id = f"heldout-{seed}-{n}"
                    operational = make_case(seed, 3, onset, magnitude, frequency, cause)
                    snapshot = _snapshot(case_id, operational)
                    truth = LABEL_MAP.get(cause, cause)
                    selected = methods if provider else ("deterministic_rule",)
                    for method in selected:
                        started = time.perf_counter()
                        try:
                            result = deterministic(snapshot) if method == "deterministic_rule" else run_model(
                                snapshot, provider, tool_calling=method == "tool_calling_llm")
                            prediction = result.ranked_hypotheses[0]["cause_code"]
                            rows[method].append({"truth": truth, "prediction": prediction,
                                "latency_ms": result.latency_ms, "tool_call_count": result.tool_call_count,
                                "input_tokens": result.input_tokens,
                                "output_tokens": result.output_tokens,
                                "estimated_api_cost_usd": result.estimated_api_cost_usd,
                                "invalid_report": False, "unsupported_claim": False,
                                "error": False})
                        except Exception as exc:
                            invalid = isinstance(exc, InvalidReport) or getattr(exc, "invalid_report", False)
                            unsupported = invalid and ("unsupported evidence" in str(exc) or
                                "unsupported maintenance" in str(exc))
                            rows[method].append({"truth": truth,
                                "prediction": "insufficient_evidence",
                                "latency_ms": getattr(exc, "latency_ms",
                                                      (time.perf_counter()-started)*1000),
                                "tool_call_count": getattr(exc, "tool_call_count", 0),
                                "input_tokens": getattr(exc, "input_tokens", 0),
                                "output_tokens": getattr(exc, "output_tokens", 0),
                                "estimated_api_cost_usd": getattr(exc, "cost_usd", None),
                                "invalid_report": invalid, "unsupported_claim": unsupported,
                                "error": True,
                                "error_type": type(exc).__name__})
                    n += 1
                    if max_cases is not None and n >= max_cases:
                        break
                if max_cases is not None and n >= max_cases:
                    break
            if max_cases is not None and n >= max_cases:
                break
        if max_cases is not None and n >= max_cases:
            break
    return {"dataset": "phase4-synthetic-v1", "split": split,
            "seeds": SPLITS[split],
            "magnitudes": MAGNITUDES, "reference_frequencies": FREQUENCIES,
            "cases": n, "truth_boundary": "truth used only in scorer after snapshot construction",
            "real_model_runs": bool(real_model),
            "model": provider.config.model if provider else None,
            "methods": {name: _metrics(rows[name]) if rows[name] else
                {"status": "not_run_no_authorized_model_endpoint"} for name in methods}}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--split", choices=SPLITS, default="final")
    parser.add_argument("--real-model", action="store_true",
                        help="explicitly authorize actual calls to the configured model endpoint")
    parser.add_argument("--max-cases", type=int, default=None,
                        help="pilot only; omit for the full held-out comparison")
    args = parser.parse_args()
    if args.max_cases is not None and args.max_cases < 1:
        parser.error("max-cases must be positive")
    result = evaluate(split=args.split, real_model=args.real_model,
                      max_cases=args.max_cases)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    print(json.dumps({"cases": result["cases"], "real_model_runs": result["real_model_runs"],
                      "output": str(args.output)}))


if __name__ == "__main__":
    main()
