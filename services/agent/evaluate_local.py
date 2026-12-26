"""Resumable local Qwen evaluation on the unchanged frozen Phase 4 corpus.

Each attempt is journaled before execution. Scoring joins hidden scenario
truth only after a method's operational decision has been recorded.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import statistics
import subprocess
import threading
import time
import uuid
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import URLError
from urllib.request import urlopen

from services.agent.evaluate import (FREQUENCIES, LABEL_MAP, MAGNITUDES,
    SOURCE_CAUSES, SPLITS, _metrics, _snapshot)
from services.agent.investigate import AgentRunError, deterministic, run_model
from services.agent.providers import (OllamaProvider, ProviderIncomplete,
    from_environment, http_transport)
from services.analysis.warehouse_fixture import make_case

METHODS = ("deterministic_rule", "fixed_summary_llm", "tool_calling_llm")
FROZEN_EVALUATOR_HASH = "36461ca82a4dc0579f4b2765b4001fb84b853afdb2e417d88260ea1b33bd6930"
FROZEN_SEEDS = (8101, 8207, 8309)


def _timestamp():
    return datetime.now(timezone.utc).isoformat()


def _sha(path: Path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _append(path: Path, data: dict):
    with path.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(data, sort_keys=True, default=str) + "\n")
        stream.flush()
        os.fsync(stream.fileno())


def _read_jsonl(path: Path):
    if not path.exists():
        return []
    lines = path.read_text(encoding="utf-8").splitlines()
    try:
        return [json.loads(line) for line in lines if line.strip()]
    except json.JSONDecodeError as exc:
        raise ValueError(f"corrupt journal {path}") from exc


def _gpu_used():
    try:
        raw = subprocess.check_output(["nvidia-smi", "--query-gpu=memory.used",
            "--format=csv,noheader,nounits"], timeout=3, text=True,
            stderr=subprocess.DEVNULL)
        return int(raw.strip().splitlines()[0])
    except (OSError, subprocess.SubprocessError, ValueError):
        return None


class GPUSampler:
    def __init__(self):
        self.peak_mib = _gpu_used()
        self.stop = threading.Event()
        self.thread = threading.Thread(target=self._run, daemon=True)

    def _run(self):
        while not self.stop.wait(0.5):
            sample = _gpu_used()
            if sample is not None:
                self.peak_mib = max(self.peak_mib or 0, sample)

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *_):
        self.stop.set()
        self.thread.join(timeout=3)


def _model_metadata(provider: OllamaProvider):
    with urlopen("http://127.0.0.1:11434/api/tags", timeout=10) as response:
        models = json.load(response)["models"]
    found = next((x for x in models if x["name"] == provider.config.model), None)
    if not found:
        raise RuntimeError("configured local model is unavailable")
    with urlopen("http://127.0.0.1:11434/api/version", timeout=10) as response:
        version = json.load(response)["version"]
    return {"ollama_version": version, "model": found["name"],
        "digest": found["digest"], "quantization": found["details"]["quantization_level"],
        "parameter_size": found["details"]["parameter_size"],
        "advertised_context_length": found["details"].get("context_length"),
        "model_size_bytes": found["size"]}


def _case_iterator(split: str):
    n = 0
    for seed_index, seed in enumerate(SPLITS[split]):
        onset = (2, 6, 10)[seed_index]
        for cause in SOURCE_CAUSES:
            for magnitude in MAGNITUDES:
                for frequency in FREQUENCIES:
                    case_id = f"heldout-{seed}-{n}"
                    operational = make_case(seed, 3, onset, magnitude, frequency, cause)
                    yield n, case_id, LABEL_MAP.get(cause, cause), _snapshot(case_id, operational)
                    n += 1


def _status(exc: Exception):
    if isinstance(exc, AgentRunError):
        if getattr(exc, "invalid_report", False):
            return "output_validation_failure"
        text = str(exc)
        return "tool_validation_failure" if "tool" in text else "budget_failure"
    if isinstance(exc, ProviderIncomplete):
        return "output_truncation"
    if isinstance(exc, (URLError, TimeoutError, OSError)):
        return "provider_or_infrastructure_failure"
    return "implementation_failure"


def _one(snapshot, method: str, provider: OllamaProvider | None):
    call_log = []
    if method == "deterministic_rule":
        started = time.perf_counter()
        try:
            result = deterministic(snapshot)
            report = asdict(result)
            return {"status": "completed", "prediction": report["ranked_hypotheses"][0]["cause_code"],
                "report": report, "latency_ms": (time.perf_counter()-started)*1000,
                "peak_gpu_memory_mib": None, "provider_calls": call_log}
        except Exception as exc:
            return {"status": _status(exc), "prediction": "insufficient_evidence",
                "error_type": type(exc).__name__, "error": str(exc)[:500],
                "latency_ms": (time.perf_counter()-started)*1000,
                "peak_gpu_memory_mib": None, "provider_calls": call_log}
    assert provider is not None
    def transport(url, headers, body, timeout):
        started = time.perf_counter()
        try:
            response = http_transport(url, headers, body, timeout)
        except Exception as exc:
            call_log.append({"status": "error", "error_type": type(exc).__name__,
                             "elapsed_ms": (time.perf_counter()-started)*1000})
            raise
        message = response.get("message", {})
        call_log.append({"status": "response", "elapsed_ms": (time.perf_counter()-started)*1000,
            "prompt_tokens": response.get("prompt_eval_count"),
            "output_tokens": response.get("eval_count"),
            "done_reason": response.get("done_reason"),
            "tool_calls": message.get("tool_calls") or [],
            "content": (message.get("content") or "")[:12000]})
        return response
    measured = OllamaProvider(provider.config, transport)
    started = time.perf_counter()
    with GPUSampler() as gpu:
        try:
            result = run_model(snapshot, measured,
                               tool_calling=method == "tool_calling_llm")
            report = asdict(result)
            return {"status": "completed", "prediction": report["ranked_hypotheses"][0]["cause_code"],
                "report": report, "latency_ms": (time.perf_counter()-started)*1000,
                "peak_gpu_memory_mib": gpu.peak_mib, "provider_calls": call_log}
        except Exception as exc:
            return {"status": _status(exc), "prediction": "insufficient_evidence",
                "error_type": type(exc).__name__, "error": str(exc)[:500],
                "input_tokens": getattr(exc, "input_tokens", 0),
                "output_tokens": getattr(exc, "output_tokens", 0),
                "tool_call_count": getattr(exc, "tool_call_count", 0),
                "tool_call_failures": getattr(exc, "tool_call_failures", 0),
                "validation_failures": getattr(exc, "validation_failures", 0),
                "unsupported_claim_attempts": getattr(exc, "unsupported_claim_attempts", 0),
                "latency_ms": (time.perf_counter()-started)*1000,
                "peak_gpu_memory_mib": gpu.peak_mib, "provider_calls": call_log}


def _score(records: list[dict], expected: int):
    output = {}
    for method in METHODS:
        subset = [r for r in records if r["method"] == method]
        if len(subset) != expected:
            output[method] = {"status": "partial", "completed_cases": len(subset),
                              "expected_cases": expected}
            continue
        old_rows = [{"truth": r["truth"], "prediction": r["prediction"],
            "latency_ms": r["latency_ms"],
            "tool_call_count": r.get("report", {}).get("tool_call_count", r.get("tool_call_count", 0)),
            "input_tokens": r.get("report", {}).get("input_tokens", r.get("input_tokens", 0)),
            "output_tokens": r.get("report", {}).get("output_tokens", r.get("output_tokens", 0)),
            "estimated_api_cost_usd": r.get("report", {}).get("estimated_api_cost_usd", 0.0),
            "invalid_report": r["status"] == "output_validation_failure",
            "unsupported_claim": bool(r.get("report", {}).get("unsupported_claim_attempts",
                                                   r.get("unsupported_claim_attempts", 0))),
            "error": r["status"] != "completed"} for r in subset]
        base = _metrics(old_rows)
        classified = [r for r in subset if r["prediction"] != "insufficient_evidence"
                      and r["status"] == "completed"]
        accepted = [r for r in subset if r["status"] == "completed"]
        cites = [x for r in accepted for h in r["report"]["ranked_hypotheses"]
                 for x in h["supporting_evidence"] + h["contradictory_evidence"]]
        catalogs = {r["case_id"]: {x["id"] for x in r["report"]["evidence_catalog"]}
                    for r in accepted}
        valid_cites = sum(x in catalogs[r["case_id"]] for r in accepted
                          for h in r["report"]["ranked_hypotheses"]
                          for x in h["supporting_evidence"] + h["contradictory_evidence"])
        latencies = sorted(r["latency_ms"] for r in subset)
        counts = {status: sum(r["status"] == status for r in subset)
                  for status in sorted({r["status"] for r in subset})}
        base.update({"classification_coverage": len(classified)/expected,
            "accuracy_given_classification":
                sum(r["truth"] == r["prediction"] for r in classified)/len(classified)
                if classified else None,
            "completion_rate": len(accepted)/expected,
            "failure_counts": counts,
            "evidence_citations": len(cites),
            "evidence_citation_validity": valid_cites/len(cites) if cites else None,
            "unsupported_claim_attempt_count": sum(r.get("report", {}).get(
                "unsupported_claim_attempts", r.get("unsupported_claim_attempts", 0)) for r in subset),
            "tool_call_failure_count": sum(r.get("report", {}).get(
                "tool_call_failures", r.get("tool_call_failures", 0)) for r in subset),
            "mean_model_selected_tool_calls": statistics.mean(r.get("report", {}).get(
                "model_selected_tool_calls", 0) for r in subset),
            "median_latency_ms": statistics.median(latencies),
            "p95_latency_ms": latencies[int(0.95*(len(latencies)-1))],
            "peak_gpu_memory_mib": max((r["peak_gpu_memory_mib"] or 0 for r in subset), default=0),
            "model_reasoning_errors_on_completed": sum(r["status"] == "completed" and
                r["truth"] != r["prediction"] for r in subset)})
        output[method] = base
    return output


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--split", choices=SPLITS, default="final")
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--retry-failed", action="store_true")
    parser.add_argument("--max-cases", type=int, default=None,
                        help="development pilot only; final requires all cases")
    args = parser.parse_args()
    if args.split == "final" and args.max_cases is not None:
        parser.error("final evaluation must include all 162 cases")
    if args.max_cases is not None and args.max_cases < 1:
        parser.error("max-cases must be positive")
    source = Path(__file__).with_name("evaluate.py")
    if args.split == "final" and (SPLITS["final"] != FROZEN_SEEDS or
                                  _sha(source) != FROZEN_EVALUATOR_HASH):
        raise RuntimeError("frozen dataset or scoring source changed")
    provider = from_environment()
    if not isinstance(provider, OllamaProvider) or provider.config.model != "qwen3:14b":
        raise RuntimeError("this evaluation requires local qwen3:14b through Ollama")
    metadata = _model_metadata(provider)
    project = Path(__file__).resolve().parents[2]
    manifest = {"split": args.split, "seeds": list(SPLITS[args.split]),
        "model_metadata": metadata, "config": asdict(provider.config),
        "source_hashes": {name: _sha(project / "services" / "agent" / name)
                          for name in ("providers.py", "investigate.py", "tools.py",
                                       "evaluate.py", "evaluate_local.py")},
        "scoring": "frozen-phase4-v2-plus-additive-coverage-reliability-metrics",
        "expected_cases": 162 if args.max_cases is None else args.max_cases}
    directory = args.output_dir
    directory.mkdir(parents=True, exist_ok=True)
    manifest_path = directory / "manifest.json"
    if manifest_path.exists():
        if not args.resume:
            raise RuntimeError("output exists; pass --resume or use a fresh directory")
        if json.loads(manifest_path.read_text()) != manifest:
            raise RuntimeError("resume manifest does not match model, data, or code")
    else:
        if args.resume:
            raise RuntimeError("resume requires an existing manifest")
        manifest_path.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n")
    results_path, attempts_path = directory / "results.jsonl", directory / "attempts.jsonl"
    prior = _read_jsonl(results_path)
    # A retry appends a new result. The journal retains both attempts; the
    # latest result is the active one for scoring and subsequent resumes.
    done = {(r["case_index"], r["method"]): r for r in prior}
    cases = list(_case_iterator(args.split))
    if args.max_cases is not None:
        cases = cases[:args.max_cases]
    if len(cases) != manifest["expected_cases"]:
        raise RuntimeError("case count changed")
    # Reproduce and verify A before spending GPU time on B or C.
    for index, case_id, truth, snapshot in cases:
        key = (index, "deterministic_rule")
        if key not in done:
            attempt_id = str(uuid.uuid4())
            _append(attempts_path, {"event": "started", "attempt_id": attempt_id,
                                   "case_index": index, "method": key[1], "at": _timestamp()})
            result = {"case_index": index, "case_id": case_id, "truth": truth,
                      "method": key[1], **_one(snapshot, key[1], None)}
            _append(attempts_path, {"event": "finished", "attempt_id": attempt_id,
                                   "status": result["status"], "at": _timestamp()})
            _append(results_path, result)
            done[key] = result
    if args.split == "final":
        actual = _score([done[(i, "deterministic_rule")] for i in range(162)], 162)["deterministic_rule"]
        frozen = json.loads((project / "data" / "phase4" / "final_baseline.json").read_text())[
            "methods"]["deterministic_rule"]
        if actual["confusion"] != frozen["confusion"]:
            raise RuntimeError("deterministic baseline no longer matches frozen final result")
    for index, case_id, truth, snapshot in cases:
        for method in METHODS[1:]:
            key = (index, method)
            if key in done and not (args.retry_failed and done[key]["status"] != "completed"):
                continue
            attempt_id = str(uuid.uuid4())
            _append(attempts_path, {"event": "started", "attempt_id": attempt_id,
                "case_index": index, "method": method, "at": _timestamp()})
            result = {"case_index": index, "case_id": case_id, "truth": truth,
                      "method": method, **_one(snapshot, method, provider)}
            _append(attempts_path, {"event": "finished", "attempt_id": attempt_id,
                "status": result["status"], "at": _timestamp(),
                "error_type": result.get("error_type")})
            if key in done:
                _append(directory / "superseded_results.jsonl", done[key])
            _append(results_path, result)
            done[key] = result
        if (index+1) % 5 == 0 or index+1 == len(cases):
            print(json.dumps({"completed_cases": index+1, "expected_cases": len(cases),
                              "at": _timestamp()}), flush=True)
    final_rows = list(done.values())
    summary = {"manifest": manifest, "results": _score(final_rows, len(cases)),
               "journal_records": len(_read_jsonl(results_path)),
               "finished_at": _timestamp()}
    (directory / "summary.json").write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n")
    print(json.dumps({"status": "completed", "summary": str(directory / "summary.json")}))


if __name__ == "__main__":
    main()
