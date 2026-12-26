# OptiTrace contributor instructions

OptiTrace is an independent engineering project for optical manufacturing measurement infrastructure. It is inspired by public engineering challenges and must never be described as an official Meta project, a deployed production system, or a system with real users unless that becomes true and is documented.

## Source of truth

Read `docs/ARCHITECTURE.md`, `docs/CONTRACTS.md`, `docs/IMPLEMENTATION.md`, and `docs/EVALUATION.md` before implementing behavior. Keep these documents consistent when changing a contract. `CLAUDE.md` points here; it does not define a separate policy.

## Engineering rules

- Preserve the original measurement, its identity, device time, collector time, schema version, and provenance. Never silently repair a value or fill in a missing reading.
- Treat delivery from SQLite through Kafka and Spark to ClickHouse as at least once. Make analytical results invariant to duplicate attempts and detect conflicting payloads for the same measurement identity.
- Keep instrument health, product quality, and insufficient evidence as distinct outcomes. A statistical flag is evidence for investigation, not proof of a cause.
- Require calibration or reference evidence before attributing production shifts to an instrument. Do not use a suspected instrument's own production readings as sole confirmation of its health.
- Keep statistical decisions deterministic, versioned, and reproducible. Record windows, cohort, thresholds, code/config versions, and evidence IDs.
- Keep the LLM outside the data plane and authorization boundary. It may call allowlisted, read-only analytical tools and draft recommendations; deterministic code owns calculations and state transitions.
- Use typed contracts, migrations, and focused tests for correctness and failure recovery. Prefer the simplest component that meets a demonstrated requirement.
- Do not claim measured throughput, accuracy, latency, or fault tolerance without an executable evaluation and saved results.

## Implementation rules

- Implement one development phase at a time. Do not proceed to the next phase without the project owner's approval.
- A roadmap entry, implementation plan, or acceptance table is not authorization
  to begin a future phase. Start a phase only after the project owner explicitly
  supplies its scope or explicitly authorizes implementing that phase. Conditional
  authorization applies only when its stated condition has been verified. Do not
  infer authorization from completion of the previous phase alone.
- If the owner supplies a later phase specification, it supersedes roadmap
  shorthand. Review work already started against that specification and do not
  call the phase complete until its requested deliverables and tests are met.
- Read `docs/ARCHITECTURE.md` and `docs/CONTRACTS.md` before modifying code.
- Do not silently change public interfaces. Document compatibility and migration impact.
- Document architectural decisions and the alternatives considered.
- Avoid unnecessary abstractions and dependencies. Prefer readable, typed, maintainable code.
- Use structured logging and explicit error handling.
- Never hardcode credentials or API keys. Do not commit generated datasets or secrets.

## Testing rules

- Every meaningful feature requires automated tests covering normal behavior, boundary cases, and failure cases.
- Do not weaken existing tests to make an implementation pass, or mock away the behavior being evaluated.
- Use integration tests for infrastructure guarantees.
- Report the tests actually executed and their results. Explicitly report tests that could not be executed.

## Data integrity

- Use stable event identifiers and assume at-least-once delivery. Implement idempotent processing.
- Preserve original event timestamps. Handle duplicate and late-arriving events.
- Never silently discard invalid measurements.
- Do not claim exactly-once delivery without proving it.

## Statistical integrity

- Document assumptions behind statistical methods and separate product variation from measurement-system variation.
- Keep synthetic ground-truth labels inaccessible to the investigation agent.
- Separate development and held-out evaluation scenarios. Prevent temporal and label leakage.
- Report uncertainty and limitations. Do not interpret correlation as proof of causation.

## AI agent rules

- Use deterministic tools for statistical calculations and validate every tool argument.
- Phase 4 is accepted for the local synthetic MVP. Deterministic statistical
  attribution is authoritative, including `insufficient_evidence`; the LLM is
  a bounded investigation and explanation assistant and cannot override it.
- Reject invalid model annotations with an explicitly labeled deterministic
  fallback. Never describe a fallback as a successful model investigation.
- Local inference is the default; hosted providers are optional. No paid API
  use is authorized by the Phase 4 acceptance decision.
- Independent LLM accuracy and recommendation gains have not been shown.
  Preserve the unfavorable original A/B/C result, the fresh hybrid result,
  and the separate post-final exploratory policy diagnostic without treating
  that diagnostic as a frozen or independently validated evaluation.
- Require evidence references for factual conclusions and allow insufficient-evidence outcomes.
- Bound tool calls, execution time, and token consumption.
- Require human approval for every maintenance action; model proposals confer
  no execution or approval authority.
- Do not give the LLM arbitrary SQL or shell execution access.

The owner accepted Phases 5 and 5B for the synthetic MVP. Feature development
for this synthetic MVP is complete. Accepted Phase 5B capabilities are Cp/Cpk,
station identity normalization, missing-metadata handling, schema validation,
scheduled calibration alerts and dashboard-to-source reconciliation.
Forecasting remains experimental and read-only; it must not automatically
trigger maintenance. Preserve its missed crossings, abstentions and frozen
evaluation. Preserve the unsuccessful change-point experiment and keep it out
of operational decision-making. Do not perform additional statistical or
model tuning under this acceptance. Preserve the accepted Phase 5 source
snapshot, its SHA-256 manifest and all previously accepted evaluation files.
The owner accepted Phase 6 within the synthetic local-stack benchmarking
scope, with the reported limitations and unresolved findings. Phase 6B is
accepted with the genuine Phase 5 source archive as the initial Git commit
and the current accepted Phase 5B/6 source as the second import commit.
The four isolated Compose migration checks passed during the supplemental
Phase 5B benchmark gate. The owner accepted the Phase 7A independent audit in
`docs/PHASE7_REVIEW.md`. The owner accepted Phases 7B, 7B.2 and 7C, including
the final corrections, on 2026-12-26 for a synthetic, local-first portfolio
project. The decisions, limits and claims not to make are in
`docs/PHASE7C_VERIFICATION.md`. Preserve both audit commits and every frozen
evaluation and benchmark result, including unfavorable ones.

## Benchmarking rules

- Never fabricate benchmark results. Use reproducible seeded workloads.
- Record hardware, configuration, and dataset sizes. Compare against meaningful baselines.
- Report failures and negative results.
- Clearly distinguish synthetic experiments from real-world manufacturing validation.

## Repository layout

The intended layout is described in `docs/ARCHITECTURE.md`. Phase 1 authorized
the local stack, migrations, contracts, simulator, and tests. Phase 2
authorized edge collection and streaming ingestion; see `docs/INGESTION.md`.
Phase 3 deterministic analytics and Phase 4 investigation/calibration work
have been accepted for the synthetic MVP. The owner explicitly authorized
Phase 5 dashboard implementation and accepted it for the synthetic MVP.
Phase 5B was explicitly authorized and accepted for the synthetic MVP.
Phase 6 and Phase 6B are owner-accepted for the synthetic local-stack
scope. The Phase 7A audit and Phases 7B, 7B.2 and 7C are owner-accepted.
Application development is frozen unless a confirmed release-blocking defect is
found. A roadmap does not authorize a phase; do not create a remote, push or
publish without explicit owner authorization.

Phase 8 release preparation was explicitly authorized on the accepted
`ad114519dab02f651b603e069b298a2f761e8c3a` milestone. The owner separately
approved the narrow matched-part self-comparison correction and accepted its
final validation. Phase 8B published the separately sanitized, MIT-licensed
OpticLens repository. The public v1.0.0 tag records that release; both hosted
CI jobs passed in GitHub Actions run 52005666025. The private history and
original backup remain separate. Future public commits must use the owner's
verified GitHub noreply email and preserve the publication privacy gates in
`docs/PHASE8_REPORT.md`. Do not begin Phase 9 without explicit authorization.

## Change discipline

Contract changes must identify migration and compatibility impact. Do not commit secrets, model credentials, factory data, generated benchmark results, or large synthetic datasets. Use synthetic fixtures for tests. Keep Windows/WSL2 paths and persistent Docker volumes explicit in run instructions.

## Phase completion report

After every implementation phase, report:

1. What was implemented.
2. Important engineering decisions and alternatives.
3. Files created or modified.
4. Tests executed and their results, including tests that could not be executed.
5. Remaining limitations.
6. Exact commands for reproducing the implementation.
7. Concepts the project owner should understand for interviews.

Stop after this report and wait for approval before starting the next phase.

## Git milestone policy

- Each authorized implementation phase ends with a reviewable Git diff.
- Do not commit a phase until the project owner accepts it. After acceptance,
  create a local commit that represents that accepted milestone.
- Keep unrelated changes out of phase commits and preserve benchmark and
  evaluation evidence, with hashes and reproduction instructions for excluded
  large artifacts.
- Never automatically push to a remote repository. Never publish private files
  or secrets. Never rewrite accepted Git history without owner approval.
- The Phase 5 and current Phase 5B/6 commits are post-development source
  imports, not claims that earlier phase commits existed. Phase 6 acceptance
  is limited to the documented synthetic local-stack benchmarks.

## Canonical checkout after Phase 6B

Work on the Git checkout in `$env:USERPROFILE\Documents\Codex\OpticLens`
for Phase 7 review and any subsequently authorized implementation. The
original `<LOCAL_PROJECT>` is a preserved backup and local artifact source. Do not
edit it as a second source tree. Consult `docs/CANONICAL_WORKSPACE.md` before
starting work; never infer Phase 7A authorization from this repository setup.
