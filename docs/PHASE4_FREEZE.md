# Phase 4 synthetic evaluation freeze

**Current final freeze: v2 below, seeds 8101/8207/8309.** The original
freeze and its seed set are retained as an inspected diagnostic record.

This file was written before evaluating the fresh final seeds. Development
seeds 6101, 6209 and 6307 were inspected while designing the evidence tools;
their results are diagnostic only. Final seeds are **7103, 7207, 7309**.

The final corpus is 3 seeds × 9 causes × 3 magnitudes (0.12, 0.25, 0.45) ×
2 reference cadences (every 1 or 4 sessions) = **162 incidents**. Seed order
sets drift onset to 2, 6 and 10 sessions. The nine causes include combined
faults, clean controls and deliberately ambiguous insufficient-evidence cases.
All approaches receive the same operational `Snapshot`; truth labels are
available only to the scorer after each decision.

Frozen deterministic rules: at least 20 baseline and 8 current certified
reference readings; EWMA lambda 0.2 and width 3; trend span at least 0.1 and
slope/SE over 2.5; abrupt shift at least max(0.1, 3 baseline SD/sqrt(n));
detrended noise ratio over 2.5; batch shift at least 0.1 independently on two
stations; environmental association p<0.01 and coefficient magnitude >=0.02;
operator group mean difference at least 0.1. Invalid or expired certificates
cannot support instrument attribution. Ambiguous evidence abstains.

Model workflows are frozen at 5 rounds, 10 validated tool calls, 90 seconds,
and configurable total token cap. The fixed-summary LLM receives the same
three predefined summaries in every case; the tool agent may choose from the
ten allowlisted, no-argument tools. Both output through the same validator.
Invalid outputs become abstentions and are counted as rejected factual-claim
attempts. Prices are reported only if configured. Since no endpoint is
authorized now, neither model approach is run; the scripts preserve the
planned comparison without inventing model results.

Metrics: overall root-cause accuracy, per-class precision/recall and confusion
matrix, abstention rate, invalid-output count, evidence-ID validity of accepted
reports, latency, tool calls, input/output tokens and estimated API cost.
The deterministic output is a screening baseline, not causal proof.

Frozen SHA-256 hashes:

| File | SHA-256 |
| --- | --- |
| `services/agent/tools.py` | `7dec9dc57552650be3ceb8b79f8fa43a67fadae0662fcde5e1677f1ffe40d8dab` |
| `services/agent/investigate.py` | `d297835c13d641cbc7e4e14fe7c3ea83e310ac2b9fe1f3901a6f0bf58c3d3229` |
| `services/agent/evaluate.py` | `099de256711f8277337a3f54abb691201a1300bb3e5992e215852c0edc7f5f6c` |

## Superseding accounting freeze — before v2 final run

The first final seed set 7103/7207/7309 was inspected after the baseline run.
A review found that rejected model output could lose its token and latency
usage. The controller and scorer were corrected to retain usage on rejection
and distinguish unsupported evidence attempts from other failures. No
statistical thresholds, root-cause rules or tool queries changed. The first
result is preserved as `final_pre_accounting.json`, now a diagnostic result.

Fresh final seeds are **8101, 8207, 8309**, with the same 162-case design and
all v1 statistical rules. This v2 freeze precedes their evaluation. The
current method hashes are:

| File | SHA-256 |
| --- | --- |
| `services/agent/tools.py` | `7dec9dc57552650be3ceb8b79f8fa43a67fadae0662fcde5e1677f1ffe40d8dab` |
| `services/agent/investigate.py` | `f6140f1f6f037e272e3d80f7dc20c447acb273035290c508244d6e734d17fd30` |
| `services/agent/evaluate.py` | `36461ca82a4dc0579f4b2765b4001fb84b853afdb2e417d88260ea1b33bd6930` |
| `services/agent/providers.py` | `4002d2b6b51bc2115de6f2a2932ce1b57fa95957aa31004110aa34472dcf2a22` |
