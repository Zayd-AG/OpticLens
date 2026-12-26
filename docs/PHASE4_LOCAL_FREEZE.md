# Phase 4 local model evaluation manifest

The original Phase 4 evaluation freeze (`PHASE4_FREEZE.md`) remains the
scoring and dataset authority. This document records the local inference
configuration. The machine-written `data/phase4/final_local_qwen3_14b_v2/manifest.json`
was created at 2026-12-25 07:16:34 UTC before the restarted final run scored
model cases. Its hashes and settings are checked on resume.

The frozen final set remains seeds 8101, 8207 and 8309: 162 incidents over
nine causes, three magnitudes, two reference frequencies and three onset
assignments. `evaluate.py` SHA-256 remains
`36461ca82a4dc0579f4b2765b4001fb84b853afdb2e417d88260ea1b33bd6930`.
The evaluator recomputes deterministic method A for all cases and checks its
confusion matrix against the preserved `final_baseline.json` before making
any model calls. All three methods receive the same operational snapshot.
Case truth is joined only for scoring after decisions are recorded.

The earlier freeze described a three-summary fixed prompt. Before local
model evaluation, development work expanded B's fixed summary to all ten
validated evidence tools so B and C had access to the same evidence types.
B receives every summary by default; C can choose among those ten tools.
This changes model evidence presentation, not the 162-case corpus,
deterministic statistical rules, class labels or scoring criteria. It was
frozen in the source hashes below before this final run.

Local inference uses Ollama 0.40.26 at loopback `127.0.0.1:11434`, model
`qwen3:14b`, digest
`bdbd181c33f2ed1b31c972991882db3cf4d192569092138a7d29e973cd9debe8`,
14.8B parameters, GGUF Q4_K_M, 9,276,198,565 model bytes. Ollama advertises
40,960 context tokens; the active process and requests use 8,192. Settings:
temperature 0, seed 1, maximum output 1,024 tokens per call, total workflow
budget 20,000 tokens, HTTP timeout 90 seconds, workflow deadline 90 seconds,
five rounds and ten validated tool calls. The host GPU is an NVIDIA GeForce
RTX 5070 Ti with 16,303 MiB reported total memory, driver 621.24. Ollama
reported 10,468,448,009 bytes of active model GPU allocation in the
development smoke test. The host CPU is an Intel Core Ultra 9 285 with 24
logical processors and 34,043,850,752 physical memory bytes (about 31.7 GiB).
The run samples device memory every 0.5 seconds.
No paid provider is used; hosted adapters remain available but unconfigured.

Model and controller were developed on nonfinal scenarios. Five development
incidents completed in 72.91 seconds for both model methods, estimating
39.4 minutes for 162 incidents (79 minutes with a 2x margin), below the
owner's two-hour authorization checkpoint. The development records are
preserved in the Codex work directory. A first final execution was stopped
after a development resume check exposed tuple/list mismatch in manifest
comparison. Its attempt journal and 188 completed case-method records remain
in `data/phase4/final_local_qwen3_14b/` as a diagnostic. The only evaluator
change before the restarted final run converts manifest seeds to JSON lists.
A one-case development pilot then completed and resumed with three records,
without repeated inference. No final predictions were used to change model
prompts, thresholds, scoring rules or the dataset.

Final run source hashes are in the machine-written manifest. Notably:
`evaluate_local.py` SHA-256 is
`33d3b196de8ae99edbc486c84933c6e92baf06531f4ce8611e51f25d8cd2572b`;
`investigate.py` is
`6f88d8000fa7d48cebaad1d462a32e023f467560ce3465f79a5cb8ec227d31db`;
`providers.py` is
`c65469b7ae6636a585e8a656e7fb8697614e6f8bf8c9d6d9e7c95fa3956b798c`;
and `tools.py` retains the original
`7dec9dc57552650be3ceb8b79f8fa43a67fadae0662fcd5e1677f1ffe40d8dab`.

Model failures count as abstentions in the existing accuracy and confusion
rules, and remain individually labeled by provider, output validation,
budget, tool validation or implementation status. No case is silently
discarded. `attempts.jsonl` records starts and finishes; `results.jsonl`
retains each completed result and its model responses. Resume skips completed
case-method pairs; explicit failed-case retries retain superseded results.
