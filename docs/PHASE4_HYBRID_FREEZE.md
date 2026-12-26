# Phase 4 hybrid remediation: prospective final freeze

Written before any evaluation on the new final seeds. The earlier inspected
162-case Qwen result on seeds 8101/8207/8309 is diagnostic for this revision
and remains unchanged. Development uses seeds 6101/6209/6307; nine local
Qwen incidents selected from seed 6101 were inspected while building the
hybrid path. A two-case evaluator pilot used the development split. The fresh
final seeds are **9101, 9209 and 9307**, disjoint from previous final and
development seeds. A repository text search found no prior evaluation use of
these seed numbers. The final set is 3 seeds × 9 source causes × 3 magnitudes
(0.12, 0.25, 0.45) × 2 reference cadences (1, 4) = **162 incidents**. Seed
order maps to onset indices 2, 6 and 10. No final-case outcomes will guide
prompt, policy, dataset or scoring changes.

## Frozen methods and model

The deterministic `deterministic(snapshot)` report is both the comparator and
the immutable root-cause authority for the hybrid. The hybrid receives the
same operational snapshot, computes that report, and sends its decision and
validated evidence catalog to local Qwen. The model may select evidence,
missing-information codes, verification tests and human-review maintenance
proposals. It cannot alter the leading cause or convert abstention into a
cause. A rejected model annotation produces an **explicitly labeled**
deterministic fallback that stays in the denominator. Ten deterministic
evidence-tool calls are reused per method; the hybrid requests no arbitrary
SQL, shell command, filesystem operation or model-selected tool.

Ollama is loopback-only at `127.0.0.1:11434`; model `qwen3:14b`, digest
`bdbd181c33f2ed1b31c972991882db3cf4d192569092138a7d29e973cd9debe8`,
GGUF Q4_K_M. Active context 8,192; temperature 0; seed 1; 1,024 maximum
output tokens, 20,000 total workflow tokens, and 90-second HTTP timeout.
No paid API is authorized. Other provider adapters remain installed.

## Frozen scoring and acceptance criteria

The scorer joins hidden truth only after each decision. Classification uses
the original nine labels, full confusion matrix, overall accuracy,
nonabstaining coverage and abstention. A deterministic/hybrid prediction
equality check is required; matching accuracy is **not** an LLM accuracy
improvement. Model annotation acceptance and explicit fallback are reported
separately from report completion.

Recommendation correctness is a synthetic proxy: for each true source cause,
the expected verification-test set is the `VERIFY_BY_CAUSE` mapping frozen in
`hybrid.py`. Report micro precision, micro recall and exact-set rate against
that hidden-truth target. Separately report exact-set agreement with the
deterministic decision's policy. Missing-information exactness is checked
against gaps derived only from the validated evidence catalog. These policy
tests do not prove real-world utility or the correctness of a maintenance
action. Report section completeness checks populated summary, hypotheses,
uncertainty, catalog and applicable tests/missing information. Evidence
grounding is the share of accepted report, action and explanation IDs in the
catalog; explanation coverage is the share of deterministic support IDs
represented by a grounded explanatory note. Count rejected annotations,
cause-override attempts, provider failures, token use, tool calls, median and
p95 latency, and peak sampled GPU memory. Preserve every case and attempt.

Software acceptance requires all 162 pairs recorded, source hashes matching
the manifest, identical hybrid/deterministic classifications, no accepted
invalid evidence IDs or unauthorized maintenance transition, and passing
affected unit/live integration tests. Experimental reporting-quality
acceptance additionally requires: at least 90% accepted model annotations,
100% accepted citation-ID validity, a truth-target recommendation exact-set
rate at least 5 percentage points above the deterministic report, no lower
truth-target recommendation precision, and hybrid p95 latency no greater
than 15 seconds. Report each criterion separately, including failures. This
is an engineering gate for synthetic reporting quality, not a causal or
metrological validation gate.

## Frozen source SHA-256

| Source | SHA-256 |
| --- | --- |
| `services/agent/hybrid.py` | `90513ade96436d73497bf098b0ac63d2cabf982956b86965d2f1f9c8de2dc9cc` |
| `services/agent/evaluate_hybrid.py` | `6588af1e7616542443d6de30b44ed41c43afbacfd45247bb6fb841a9a8f00bd4` |
| `services/agent/investigate.py` | `6f88d8000fa7d48cebaad1d462a32e023f467560ce3465f79a5cb8ec227d31db` |
| `services/agent/evaluate.py` | `36461ca82a4dc0579f4b2765b4001fb84b853afdb2e417d88260ea1b33bd6930` |
| `services/agent/providers.py` | `c65469b7ae6636a585e8a656e7fb8697614e6f8bf8c9d6d9e7c95fa3956b798c` |
| `services/agent/tools.py` | `7dec9dc57552650be3ceb8b79f8fa43a67fadae0662fcd5e1677f1ffe40d8dab` |

The machine-written final manifest must repeat these values before the first
final case. The local evaluator refuses `--max-cases` on final and supports
resume without changing completed records. Failures retain raw provider
responses and an explicit fallback status; they are never silently removed.
