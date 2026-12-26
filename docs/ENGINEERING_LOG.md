# Engineering log

## Phase authorization incident and safeguard

An earlier implementation began Phase 4 based on roadmap wording and a
conditional Phase 3 acceptance statement before the owner supplied the full
Phase 4 specification. That was premature. The owner subsequently provided
the complete Phase 4 scope and explicitly authorized its implementation.
`AGENTS.md` now requires the owner's explicit phase scope or authorization;
roadmap and acceptance tables are never permission to begin a future phase.
That request authorized completion of Phase 4 and explicitly forbade
beginning Phase 5. Owner acceptance was still pending when this entry was
written; the later decision is recorded below.

## Local-first model decision

The owner chose local inference as the default for the synthetic MVP because
factory data confidentiality, offline operation and predictable costs matter.
Ollama at loopback with Qwen3 14B is authorized. OpenAI-compatible and
Anthropic adapters remain optional and were not called with paid credentials.
The Ollama endpoint validator permits only loopback or
`host.docker.internal:11434/api/chat`; public addresses are rejected.

## Development integration findings

- The available Qwen3 14B GGUF model is Q4_K_M, digest
  `bdbd181c33f2ed1b31c972991882db3cf4d192569092138a7d29e973cd9debe8`.
  Native tool calling and strict JSON output each worked in direct probes.
  Combining `tools` and Ollama `format` schema in one request suppressed a
  tool call in a development probe. The adapter now offers tools during
  selection rounds and requests schema-constrained JSON only for final
  output. The server reported GPU model allocation; device memory was sampled
  during development and final runs.
- Qwen sometimes fabricated scoped tool parameters even though the tool
  schema required `{}`. The controller checks every call server-side and
  returns a bounded validation error to the model. It never accepts a
  model-supplied factory, instrument, SQL query, path or command.
- Qwen initially treated `no_drift_signal` as drift evidence in a clean
  development case. The report validator now checks cited fact codes against
  proposed causes, including certified-reference corroboration for instrument
  causes. Rejected leading hypotheses can be corrected once; unsupported
  secondary hypotheses and maintenance proposals are removed and counted.
  The application explicitly marks any certificate ID that it adds to a
  model citation, so model citation validity is not overstated.
- The fixed-summary method receives all ten precomputed validated tool
  summaries. The tool-calling method can choose from the same ten tools.
  Both use the same report schema and validator. The fixed summary receives
  more evidence by default; the tool method may save tokens by selecting
  fewer tools. This is an inherent coverage versus context trade-off.
- Five development incidents completed for both methods in 72.91 seconds.
  The estimated 162-case runtime was 39.4 minutes, or 79 minutes with a 2x
  margin, below the owner's two-hour checkpoint. Predictions were inspected
  only on development cases. Some bias and combined-fault cases were
  misclassified as drift, so tool calling was not presumed superior.
- A pilot resume exposed a JSON tuple/list manifest comparison bug. The
  initial partial final attempt was interrupted and retained as diagnostic.
  The evaluator was corrected, then a new development pilot verified that
  `--resume` did not duplicate completed case-method records. The final run
  uses a fresh output directory and source hash.

## Trust and evaluation boundaries

Statistical tools calculate numerical results deterministically. The model
receives operational snapshots without injected cause labels, exact fault
parameters or latent product quality. Tool results are scoped, timestamped
data; prompt text cannot grant a tool, expand scope or approve maintenance.
Accepted reports contain only validated cause/action/check codes, evidence
references and an application-written incident summary. Maintenance changes
require a human role and audited idempotent API transaction. Final truth
remains in the evaluator and is used only after decisions are recorded.

The existing Phase 4 final seeds and statistical scoring are frozen.
`PHASE4_LOCAL_FREEZE.md` and each run manifest record model and code hashes.
Failures are retained as case records and count as abstentions. A valid
evidence ID proves catalog membership, not causation. These synthetic
incidents do not establish real factory accuracy, calibration validity or
deployment readiness.

## Final local model finding

The frozen 162-case run finished in 37 minutes 10 seconds with 486/486
case-method results. The prior A baseline reproduced exactly at 77/162
(47.53%) accuracy and 94/162 (58.02%) abstention. B and C each scored
40/162 (24.69%) accuracy and 101/162 (62.35%) abstention. They predicted
identical labels on every case and lost 37 correct baseline cases without
gaining any. C selected only drift, certification and instrument-history
tools in all 162 cases, omitting batch, environment, operator and matched-part
evidence. B received all ten evidence summaries yet also never predicted
those fault classes. The regression therefore cannot be explained solely by
tool availability. It is a model evidence-use and attribution failure in
this frozen setup. Tool calling halved input-token use and lowered latency,
but delivered no accuracy gain.

Each model method had seven output-validation failures and 115 completed
but incorrect investigations. There were no final provider outages, tool-call
failures or output truncations. Accepted citation IDs were valid, but many
unsupported hypotheses or actions were rejected or pruned before acceptance.
An actual one-second Ollama HTTP probe raised `TimeoutError` in 1.04 seconds,
after which the server health endpoint remained responsive. The workflow's
90-second deadline is checked between model calls rather than enforced as a
single hard deadline; individual requests have a 90-second HTTP timeout.
This boundary is documented rather than disguised as a strict cancellation
guarantee. The implementation is ready for owner review, but the local model
method should not be claimed as a root-cause accuracy improvement or advance
the project to Phase 5.

## Phase 4 hybrid remediation and acceptance distinction

The owner requested a case-level diagnosis before a hybrid design. The old
Qwen methods lost 37 cases that the deterministic baseline got right:
7 noise cases were rejected by semantic evidence validation, while 9 batch,
7 environmental, 9 operator and 5 combined cases were misclassified. The
tool agent executed its requested calls but selected only the same three
reference/metadata tools in all 162 cases. The fixed-summary model had the
other evidence and still ignored it. Raw responses differed, so matching
final predictions were not a silent fallback.

The new hybrid makes deterministic attribution immutable and limits the LLM
to evidence annotations, missing-information claims, verification tests and
human-review maintenance proposals. A rejected annotation is explicitly
labeled and retains the deterministic report. This preserves abstention and
the previous provider-neutral interface. The first development draft
suggested irrelevant checks and falsely claimed certificates were missing;
server-side policy bounds and clearer prompts were added using development
cases only. Four of 162 fresh final model outputs still omitted required
citations and fell back. These failures were counted.

The hybrid freeze was recorded before using new seeds 9101/9209/9307.
Deterministic and hybrid classification both scored 67/162 (41.36%) with
98/162 abstentions. The hybrid improved the old generic report's
truth-proxy verification-test exact-set rate from 72/162 to 98/162, while
preserving 100% valid evidence IDs. The predeclared synthetic reporting gate
passed, and software safety/integrity tests passed. This is **system-level**
reporting improvement, not demonstrated LLM reasoning gain: the prompt
supplied the deterministic permitted-test set, the application wrote the
factual explanation templates, and a post-final exploratory deterministic
policy-only report reached 99/162 exact matches without inference. The LLM
adds latency, token use and 4/162 rejected annotations. Software
implementation can pass its gate while experimental model value remains
unproven. Neither result authorized Phase 5. Owner review was still pending
when this finding was recorded; the subsequent acceptance is below.

## Owner acceptance and failed AI-improvement hypothesis

The owner explicitly accepted Phase 4 for the **synthetic MVP**. This is an
acceptance of the local-first architecture, bounded investigation workflow,
validated fallback, human-controlled maintenance and honest evaluation
record. It is not acceptance of an independent LLM accuracy or
recommendation improvement, a production deployment, or real-world
metrological performance. No Phase 5 implementation is authorized until the
owner provides its specification.

The original AI-improvement hypothesis failed as a genuine engineering
result: both Qwen3 14B approaches scored 40/162 (24.69%) root-cause accuracy
against 77/162 (47.53%) for deterministic attribution. Native tool calls
worked, yet the tool agent repeatedly chose only three evidence types; the
fixed-summary model had all ten and still ignored decisive noninstrument
signals. The hybrid prevented an accuracy regression by locking the
deterministic cause, but matching that cause is an architectural guarantee,
not an LLM accuracy improvement. Four invalid annotations on the fresh
holdout required explicit fallback.

The hybrid improved a synthetic verification-test proxy over the older
generic report, but the prompt supplied the deterministic permitted-test
sets and the application generated explanation sentences from evidence IDs.
The [separate exploratory policy diagnostic](PHASE4_EXPLORATORY_POLICY.md)
was computed **after** the frozen final evaluation; it reached 99/162 exact
matches versus 98/162 for the hybrid on that inspected set. It was neither
frozen nor independently validated. Its role is to test whether the reported
system gain can reasonably be attributed to the LLM. Current evidence does
not support that attribution. Preserve this negative finding, the original
A/B/C artifacts, the fresh hybrid artifacts and the exploratory caveat in
future reports. Do not tune the model against either inspected final set.

## Phase 5 dashboard integration

The owner explicitly authorized Phase 5 after accepting Phase 4; that is the scope of this work. The earlier premature phase implementation incident and its authorization safeguard remain recorded above. Phase 6 is not authorized by the roadmap or this report.

The existing PostgreSQL schema had the operational records required by the UI but the local database did not yet contain them. An idempotent seed from **operational** Phase 3 warehouse decisions supplies a synthetic demonstration without importing hidden labels. The warehouse uses factory codes while PostgreSQL uses UUIDs, so Phase 4 evidence retrieval needed an explicit UUID-to-code lookup and UTC timestamp serialization correction. This compatibility change was regression tested; the prior Phase 4 results were not recomputed or replaced.

Investigations can take local inference time, so the API enqueues them in PostgreSQL and a separate worker executes them with row locking, leases, a retry ledger and atomic report/audit commits. The existing database was sufficient; adding Redis/Celery would have created another operating dependency without a demonstrated need. Approval remains the Phase 4 server-controlled human action. The UI shows unavailable pipeline counters honestly, and no Phase 5 display of model explanations is evidence of independent model accuracy gain.

Final Phase 5 checks: full Python regression 81 passed and 9 opt-in skips; selected live Phase 3, Phase 4 and Phase 5/API checks 11 passed; frontend type check, lint, component test and production build passed; Playwright browser workflow 1 passed. Six implemented views were captured from the running local application. The opted-out destructive Phase 2 restart and Kafka/Spark reference ingestion checks were not run against the active demo stack. These results support synthetic MVP software review, not production certification.

## Phase 5 owner acceptance and preservation

The owner accepted Phase 5 for the synthetic MVP based on the reported implementation and validation. Phase 5B has no authorized specification yet. This acceptance is a software milestone, not validation of real factory measurements, independent LLM improvement or production security. No statistical or AI algorithm was changed during the acceptance record update.

The default Python suite skipped nine opt-in infrastructure tests. Three (Phase 3 warehouse, Phase 4 workflow and Phase 5 dashboard) were run separately and passed within the 11-check live validation. Four isolated migration/Compose tests were deferred because their setup tears down test volumes and requires free host ports; the Phase 2 fault-recovery test intentionally disrupts the stack; the reference ingestion test needs Kafka/Spark/ClickHouse. `PHASE5_REPORT.md` names each and states when to run it. A source-only archive and SHA-256 manifest preserve the accepted implementation, screenshots and hashes of existing Phase 3/4 evaluation artifacts without copying secrets or hidden truth.
