# OpticLens architecture

## Release architecture map

```mermaid
flowchart LR
  subgraph Sources[Source and transport]
    A[Aster CSV] --> E[Vendor adapters]
    B[Prism JSON] --> E
    R[Certified reference JSON] --> E
    E --> I[Factory/vendor alias registry]
    I --> O[(SQLite outbox)]
    O --> K[Kafka raw topic]
  end
  subgraph Analysis[Validation and evidence]
    K --> S[Spark validation and normalization]
    S --> L[(ClickHouse append-only attempt ledger)]
    S --> Q[Explicit quarantine]
    L --> C[Versioned canonical and conflict views]
    C --> T[SPC, EWMA/CUSUM, Gauge R&R, agreement, capability]
    C --> N[Bounded anomaly scanner]
  end
  subgraph Operations[Transactional investigation]
    P[(PostgreSQL registry, calibration, jobs, audit)] --> API[FastAPI]
    T --> API
    N --> P
    P --> W[Leased background worker]
    W --> D[Deterministic attribution]
    W --> M[Optional local Ollama annotation]
    D --> P
    M --> P
    API --> UI[React dashboard]
    UI --> H[Human maintenance approval]
    H --> API
  end
  X[Restricted synthetic ground truth] -. evaluation scorer only .-> Y[Saved evaluation decisions]
```

**Identity vocabulary:** A *physical measurement* is one scalar reading keyed by canonical instrument, boot/session and sample sequence. *Material content* includes the measured value/unit, device time, ownership, product and source context; a change under the same physical ID is a conflict. A *delivery attempt* is one Kafka/warehouse arrival, retained even on replay or invalidity. A *canonical measurement* is the single admitted reading when all attempts for its ID have one material tuple and one valid decision. A *conflicting measurement* is excluded from analytical denominators but remains in the ledger. Collection and transport times stay available for lineage and latency without defining material equality. *Synthetic ground truth* is a separate, restricted evaluation record; operational analytics, the API and the agent do not consume it.

The experimental Phase 3 `investigate_v2` method is not the operational attribution path. The current worker invokes `ToolGateway` and deterministic rules over validated warehouse/PostgreSQL evidence. The optional model can annotate that conclusion with cited evidence, missing information and suggested checks; it cannot revise the cause or approve maintenance. See [Phase 3 acceptance](PHASE3_ACCEPTANCE.md), [operational evaluation](PHASE7_REMEDIATION.md) and [Phase 7C verification](PHASE7C_VERIFICATION.md).

## Accepted Phase 7B remediation

The owner authorized remediation from audit commit `5ad2df9`. The owner accepted these changes on 2026-12-26 for the synthetic local-first scope. The authoritative operational cause is `services.agent.investigate.deterministic` using evidence from `ToolGateway` and the parameterized PostgreSQL/ClickHouse `load_snapshot` path, invoked by the durable `services.api.jobs` worker. `services.analysis.improved.investigate_v2` is a separately evaluated Phase 3 method and is not called by the worker. Older Phase 3 and Phase 4 accuracy results do not measure this exact operational path. The fresh Phase 7B job/warehouse evaluation and its limitations are in `PHASE7_REMEDIATION.md`.

The stream quarantines malformed offsets individually, leaving sink failures replayable. The worker retries database outages with bounded backoff and lease fencing, and a local supervisor restarts an unexpectedly exited worker. The dashboard returns HTTP 503 when ClickHouse cannot be reached, times out or is overloaded, while a query that ClickHouse rejects on the instrument endpoints remains HTTP 500 as an application error. The overview still returns HTTP 200 with its ingestion section marked `unavailable`. Its ingestion summary uses a 15-second, per-process cache and a bounded default time window. Newly ingested canonical cohorts can create **inconclusive** anomaly reports through the periodic worker scan using the existing Individuals control chart. The scanner persists per-instrument/metric state and report creation atomically, but a new report remains a review prompt, not authoritative root-cause attribution. **If more than 500 candidate cohorts exist, the entire scan aborts and none are screened; it is not a partial scan.** The existing demo dataset has 4,622 candidate cohorts, so it exceeds this limit and every scan of it would abort. Each scan records its outcome (`completed`, `completed_with_skips`, `aborted` or `failed`), and the overview shows the latest one, so an aborted or partly skipped scan cannot be mistaken for one that found no anomalies. The LLM can annotate deterministic conclusions but cannot override them through operational API methods. Maintenance still requires a human role and a distinct operator identity.

PostgreSQL migrations 007–010 add metric-aware failed calibration episodes, anomaly scan state, open maintenance-task uniqueness, and migration-ledger repair. The migration scripts apply all files in order. Existing signed calibration events and frozen evaluation artifacts are unchanged. The Phase 7B scanner currently has an 11.1% clean-case report rate on a fresh synthetic cohort; it is not validated for real manufacturing or automatic maintenance. The 1,000-offset Spark configuration remains the deployed default. The accepted Phase 4 local-model architecture and optional hosted adapters remain intact.

## Accepted Phase 5B quality extensions — synthetic MVP

The accepted Phase 5 source snapshot and SHA-256 manifest are the regression baseline. Phase 5B leaves Phase 3 and Phase 4 decision code and evaluation artifacts intact. The edge SQLite identity registry maps exact `(factory, source vendor, source station ID)` aliases to a registered canonical physical instrument ID. It stores the original source identifier and audited registration/conflict/resolution decisions. Unknown or ambiguous aliases quarantine; a matching spelling by itself never merges instruments. The raw V1 contract still ingests, while raw V2 carries nullable optional metadata and bounded source provenance. The stream normalizer validates the declared version before writing attempts; the original payload and quarantine reason survive incompatible changes.

PostgreSQL owns engineering specification limits, instrument residual tolerances and a daily calibration alert ledger. ClickHouse retains canonical measurements and the additive recipe-aware analytical view `canonical_analysis_v2`. The FastAPI routes compose these inputs and call deterministic `services/analysis` functions; they do not implement separate statistical formulas. The existing PostgreSQL background worker runs the alert scan under a transaction advisory lock. Unique alert fingerprints, a run ledger and retry on partial source unavailability prevent duplicate alerts and allow restart recovery. This scan never changes maintenance approval state.

The owner accepted Cp/Cpk, exact station identity normalization, missing metadata handling, schema validation, scheduled calibration alerts and dashboard reconciliation for the synthetic MVP. The reference forecast remains **experimental and read-only**. It uses chronological rolling-origin validation and returns an abstention for inadequate history, irregular cadence, abrupt change or an already measured tolerance breach. It does not classify confirmed drift, initiate maintenance or feed the deterministic scheduler. The frozen evaluation missed 14 of 27 eligible future tolerance crossings and abstained on 56 of 120 cases; preserve these limits. The retrospective change-point estimator remains an unsuccessful experimental diagnostic, excluded from operational decisions after a 30% synthetic clean false-alert rate. The dashboard shows data completeness, quarantine and schema incidents from canonical/attempt data, and marks unavailable measurements unavailable. Phase 5B does not add another service or data store. No further statistical or model tuning is authorized by this acceptance.

Feature development for the synthetic MVP is complete. The accepted Phase 5 source archive, its SHA-256 manifest, prior evaluation artifacts, Phase 5B development diagnostic and frozen final evaluation are preserved. The owner subsequently authorized Phase 6 benchmarks; the four previously skipped isolated Compose migration checks passed during its supplemental Phase 5B validation gate. Performance and reliability results are documented in `PHASE6_REPORT.md` for owner review. Phase 6 has not been accepted, and the investigation worker outage remains a Phase 7 independent review finding without an implemented fix.

## Scope and design position

OptiTrace is an independent, local-first engineering project. Its initial target is **1 million synthetic measurements from 80 instruments in 3 factories**; 10 million is a stretch evaluation target, not a performance claim. The platform must preserve offline measurements, distinguish measurement-system faults from product faults using independent evidence, and leave an auditable investigation trail. It is not an official Meta project.

The stack is a target architecture, not a reason to add services prematurely. A single Docker Compose deployment under WSL2 is the development boundary. No paid cloud service, GPU, or LLM is required to ingest data or compute anomaly reports. The RTX 5070 Ti may support an optional local model, but model availability must not affect deterministic results.

```text
simulator -> edge collector / SQLite outbox -> Kafka raw topic
                                            -> Spark Structured Streaming
                                            -> ClickHouse attempt ledger
                                             -> canonical analytical queries
PostgreSQL: instrument registry, calibration, maintenance, investigations, audit
FastAPI: validation, orchestration, query/API boundary
statistical engine: deterministic evidence and anomaly reports
LLM adapter: optional tool-using investigation drafts
React/TypeScript: engineering dashboard
```

## Service boundaries

| Component | Owns | Does not own |
| --- | --- | --- |
| Simulator | Seeded factory/instrument/product timelines, truth labels in a separate evaluation artifact, configurable faults | Production analytics or data repair |
| Edge collector | Device protocol adapter, identity validation, durable local append/outbox, Kafka publish and acknowledgement | Statistical decisions or global metadata changes |
| Kafka | Durable transport and per-instrument order within a partition | Permanent system of record |
| Spark job | Versioned parse, schema/range validation, unit normalization, microbatch checkpointing, writing attempts | Maintenance decisions or LLM calls |
| ClickHouse | Append-only validated/invalid attempt ledger and canonical analytical reads | Instrument metadata and workflow writes |
| PostgreSQL | Registry, calibration standards and events, investigation state, maintenance state, audit trail | Raw measurement warehouse |
| Statistical engine | Frozen-baseline calculations, control charts, peer/reference comparisons, deterministic reports | Final product disposition or automatic instrument shutdown |
| FastAPI | Auth boundary, contract validation, pagination, evidence orchestration, workflow transactions | Recomputing statistics in route handlers |
| Investigation agent | Read-only tool calls, evidence-linked hypotheses, suggested next checks | Direct SQL, maintenance writes, authoritative anomaly scores |
| Web app | Readable trends, quality status, evidence, acknowledgement/task workflow | Statistical calculations |

The analytical and agent packages can run in the FastAPI process at first. Separate workers become justified only by measured queueing or deployment needs. PostgreSQL and ClickHouse remain separate because their workloads and consistency needs differ; a cross-database transaction is never assumed.

## Intended repository structure

```text
AGENTS.md, CLAUDE.md
docs/{ARCHITECTURE,CONTRACTS,IMPLEMENTATION,EVALUATION}.md
contracts/                 # versioned JSON Schemas and generated type fixtures
services/edge/             # collector, SQLite migration, Kafka publisher
services/stream/           # Spark streaming job and normalization rules
services/api/              # FastAPI, persistence adapters, statistical engine
services/simulator/        # seeded scenario generator and truth export
web/                       # React and TypeScript dashboard
infra/                     # Compose, Kafka/ClickHouse/Postgres init, config
tests/{unit,contract,integration,fault,evaluation}/
.github/workflows/
```

Phase 1 created the local `compose.yaml`, migrations, raw-event schema, simulator, configs, and tests. Phase 2 added `services/edge`, `services/stream`, the Spark Compose profile, derived event contracts, and fault tests. Phases 3–5 implemented and accepted deterministic statistics, bounded agent investigation, and the operational API/dashboard for the synthetic MVP. Phase 5B adds the quality and forecast extensions below. The implemented edge and stream currently import shared simulator identity/metric constants; extracting a standalone contracts package is a later compatibility task, since changing the namespace or metric table would alter identity/validation.

## End-to-end data and identity

Each device sample carries `instrument_id`, a device-persisted `boot_id` UUID, and a monotonic `sample_seq` within that boot. The collector computes `measurement_id = UUIDv5(namespace, instrument_id + ":" + boot_id + ":" + sample_seq)` and a SHA-256 hash of its persisted raw event bytes. Reconnects and retries reuse the same identity and bytes. If a real device cannot supply a durable boot/session identity and sequence, its adapter must establish an equivalent persisted counter **before** accepting a sample; otherwise it quarantines the sample. The simulator follows the same rule.

The collector commits the raw event to SQLite before acknowledging the device. A background publisher sends it to Kafka and marks it acknowledged in SQLite only after broker acknowledgement. A crash after broker acknowledgement can republish; downstream logic handles this. A device cannot be promised zero loss before its adapter's durable handoff. The edge has bounded storage, backpressure, and an explicit disk-full error. The collector may delete acknowledged rows only after a configured safety interval and Kafka retention/warehouse health checks; disk capacity must be sized for the longest expected outage plus margin.

Kafka key is `instrument_id`, preserving per-instrument order within a partition. There is no global factory order and late arrivals are normal. Initial raw topic partition count is 24, subject to benchmark and disk sizing; a change in partition count can change a key's destination, so consumers must not derive correctness from uninterrupted Kafka ordering across repartitioning. Use event time for measurement windows and collector/ingest time for lateness and recovery visibility. An event beyond the normal lateness horizon is retained and backfilled, not silently discarded.

Spark reads Kafka offsets from a persistent checkpoint and writes **attempts** to ClickHouse. A microbatch can replay after a crash or sink timeout. ClickHouse `MergeTree` stores those attempts; the current canonical query groups globally by `measurement_id`, requires one exact validated material-content tuple and one valid decision, and counts the physical reading once. The older v1 view used `payload_hash` and `normalized_hash` equality and remains available for interpreting historical results. A changed collector timestamp alone is delivery metadata under the current rule. Materially conflicting identities are exposed and excluded from statistics. ClickHouse background merges are not a correctness mechanism. Raw Kafka retention and checkpoint durability bound ordinary replay coverage. Archived raw-event backfill beyond retention is not implemented.

Spark writes malformed and semantically invalid events to the same attempt ledger with an explicit failure code and original bytes (base64 encoded). A derived invalid Kafka event is written after the ledger. Validation is deterministic for a given contract version. Transient sink failure stops/retries the microbatch; it does not convert a good sample to invalid. The Phase 2 CLI exposes SQLite queue counts; automated lag, queue-age, invalid-rate, and conflict alerts remain future work. See [Phase 2 ingestion](INGESTION.md) for implemented failure semantics and limits.

## Source-of-truth and time rules

- Raw event identity and source values are immutable. V1 rejects corrections (`supersedes_measurement_id` must be null). A later correction contract must use a new event, retain prior evidence and an audit link, and define approved-chain selection before statistical queries can use it.
- `device_time` is UTC if the device has a trustworthy clock. `collector_time` and `kafka_ingest_time` are separate UTC timestamps. A clock offset outside policy is flagged; do not silently replace event time. Statistics can use a reviewed fallback time basis, recorded in the report.
- Measurements are scalar values in a declared metric/unit. Multiple metrics from one device cycle are separate identified samples sharing a `cycle_id`.
- Product and lot identifiers are pseudonymous synthetic identifiers in this project. No assumption is made that a product has been measured by more than one independent instrument.
- Warehouse reads are eventually consistent with Kafka/edge. API responses report `data_through` and freshness. Workflow writes in PostgreSQL use transactions and optimistic versions.

## Security and deployment boundary

Compose binds service ports to localhost where possible, uses environment-injected secrets, persistent named volumes, and health checks. Development authentication can be a local admin token initially, but the API must have a single authorization seam with read, investigate, and maintain roles before multiuser use. The browser never receives database or LLM credentials. SQL is parameterized and analytical tools are allowlisted with bounded time windows and result sizes. Raw source payloads must be treated as untrusted text, including in LLM prompts. The agent never executes text embedded in measurements or changes maintenance state.

## Principal risks and simplifications

| Risk | Design response |
| --- | --- |
| ClickHouse does not enforce unique measurement IDs | Append attempts; canonical grouping and conflict exclusion; test replay and collision behavior. Exact grouping costs CPU and must be benchmarked at 10 million. |
| Kafka/Spark/ClickHouse cannot share a transaction | Accept at-least-once delivery, make queries idempotent, expose lag, and test crash boundaries. |
| Offline queue can outgrow disk or Kafka retention | Bound queue, backpressure, size outage budget, archive raw data before claiming long-term replay. |
| Device clocks and late data can distort windows | Preserve three clocks, flag skew, rerun affected windows, version reports. |
| Product mix can imitate instrument drift | Use stable reference artefacts and matched peers; require independent evidence for attribution. |
| Small samples, repeated testing, and changing baselines create false alarms | Frozen baseline, minimum counts, BH correction, uncertainty estimates, explicit inconclusive result. |
| Two databases and Spark add operational burden | Keep service count small, avoid extra orchestration/feature stores, measure whether Spark is justified after initial milestone. |
| LLM can invent causes or act on prompt injection | Read-only typed tools, cited evidence IDs, output schema validation, human approval for workflow actions. |
| Hardware resources may constrain WSL2 Docker | Make resource budgets explicit and evaluate at 1 million before attempting 10 million. |

No actual throughput, correctness rate, or deployment status is asserted here.

## Phase 3 reference measurement extension

The simulator can now emit reference readings in a separate operational file
with stable per-instrument reference boot/sequence identities. Metadata holds
synthetic certificate nominal, uncertainty and validity interval; hidden
fault labels remain under restricted truth. The edge has an explicit
`certified_reference_json_v1` adapter using the existing SQLite outbox and raw
Kafka topic. Spark validates reference context and writes to the existing
ClickHouse attempt ledger. PostgreSQL's existing `reference_artefacts` table
and ClickHouse's existing `reference_id` columns cover the required storage;
no new DDL migration or parallel reference pipeline was needed. The
statistical engine excludes expired certificates during analysis. Automated
metadata import into PostgreSQL and warehouse-based cohort orchestration
remain separate acceptance work. See [PHASE3_REMEDIATION.md](PHASE3_REMEDIATION.md).

The Phase 3 deterministic statistical package and final synthetic warehouse
acceptance review are implemented. Phase 4 adds a PostgreSQL-backed FastAPI
investigation and maintenance workflow, validated read-only evidence tools,
provider-neutral model adapters and a local Qwen3 14B evaluation through
Ollama. The broader API and web dashboard remain outside this Phase 4 MVP;
see [PHASE3_ACCEPTANCE.md](PHASE3_ACCEPTANCE.md) and
[PHASE4_REPORT.md](PHASE4_REPORT.md).

The owner-specified Phase 4 agent and calibration MVP is described in
[PHASE4_REPORT.md](PHASE4_REPORT.md). OptiTrace is local-first: Ollama on
loopback with Qwen3 14B is the default synthetic-MVP provider, with optional
OpenAI-compatible and Anthropic adapters. Statistical calculations stay in
deterministic analysis tools; provider adapters exchange bounded model
messages and proposed cause/action codes. Human maintenance approval remains
in the PostgreSQL workflow. Model availability cannot change deterministic
analysis or silently authorize a maintenance action. The local evaluation
manifest and frozen dataset rules are in
[PHASE4_LOCAL_FREEZE.md](PHASE4_LOCAL_FREEZE.md).

Phase 4 remediation adds a constrained hybrid report mode. The deterministic
statistical engine remains the attribution authority; the LLM annotates
validated evidence, missing information and proposed verification work. The
API persists an explicit fallback status if a model report fails validation.
PostgreSQL migration 004 adds hybrid method codes without changing existing
rows or measurement events. The fresh held-out protocol and negative
model-value finding are in [PHASE4_HYBRID_FREEZE.md](PHASE4_HYBRID_FREEZE.md)
and [PHASE4_REMEDIATION.md](PHASE4_REMEDIATION.md). The old generic
deterministic report is less tailored than a simple deterministic policy
report; no independent LLM accuracy or recommendation advantage is claimed.

## Accepted Phase 4 synthetic-MVP architecture

The owner accepted Phase 4 for the **synthetic MVP** after the hybrid
remediation review. Deterministic statistical analysis owns numerical
calculations, root-cause attribution and `insufficient_evidence` outcomes.
The LLM is a bounded, evidence-scoped investigation and explanation
assistant. It may help assemble cited reports and suggest verification work,
but it cannot silently override the deterministic conclusion. Invalid
annotations are recorded and produce an explicitly labeled deterministic
fallback. Human approval remains mandatory before any maintenance action.

Local Ollama inference is the default. OpenAI-compatible and Anthropic
providers remain optional adapters; acceptance does not authorize paid API
usage. Neither the original standalone model evaluation nor the hybrid study
demonstrated an independent LLM accuracy or recommendation gain. The initial
AI-improvement hypothesis failed on the original 162-case comparison and
remains an engineering finding, not a result to conceal. The hybrid's
reporting gain was measured against an older generic deterministic report;
the [post-final exploratory policy diagnostic](PHASE4_EXPLORATORY_POLICY.md)
suggests a simple deterministic policy could match that gain. That diagnostic
is separate from the [frozen final evaluation](PHASE4_HYBRID_FREEZE.md) and
has no independent validation claim. All earlier and remediation artifacts
remain preserved.

Phase 4 acceptance is limited to the local synthetic MVP and does not
establish real factory accuracy or deployment readiness. The owner subsequently
specified and accepted Phases 5 and 5B for the synthetic MVP. Forecasting
remains experimental and the change-point experiment is not operational.

## Phase 5 operational dashboard

The local-first dashboard adds a FastAPI read API and a React/TypeScript frontend over the existing PostgreSQL operational database and ClickHouse canonical warehouse. Statistical views call the existing Phase 3 analysis modules; investigation jobs call the existing Phase 4 deterministic/hybrid services. The browser never connects directly to a database or Ollama. It calls fixed, validated API routes. PostgreSQL owns a durable job queue and attempt ledger; a separate worker claims jobs with row locks and leases. The API remains responsive while local inference runs. No Redis, Celery or new numerical engine was added. See `PHASE5_REPORT.md` for recovery, limits and setup.

## Accepted Phase 7B.2 material identity and bounded operations

Operational ClickHouse readers use the additive `material_attempts_v2`, `canonical_analysis_v3`, `canonical_measurements_v2` and `measurement_conflicts_v2` views. The exact validated material tuple distinguishes changes to physical reading content from collector timestamps and delivery attempts. The original hashes, raw ledger and v1 views remain intact for historical interpretation. Global grouping by measurement ID precedes factory/time filtering. See [identity design](PHASE7B2_IDENTITY_DESIGN.md) and [verification report](PHASE7B2_REPORT.md).

The durable investigation worker has lease fencing, bounded retry and supervisory restart. Isolated active PostgreSQL outages and result-persistence interruptions recovered with one persisted run in the tested cases; computation may repeat after lease loss. The automatic anomaly scanner remains a bounded, approximately five-minute review trigger, not a coverage guarantee or root-cause authority. The dashboard labels it accordingly. Analytics endpoints with unsupported cohort sizes return bounded or insufficient-scope results rather than truncated numbers. The owner accepted the Phase 7B/7B.2 changes on 2026-12-26 within these limits.
