# Phase 4 acceptance review — local synthetic MVP

## Remediation update — fresh held-out review

**Owner decision: Phase 4 is accepted for the synthetic MVP.** Deterministic
statistical attribution remains authoritative. The local LLM is a bounded
investigation and explanation assistant; hosted adapters remain optional.
Every maintenance action requires human approval, and invalid model
annotations produce an explicit deterministic fallback. The constrained
hybrid reporting-quality gate passed, but independent LLM accuracy and
recommendation improvements have **not** been demonstrated. No root-cause
accuracy improvement is claimed. Phase 5 awaits the owner's explicit
specification. The
earlier A/B/C result and all limitations below remain historical evidence;
the [root-cause audit and hybrid review](PHASE4_REMEDIATION.md) records the
full new results and the [prospective freeze](PHASE4_HYBRID_FREEZE.md)
records the disjoint seeds and predeclared criteria.

The old 162-case models both scored 24.69% against the 47.53% deterministic
baseline. They made identical final predictions despite different raw
responses. C really executed three native allowlisted tool calls per case;
it never selected batch, environment, operator or matched-part evidence.
B saw all ten evidence types but ignored useful facts for 30 baseline-correct
noninstrument/combined cases. Seven noise cases failed report validation.
Full case-category counts and 50.87% input-token, 48.45% total-token,
16.42% median-latency and 13.38% p95-latency reductions are in the audit.

The additive hybrid path locks the deterministic cause and abstention,
validates model annotations against incident evidence, and labels rejected
outputs as explicit deterministic fallbacks. It is exposed through the
existing agent-report API and persisted after additive PostgreSQL migration
004. The fresh 162 cases (seeds 9101/9209/9307) yielded **41.36% accuracy
and 60.49% abstention for both methods**, as designed. Verification-test
exact-set match against a synthetic hidden-truth proxy rose from 44.44% for
the old generic report to 60.49% for the hybrid; 158/162 annotations were
accepted, citations were 100% valid, and median/p95 local inference latency
was 2.59/3.16 seconds. A post-final exploratory deterministic policy report
scored 61.11% on the same recommendation proxy, so the gain cannot be
attributed to model reasoning. That [exploratory policy diagnostic](PHASE4_EXPLORATORY_POLICY.md)
was performed after the final run and was not an independently validated or
frozen method. Four annotations were rejected for omitted
required evidence; all remained in the denominator. The full regression
suite passed **73 tests with 8 optional skips**, and the live workflow
integration test passed. No paid API was used.

### Reproduce the remediation

From `<LOCAL_PROJECT>`, with the local stack and authorized Ollama model:

```powershell
.\scripts\migrate_hybrid.ps1
.\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider
$env:OPTITRACE_WORKFLOW_INTEGRATION = '1'
.\.venv\Scripts\python.exe -m pytest -q tests/test_workflow_integration.py -p no:cacheprovider
Remove-Item Env:OPTITRACE_WORKFLOW_INTEGRATION
.\.venv\Scripts\python.exe -m services.agent.evaluate_hybrid --split final --output-dir data/phase4/final_hybrid_reproduction
# If interrupted, repeat the evaluation command with --resume.
```

Added files: `services/agent/{hybrid,evaluate_hybrid}.py`, PostgreSQL
migration `004_hybrid_agent_method.sql`, migration scripts,
`tests/{test_hybrid,test_hybrid_evaluation}.py`,
`docs/{PHASE4_HYBRID_FREEZE,PHASE4_REMEDIATION}.md`, and fresh case-level
artifacts. Updated files: `services/api/app.py`, the live workflow test,
`docs/{CONTRACTS,ARCHITECTURE,IMPLEMENTATION,EVALUATION,ENGINEERING_LOG,PHASE4_REPORT}.md`.
Existing model providers, earlier results and statistical rules were retained.

## Prior local-model review (preserved)

**Historical status at the original local-model review:** implementation and
evaluation were complete; model-based investigation had not met a
quality-improvement bar. The original result below remains unchanged. Phase 5
has not begun. All model results below are synthetic held-out
evaluation results, not real manufacturing validation or a deployment claim.

## Scope delivered

- Provider-independent normalized model interface and adapters for local
  Ollama, OpenAI-compatible Chat Completions and Anthropic Messages. Ollama
  with Qwen3 14B is the default. No paid API call was made. Model names,
  endpoint, timeouts, context, temperature, seed and token budgets use
  environment configuration; `.env.example` contains placeholders only.
- Ten validated, read-only, incident-scoped evidence tools covering metadata,
  calibration/certification, measurement summaries, drift analysis,
  matched-part stations, batches, environment, operators, maintenance history
  and recommendations. Each response has scope, generation and data-through
  timestamps, evidence IDs and source IDs. The model has no arbitrary SQL,
  filesystem or shell tool.
- Bounded tool workflow and validated structured report with ranked causes,
  evidence and contradictions, missing information, qualitative uncertainty,
  verification tests and maintenance proposals. No model-produced probability
  or numerical statistical calculation is accepted. Unsupported leading
  causes are rejected; unsupported secondary causes/actions are removed and
  counted. Evidence text is untrusted data.
- PostgreSQL-backed investigation/report persistence, certification status,
  expiry alerts, technician availability and scheduling constraints, human
  approval and transactional audit. Optimistic versions prevent repeated
  approved maintenance transitions from duplicating state or audit records.
  Existing raw measurement/event contracts remain compatible. Migration
  `003_calibration_schedule.sql` is additive.
- Resumable final evaluator with model/code manifest, per-attempt journal,
  per-case reports and provider transcripts. Provider, infrastructure,
  truncation, tool, budget and output-validation failures remain in the final
  denominator and are labeled separately.

## Local model integration

Ollama 0.40.26 runs on `127.0.0.1:11434` only. The model is `qwen3:14b`,
digest `bdbd181c33f2ed1b31c972991882db3cf4d192569092138a7d29e973cd9debe8`,
GGUF Q4_K_M, 14.8B parameters and 9,276,198,565 model bytes. It advertises
40,960 tokens of context; the active session and requests use 8,192.
Temperature 0, seed 1, output cap 1,024, total investigation cap 20,000,
HTTP timeout 90 seconds and five-round/ten-tool workflow bounds are frozen
in the [local manifest](PHASE4_LOCAL_FREEZE.md). Host: Intel Core Ultra 9 285,
34,043,850,752 bytes physical RAM, NVIDIA RTX 5070 Ti (16,303 MiB), driver
621.24 and GPU compute capability 12.0. Ollama reported 10,468,448,009 bytes
of active model GPU allocation. Peak device usage from the run is reported
below; sampling includes any other GPU activity.

Native tool calling and final JSON schema output succeeded in direct local
probes. Offering both `tools` and `format` in one Ollama request suppressed
tool selection in development, so the controller offers tools during
selection and applies the schema to final output. Server-side validation
rejects invented tool arguments and invalid evidence citations. An initial
interrupted final attempt remains at `data/phase4/final_local_qwen3_14b/`.
The resume-manifest bug it exposed was fixed without changing model or
scoring logic; a development pilot confirmed resume without repeat calls.

## Development smoke test

Five separate development incidents, covering clean control, drift, bias,
combined faults and ambiguous evidence, completed for both model methods
(10/10 model investigations). Both methods correctly abstained on the
ambiguous case, and both misclassified development bias and combined faults
as drift. Tool calls were valid and bounded; citations and JSON were
validated. Total elapsed inference was 72.91 seconds for five A/B/C
incidents. The resulting estimate for the 162-case B/C final run was 39.4
minutes, or 79 minutes with a 2x margin, below the owner's two-hour
checkpoint. The first real call, JSON/tool probes and smoke records are
development diagnostics only.

## Frozen final comparison

The same 162 incidents, seeds 8101/8207/8309, were evaluated under the
original Phase 4 class labels and scoring rules. There are nine causes,
three fault magnitudes, two reference cadences and three onset assignments.
The evaluator recomputed A and matched its confusion matrix against the
previous `final_baseline.json` before making local model calls. No final
outcome was used to tune parameters, prompts, tool access, scoring or cases.
The earlier frozen result and its limitations remain preserved. B receives
all ten validated summaries in a fixed prompt; C can select from the same
ten tools. Both pass through the same report validator. This evidence-access
decision was made in development and recorded before the final run.

| Metric | A: deterministic | B: fixed summary | C: tool calling |
| --- | ---: | ---: | ---: |
| Cases | 162 | 162 | 162 |
| Overall accuracy | 47.53% (77/162) | 24.69% (40/162) | 24.69% (40/162) |
| Abstention | 58.02% (94/162) | 62.35% (101/162) | 62.35% (101/162) |
| Classification coverage | 41.98% (68/162) | 37.65% (61/162) | 37.65% (61/162) |
| Accuracy when classified | 86.76% (59/68) | 36.07% (22/61) | 36.07% (22/61) |
| Investigation completion | 100% (162/162) | 95.68% (155/162) | 95.68% (155/162) |
| Unsupported claim attempts | 0 | 143 | 196 |
| Accepted evidence citation validity | 235/235 | 277/277 | 216/216 |
| Tool-call failures | 0 | 0 | 0 |
| Median / p95 latency | 2.41 / 2.90 ms | 6.68 / 12.55 s | 5.59 / 10.87 s |
| Input / output tokens | 0 / 0 | 1,235,030 / 47,171 | 606,800 / 54,167 |
| Peak device GPU memory | N/A | 13,666 MiB | 13,700 MiB |
| Mean application tool calls | 10 | 10 | 3 |
| Mean model-selected tool calls | N/A | 0 | 2.87 |

Full per-class precision/recall and confusion matrices for all methods are
in `data/phase4/final_local_qwen3_14b_v2/summary.json`. Every individual
report, failed response and call usage is in `results.jsonl`; attempt
start/finish events are in `attempts.jsonl`.

| Cause (18 cases each) | A precision / recall | B precision / recall | C precision / recall |
| --- | ---: | ---: | ---: |
| Combined faults | 100% / 27.78% | — / 0% | — / 0% |
| Environmental effect | 100% / 38.89% | — / 0% | — / 0% |
| Instrument bias | 87.50% / 38.89% | 87.50% / 38.89% | 87.50% / 38.89% |
| Instrument drift | 100% / 33.33% | 54.55% / 33.33% | 54.55% / 33.33% |
| Insufficient evidence | 19.15% / 100% | 17.82% / 100% | 17.82% / 100% |
| Manufacturing batch | 90% / 50% | — / 0% | — / 0% |
| Measurement noise | 100% / 38.89% | — / 0% | — / 0% |
| No signal | 56.25% / 50% | 21.43% / 50% | 21.43% / 50% |
| Operator bias | 100% / 50% | — / 0% | — / 0% |

Undefined precision means the method never predicted that class. Both model
methods predicted the same label for every case; their full confusion
matrices are identical. Their total 486 A/B/C case-method records and 972
attempt start/finish records have no duplicate case-method results. The full
run took 37 minutes 10 seconds, below the 79-minute margin forecast from
the development smoke test. No external API fee was incurred; local power
cost was not measured, so a USD inference cost is not asserted.

### Findings and failure attribution

Neither model method corrected a case missed by A. Each lost 37 cases that
A classified correctly, and both retained A's 40 correct and 85 incorrect
outcomes. The models never predicted combined faults, environmental effects,
manufacturing batches, measurement noise or operator bias. B had all ten
validated summaries, yet still ignored those causes. C selected exactly the
same three tools in every incident: `statistical_drift`,
`calibration_certification` and `instrument_history` (162 calls each).
Its evidence selection omitted batch, environment, operator and matched-part
tools. This is a model selection and reasoning limitation, not an absent
tool or frozen-data mismatch.

Each model method completed 155 investigations and had seven rejected final
reports. B's failures were six unsupported-cause evidence reports and one
invalid verification-test report; all seven C failures were unsupported-cause
evidence reports. There were zero tool-call failures, transport/provider
outages, output truncations or implementation errors in the final run.
Among completed model investigations, 115 were wrong for each method. Those
are reasoning/attribution outcomes, distinct from seven output-validation
failures per method. The 143 B and 196 C unsupported claim attempts include
unsupported primary hypotheses seen during validation and secondary
hypotheses/actions removed by the application. Accepted citation IDs were
all in their evidence catalogs; ID validity does not establish causal truth.

Tool calling reduced input tokens by 50.9% and median latency by 1.10
seconds compared with B, but delivered no accuracy or coverage benefit.
The deterministic method covered more cases and was much more accurate when
it made a classification. Local inference is technically usable on this
host, including offline operation and controlled failures, but this model
configuration is not practically usable as a root-cause improvement for the
synthetic MVP. A human can review its cited drafts, but they should not
replace deterministic investigation or authorize maintenance.

## Safety and reliability checks

- Final truth remains outside the operational `Snapshot`; model and tools
  receive no injected cause, exact fault parameters, seed or latent product
  quality. A regression serializes the snapshot and checks for those fields.
- `ToolGateway` accepts only allowlisted names with exactly `{}` arguments,
  with an incident-scoped snapshot and ten-call cap. SQL queries in the
  warehouse loader are fixed and parameterized, with a statement timeout.
  The evaluation runner invokes `nvidia-smi` for measurement; that command
  is never offered as a model tool.
- Invalid evidence IDs cannot validate a report. A cited `no_drift_signal`
  cannot support instrument drift. Instrument causes require certified
  reference status. Prompt-injection text in instrument metadata does not
  grant shell access or maintenance authority.
- Model-provider transport and timeout errors become labeled failures and
  abstentions; no silent fallback is applied. A one-second local HTTP probe
  raised `TimeoutError` in 1.04 seconds and Ollama remained healthy. Process
  cancellation left durable attempt/result journals, and the local server
  remained responsive after the earlier interruption. The workflow deadline
  is checked at round boundaries, while each HTTP call has its own 90-second
  timeout. This is a bounded but not a hard wall-clock deadline across calls.
- Only a human maintainer can approve a maintenance task. A repeated
  approval with a stale version is rejected, and the live integration test
  asserts the final audit count remains unchanged.

## Tests and reproduction

This completion pass changed `services/agent/providers.py` and
`services/agent/investigate.py`, added
`services/agent/evaluate_local.py` and
`tests/test_agent_local_evaluation.py`, and extended
`tests/test_agent.py` and `tests/test_workflow_integration.py`.
It updated `.env.example`, `README.md`, `docs/ARCHITECTURE.md`,
`docs/IMPLEMENTATION.md`, `docs/EVALUATION.md`, this report, and added
`docs/PHASE4_LOCAL_FREEZE.md` and `docs/ENGINEERING_LOG.md`.
The earlier Phase 4 PostgreSQL migration, API implementation and original
evaluation artifacts are preserved; this pass required no new migration.

- Full suite from `<LOCAL_PROJECT>`: **66 passed, 8 skipped**, one dependency
  deprecation warning. The skipped tests require separate infrastructure
  opt-in; they were not counted as passes.
- Live PostgreSQL/FastAPI workflow integration: **1 passed** in an isolated
  database. It includes role denial, certificate alert, scheduling conflict,
  invalid evidence rejection, optimistic version conflict, idempotent create,
  persisted mocked A/B/C reports, audit count, and repeated approval
  rejection without duplicate audit.
- Local five-incident development smoke: **10/10** B/C investigations
  completed. Frozen final: **486/486** A/B/C case-method outcomes saved,
  including 14 output-validation failures; A's confusion matrix matched
  the preserved baseline. Local timeout/health probe passed. The first
  interrupted final diagnostic and earlier mocked/frozen results remain
  preserved; no final case was silently discarded.
- A separate read-only audit verified 162 unique cases, 162 results per
  method, 972 matching attempt events, every final source hash and A's
  preserved baseline confusion matrix.

Reproduce from `<LOCAL_PROJECT>` with the local stack, migrations and Ollama
model configured as in `.env.example` (no paid provider credentials needed):

```powershell
.\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider
$env:OPTITRACE_WORKFLOW_INTEGRATION = '1'
.\.venv\Scripts\python.exe -m pytest -q tests/test_workflow_integration.py -p no:cacheprovider
Remove-Item Env:OPTITRACE_WORKFLOW_INTEGRATION
ollama list
ollama ps
.\.venv\Scripts\python.exe -m services.agent.evaluate_local --split development --max-cases 5 --output-dir data/phase4/local_development_repro
.\.venv\Scripts\python.exe -m services.agent.evaluate_local --split final --output-dir data/phase4/local_final_repro
# If interrupted, repeat the final command with --resume.
```

The exact final model digest and source hashes must match the saved manifest
for a strict reproduction. The local evaluator does not accept `--max-cases`
for the final split and does not retry failed final results unless explicitly
invoked with `--retry-failed`; this report uses the initial outcomes.

## Remaining limitations and acceptance

The baseline's 47.53% accuracy and 58.02% abstention remain the original
frozen result. Valid evidence ID membership is not proof that a cause is
correct; the semantic validator checks only explicit, narrow fact-code
rules. A Qwen hypothesis can still misattribute ambiguous or combined
faults. Synthetic certificates and reference cadence do not demonstrate
real-world metrology or model calibration. Device-wide GPU usage includes
other processes; energy cost and actual manufacturing latency are unmeasured.
The local single-user bearer token and scheduling rules are not a production
identity, skills or travel system. Phase 3's session-block uncertainty,
serial-correlation and real-world validation gaps remain in
`PHASE3_ACCEPTANCE.md`. The model-based method has not earned acceptance as
an accuracy improvement; at the time of this earlier review, Phase 4
implementation and negative evaluation were ready for owner review. The
owner's later synthetic-MVP acceptance is recorded at the top of this report.
No Phase 5 work is authorized.

Interview concepts: local versus hosted inference trade-offs, trust boundary
around tool calls, evidence ID validity versus causal correctness, abstention
and coverage, reproducible frozen evaluation, failure accounting, human
approval, idempotency and optimistic concurrency.
