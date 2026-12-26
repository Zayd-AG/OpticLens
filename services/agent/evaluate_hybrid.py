"""Resumable fresh held-out comparison of deterministic and hybrid reports."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import statistics
import time
import uuid
from collections import Counter
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path

from services.agent.evaluate import (FREQUENCIES, LABEL_MAP, MAGNITUDES,
                                     SOURCE_CAUSES, _metrics, _snapshot)
from services.agent.evaluate_local import GPUSampler, _model_metadata
from services.agent.hybrid import VERIFY_BY_CAUSE, annotation_policy, run_hybrid
from services.agent.investigate import deterministic
from services.agent.providers import OllamaProvider, from_environment, http_transport
from services.analysis.warehouse_fixture import make_case

SPLITS = {"development": (6101, 6209, 6307), "final": (9101, 9209, 9307)}
METHODS = ("deterministic_report", "hybrid_report")


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _append(path: Path, row: dict) -> None:
    with path.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(row, sort_keys=True, default=str) + "\n")
        stream.flush()
        os.fsync(stream.fileno())


def _read(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def _cases(split: str):
    n = 0
    for seed_index, seed in enumerate(SPLITS[split]):
        onset = (2, 6, 10)[seed_index]
        for cause in SOURCE_CAUSES:
            for magnitude in MAGNITUDES:
                for frequency in FREQUENCIES:
                    case_id = f"hybrid-heldout-{seed}-{n}"
                    operational = make_case(seed, 3, onset, magnitude, frequency, cause)
                    yield n, case_id, LABEL_MAP.get(cause, cause), _snapshot(case_id, operational)
                    n += 1


def _model_run(snapshot, provider: OllamaProvider) -> dict:
    calls = []

    def transport(url, headers, body, timeout):
        started = time.perf_counter()
        try:
            response = http_transport(url, headers, body, timeout)
        except Exception as exc:
            calls.append({"status": "error", "error_type": type(exc).__name__,
                          "latency_ms": (time.perf_counter()-started)*1000})
            raise
        message = response.get("message") or {}
        calls.append({"status": "response", "latency_ms": (time.perf_counter()-started)*1000,
                      "prompt_tokens": response.get("prompt_eval_count"),
                      "output_tokens": response.get("eval_count"),
                      "done_reason": response.get("done_reason"),
                      "content": message.get("content", "")[:12000],
                      "tool_calls": message.get("tool_calls") or []})
        return response

    measured = OllamaProvider(provider.config, transport)
    with GPUSampler() as gpu:
        try:
            result = run_hybrid(snapshot, measured)
            return {"status": result.annotation_status,
                    "prediction": result.report.ranked_hypotheses[0]["cause_code"],
                    "report": asdict(result.report),
                    "deterministic_report": asdict(result.deterministic_report),
                    "explanation": result.explanation,
                    "model_selected_evidence": result.model_selected_evidence,
                    "model_override_attempt": result.model_override_attempt,
                    "error_type": result.error_type,
                    "error_message": result.error_message,
                    "model_latency_ms": result.model_latency_ms,
                    "model_calls": result.model_calls,
                    "latency_ms": result.report.latency_ms,
                    "input_tokens": result.input_tokens,
                    "output_tokens": result.output_tokens,
                    "tool_call_count": result.report.tool_call_count,
                    "peak_gpu_memory_mib": gpu.peak_mib,
                    "provider_calls": calls}
        except Exception as exc:
            # Unexpected implementation failures still produce an explicit
            # record and deterministic fallback for operational continuity.
            baseline = deterministic(snapshot)
            return {"status": "implementation_failure_explicit_fallback",
                    "prediction": baseline.ranked_hypotheses[0]["cause_code"],
                    "report": asdict(baseline), "deterministic_report": asdict(baseline),
                    "explanation": [], "model_selected_evidence": [],
                    "model_override_attempt": False,
                    "error_type": type(exc).__name__, "error_message": str(exc)[:240],
                    "model_latency_ms": 0, "model_calls": len(calls),
                    "latency_ms": baseline.latency_ms, "input_tokens": 0,
                    "output_tokens": 0, "tool_call_count": baseline.tool_call_count,
                    "peak_gpu_memory_mib": gpu.peak_mib, "provider_calls": calls}


def _one(snapshot, method: str, provider: OllamaProvider) -> dict:
    if method == "hybrid_report":
        return _model_run(snapshot, provider)
    report = deterministic(snapshot)
    return {"status": "completed", "prediction": report.ranked_hypotheses[0]["cause_code"],
            "report": asdict(report), "deterministic_report": asdict(report),
            "latency_ms": report.latency_ms,
            "input_tokens": 0, "output_tokens": 0,
            "tool_call_count": report.tool_call_count,
            "peak_gpu_memory_mib": None, "model_calls": 0, "provider_calls": [],
            "explanation": []}


def _quality(rows: list[dict]) -> dict:
    by_method = {}
    for method in METHODS:
        subset = [row for row in rows if row["method"] == method]
        conventional = _metrics([{"truth": row["truth"], "prediction": row["prediction"],
            "latency_ms": row["latency_ms"], "tool_call_count": row["tool_call_count"],
            "input_tokens": row["input_tokens"], "output_tokens": row["output_tokens"],
            "estimated_api_cost_usd": 0.0,
            "invalid_report": row["status"] == "output_rejected",
            "unsupported_claim": row["status"] == "output_rejected",
            "error": row["status"] not in {"completed", "accepted"}} for row in subset])
        tp = fp = fn = policy_exact = truth_exact = missing_exact = 0
        cited = valid_cited = explained_required = required_total = 0
        complete_sections = 0
        for row in subset:
            report = row["report"]
            proposed = set(report["recommended_verification_tests"])
            truth_expected = set(VERIFY_BY_CAUSE[row["truth"]])
            policy = annotation_policy_from_dict(row["deterministic_report"])
            tp += len(proposed & truth_expected)
            fp += len(proposed - truth_expected)
            fn += len(truth_expected - proposed)
            truth_exact += proposed == truth_expected
            policy_exact += proposed == set(policy["verification_tests"])
            missing_exact += set(report["missing_information"]) == set(policy["missing_information"])
            catalog = {x["id"] for x in report["evidence_catalog"]}
            refs = [x for h in report["ranked_hypotheses"] for x in
                    h["supporting_evidence"] + h["contradictory_evidence"]]
            refs += [x for action in report["proposed_maintenance_actions"]
                     for x in action["evidence_refs"]]
            refs += [x["evidence_id"] for x in row["explanation"]]
            cited += len(refs)
            valid_cited += sum(x in catalog for x in refs)
            required = set(row["deterministic_report"]["ranked_hypotheses"][0]["supporting_evidence"])
            explained = {x["evidence_id"] for x in row["explanation"]}
            required_total += len(required)
            explained_required += len(required & explained)
            complete_sections += bool(report["incident_summary"] and report["ranked_hypotheses"]
                and report["qualitative_uncertainty"] and report["evidence_catalog"]
                and (not policy["verification_tests"] or report["recommended_verification_tests"])
                and (not policy["missing_information"] or report["missing_information"]))
        latencies = sorted(row["latency_ms"] for row in subset)
        conventional.update({"classification_coverage": 1-conventional["abstention_rate"],
            "recommendation_truth_precision": tp/(tp+fp) if tp+fp else None,
            "recommendation_truth_recall": tp/(tp+fn) if tp+fn else None,
            "recommendation_truth_exact_rate": truth_exact/len(subset),
            "recommendation_decision_policy_exact_rate": policy_exact/len(subset),
            "missing_information_policy_exact_rate": missing_exact/len(subset),
            "evidence_reference_validity": valid_cited/cited if cited else None,
            "explanation_required_evidence_coverage": explained_required/required_total
                if required_total else None,
            "report_section_completeness": complete_sections/len(subset),
            "annotation_acceptance_rate": sum(row["status"] in {"completed", "accepted"}
                                              for row in subset)/len(subset),
            "status_counts": dict(Counter(row["status"] for row in subset)),
            "override_attempts": sum(row.get("model_override_attempt", False) for row in subset),
            "model_calls": sum(row["model_calls"] for row in subset),
            "median_latency_ms": statistics.median(latencies),
            "p95_latency_ms": latencies[int(0.95*(len(latencies)-1))],
            "peak_gpu_memory_mib": max((row["peak_gpu_memory_mib"] or 0 for row in subset), default=0),
            "unsupported_annotation_count": sum(row["status"] not in {"completed", "accepted"}
                                                for row in subset)})
        by_method[method] = conventional
    return by_method


def annotation_policy_from_dict(report: dict) -> dict[str, tuple[str, ...]]:
    """Convert persisted report only for deterministic policy scoring."""
    from services.agent.investigate import InvestigationReport
    rebuilt = InvestigationReport(**report)
    return annotation_policy(rebuilt)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--split", choices=SPLITS, default="final")
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--max-cases", type=int)
    args = parser.parse_args()
    if args.split == "final" and args.max_cases is not None:
        parser.error("final split requires all 162 cases")
    if args.max_cases is not None and args.max_cases < 1:
        parser.error("max-cases must be positive")
    provider = from_environment()
    if not isinstance(provider, OllamaProvider) or provider.config.model != "qwen3:14b":
        raise RuntimeError("hybrid evaluation requires local qwen3:14b")
    root = Path(__file__).resolve().parents[2]
    sources = ["services/agent/hybrid.py", "services/agent/investigate.py",
               "services/agent/tools.py", "services/agent/providers.py",
               "services/agent/evaluate.py", "services/agent/evaluate_hybrid.py"]
    manifest = {"split": args.split, "seeds": list(SPLITS[args.split]),
        "magnitudes": list(MAGNITUDES), "frequencies": list(FREQUENCIES),
        "expected_cases": args.max_cases or 162,
        "model_metadata": _model_metadata(provider), "config": asdict(provider.config),
        "source_hashes": {name: _sha(root / name) for name in sources},
        "scoring": "frozen-hybrid-v1: truth-recommendation and decision-policy proxies"}
    output = args.output_dir
    output.mkdir(parents=True, exist_ok=True)
    manifest_path = output / "manifest.json"
    if manifest_path.exists():
        if not args.resume or json.loads(manifest_path.read_text()) != manifest:
            raise RuntimeError("resume manifest mismatch or output already exists")
    else:
        if args.resume:
            raise RuntimeError("no manifest to resume")
        manifest_path.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n")
    results_path, attempts_path = output / "results.jsonl", output / "attempts.jsonl"
    prior = _read(results_path)
    done = {(r["case_index"], r["method"]): r for r in prior}
    if len(done) != len(prior):
        raise RuntimeError("duplicate case-method record")
    cases = list(_cases(args.split))
    if args.max_cases:
        cases = cases[:args.max_cases]
    if len(cases) != manifest["expected_cases"]:
        raise RuntimeError("case count mismatch")
    for index, case_id, truth, snapshot in cases:
        for method in METHODS:
            key = (index, method)
            if key in done:
                continue
            attempt = str(uuid.uuid4())
            _append(attempts_path, {"event": "started", "attempt_id": attempt,
                                    "case_index": index, "method": method, "at": _now()})
            row = {"case_index": index, "case_id": case_id, "truth": truth,
                   "method": method, **_one(snapshot, method, provider)}
            _append(attempts_path, {"event": "finished", "attempt_id": attempt,
                                    "status": row["status"], "at": _now()})
            _append(results_path, row)
            done[key] = row
        if (index+1) % 10 == 0 or index+1 == len(cases):
            print(json.dumps({"completed_cases": index+1, "expected": len(cases)}), flush=True)
    summary = {"manifest": manifest, "results": _quality(list(done.values())),
               "case_method_records": len(done), "finished_at": _now()}
    (output / "summary.json").write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n")
    print(json.dumps({"status": "completed", "summary": str(output / "summary.json")}))


if __name__ == "__main__":
    main()
