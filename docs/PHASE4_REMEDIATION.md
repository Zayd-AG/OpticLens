# Phase 4 remediation and acceptance review

**Owner decision:** Phase 4 is accepted for the synthetic MVP. Deterministic
statistical attribution remains authoritative; the local LLM is a bounded
investigation and explanation assistant. Hosted adapters are optional,
maintenance requires human approval, and invalid annotations trigger an
explicit deterministic fallback. Independent LLM accuracy and recommendation
gains have not been demonstrated. Phase 5 awaits an explicit specification.

## Retrospective root-cause audit of the inspected 162 cases

The previous final A/B/C artifact remains at
`data/phase4/final_local_qwen3_14b_v2/`. Its 486 case-method records and 972
attempt events were read without modification. Deterministic A scored 77/162
(47.53%); fixed-summary B and native-tool C each scored 40/162 (24.69%).
This is a 37-case regression, not a random provider outage.

| Mechanism | Actual case-level evidence |
| --- | --- |
| Baseline limitation | A abstained on 94/162 cases, including 76 cases whose truth was another cause; it made 9 wrong nonabstaining classifications. A's 68 classifications were 59/68 correct. |
| Model abstention | B/C abstained on 101/162, including 83 cases whose truth was another cause. Seven extra wrong abstentions relative to A were the seven measurement-noise output failures. |
| Model misclassification | B/C made 39 wrong nonabstaining classifications, versus A's 9. Their 61 classifications were only 22/61 correct. |
| Cases A got right but B/C lost | Seven measurement-noise cases failed validation; nine manufacturing-batch, seven environmental, nine operator, and five combined-fault cases were misclassified. Neither model recovered an A error. |
| Missing evidence in C | C called only `statistical_drift`, `calibration_certification`, and `instrument_history`, in that order, in every one of 162 cases. Its catalog lacked batch, environment, operator and matched-part evidence. |
| Available but unused evidence in B | B received all ten tool summaries. In every A-correct batch (9/9), environment (7/7), operator (9/9) and combined (5/5) case, B's catalog contained fact codes sufficient for that same cause under the report validator, yet B never selected that cause. |
| Incorrect statistical interpretation | B/C labeled 9 batch, 9 environment and 9 operator cases `no_signal`, despite the corresponding positive tool fact; 5 combined cases were reduced to instrument drift. Three instrument-drift cases were labeled `no_signal`. The model did not perform statistical calculations; it misused deterministic summaries. |
| Invalid tool arguments | Zero in the final run. All 486 C native tool calls had `{}` arguments and allowed tool names. ToolGateway recorded three executed calls per C case. |
| Structured output / evidence validation | All last model responses parsed as JSON. Each method had seven rejected final reports: B had six unsupported-cause citations and one invalid verification-test code; C had seven unsupported-cause citations. All seven failures arose in measurement-noise cases; six raw B/C leads were `instrument_drift` for a `noise_signal` and one was `instrument_bias` or another unsupported lead. Accepted evidence IDs were valid. |
| Prompt and reasoning limitations | The former prompt emphasized drift/bias/no-signal certificate rules, required at most two hypotheses, and lacked equally explicit batch, environment, operator and combined-evidence guidance. This could bias selection, but the case data alone cannot isolate prompt wording from model reasoning capacity. The model also proposed many unsupported secondary hypotheses/actions: 113 B and 155 C were removed by the application in accepted reports. |

Both methods' **final labels matched on all 162 cases**, but their raw final
responses differed on all 162. They also had different evidence catalogs and
token counts. This rules out a silent controller fallback or a reused fixed
summary as the explanation. The shared validator collapsed some different
raw responses to the same abstention after rejecting unsupported causes. B
and C otherwise focused on the same reference-driven lead labels. In the
tool path, the first provider response contained native `tool_calls`; the
controller executed each through `ToolGateway.call`, appended tool-role
results to the second request, and saved the resulting evidence. No arbitrary
SQL or shell path was offered.

B consumed 1,235,030 input and 47,171 output tokens (1,282,201 total), with
median/p95 latency 6.685/12.546 seconds. C consumed 606,800 input and
54,167 output tokens (660,967 total), with median/p95 5.587/10.867 seconds.
C saved **50.87% of input tokens** and **48.45% of total tokens**, while
generating 14.83% more output tokens. Median latency fell **16.42%** and p95
**13.38%**. Those efficiency gains did not improve classification.

## Hybrid architecture

The added `services.agent.hybrid` path computes the existing deterministic
report first and treats its leading cause, abstention and support IDs as
immutable. The model receives the scoped, validated evidence catalog and
may annotate support, contradictions, missing information, verification
measurements and human-review maintenance proposals. It uses the existing
provider-independent `Provider.complete` interface. The controller checks
the model's cause, required evidence, all IDs and proposal codes. It also
restricts missing-information and recommendation claims to what the
operational evidence and deterministic decision permit. An invalid output or
provider failure returns an **explicitly labeled deterministic fallback**;
it never silently changes attribution. Model-selected evidence IDs are
rendered into short, fixed factual explanations, avoiding invented numerical
claims. The model cannot approve or execute maintenance.

Nine development incidents covered each deterministic outcome. The first
draft preserved all causes but frequently suggested batch, temperature and
operator checks together and claimed existing evidence was missing. The
server-side policy and a clearer allowed-code prompt were tested only on
development incidents. The last development run accepted 8/9 annotations;
one insufficient-evidence annotation omitted a required citation and fell
back explicitly. Development results are diagnostic, not final evidence.

An additive PostgreSQL migration expands the persisted agent method values
for `hybrid` and `hybrid_explicit_deterministic_fallback`, retaining all old
rows. The API route records annotation status, explanation, locked cause and
fallback reason in `report_json`. The migration was applied locally and the
live workflow test covers accepted and rejected hybrid drafts. Measurement
event contracts are unchanged.

## Fresh held-out evaluation

The prospective [hybrid freeze](PHASE4_HYBRID_FREEZE.md) was recorded before
the new 162-case run. Seeds 9101/9209/9307 are disjoint from development and
the inspected 8101/8207/8309 corpus. The freeze fixes model, source hashes,
quality rubrics and separate software/model acceptance gates.

The final artifact is `data/phase4/final_hybrid_qwen3_14b_v1/`: 324 paired
case-method records, 648 attempt events, a model/code manifest, raw provider
responses and full per-class confusion matrices. The run took 7 minutes 20
seconds on local Ollama, with no paid API. An independent audit verified all
source hashes, 162 paired cases, exact prediction and ranked-hypothesis
equality, evidence IDs and human-approval flags.

| Fresh held-out metric | Deterministic report | Hybrid report |
| --- | ---: | ---: |
| Root-cause accuracy | 67/162 (41.36%) | 67/162 (41.36%) |
| Classification coverage | 64/162 (39.51%) | 64/162 (39.51%) |
| Abstention | 98/162 (60.49%) | 98/162 (60.49%) |
| Verification-test exact set vs hidden truth proxy | 72/162 (44.44%) | 98/162 (60.49%) |
| Verification-test micro precision / recall | 55.56% / 71.43% | 69.60% / 75.40% |
| Exact set vs deterministic decision policy | 71.60% | 99.38% |
| Evidence-derived missing information exactness | 81.48% | 99.38% |
| Evidence citation ID validity | 100% | 100% |
| Required-support explanation note coverage | 0% | 100% |
| Structural report section completeness | 100% | 100% |
| Model annotation acceptance | N/A | 158/162 (97.53%) |
| Rejected annotations / cause overrides | N/A | 4 / 0 |
| Median / p95 latency | 2.54 / 5.03 ms | 2.59 / 3.16 s |
| Input / output tokens | 0 / 0 | 350,633 / 24,203 |
| Application evidence-tool calls per case | 10 | 10 |
| Peak sampled device GPU use | N/A | 11,786 MiB |

Full class-level precision, recall and confusion matrices are in the saved
`summary.json`. Both methods made the same prediction on every case by
design; the fresh seed mix yielded a lower baseline than the old inspected
run (41.36% versus 47.53%). No LLM classification improvement is claimed.
The hybrid had 32 cases where its verification-test set matched the hidden
truth proxy and the generic baseline's did not, and six in the opposite
direction. Four model outputs omitted a required deterministic citation and
were rejected; their explicitly labeled fallback reports stayed in all
metrics. There were no provider failures, invalid tool calls, accepted
invalid IDs or model cause-override attempts. Every maintenance proposal
carried `requires_human_approval=true`.

The recommendation proxy is deliberately narrow. A proposal to collect more
reference readings may be reasonable under observed ambiguity even when the
hidden cause is a product or environment fault. Under a strict truth-class
compatibility diagnostic, 79 of 117 maintenance proposals aligned with an
instrument or ambiguous truth class; 38 extra reference-collection proposals
appeared in clean, batch, environmental or operator cases. This diagnostic
was calculated after the final run and is **not** part of the frozen gate or
a real maintenance safety assessment.

## Acceptance interpretation and model-value limit

The predeclared software gate passed: all pairs recorded, hashes matched,
attribution stayed locked, citations validated, approval flags held, and
the unit and live workflow tests passed. The predeclared synthetic
reporting-quality gate also passed: 97.53% annotation acceptance (target
at least 90%), 100% citation validity, a 16.05 percentage-point gain in
truth-proxy exact-set recommendations (target at least 5 points), improved
precision, and 3.16-second p95 latency (target at most 15 seconds).

**This does not establish independent LLM value.** The prompt supplies the
deterministic policy's permitted verification-test set, and the application
renders the factual explanation text from validated evidence IDs. A
post-final, read-only **exploratory** comparator that simply outputs that
same deterministic policy set achieved 99/162 (61.11%) truth-proxy exact
matches, versus 98/162 (60.49%) for the hybrid, with slightly higher
precision and recall. It was not a frozen method and is not used to change
acceptance criteria; its method and limitations are recorded separately in
[PHASE4_EXPLORATORY_POLICY.md](PHASE4_EXPLORATORY_POLICY.md). It shows that
the apparent recommendation gain over the old
generic report is attributable to deterministic policy scaffolding, not
demonstrated model reasoning. The LLM's measurable incremental contribution
is bounded evidence selection and report assembly, at the cost of 374,836
tokens and seconds of latency; the current evaluation does not show that
this is better than a deterministic template. Model performance should
therefore be accepted only as a **constrained synthetic reporting experiment**,
not as an accuracy, causal-attribution or independent recommendation gain.

## Tests, compatibility and remaining limits

- Full regression suite: **73 passed, 8 opt-in infrastructure tests skipped**.
  The existing Phase 1–3 tests remained passing.
- Live PostgreSQL/FastAPI workflow integration: **1 passed** in an isolated
  database, covering hybrid persistence and an attempted model cause
  override that yielded the explicit deterministic fallback.
- Migration `004_hybrid_agent_method.sql` applied and replayed successfully
  on local PostgreSQL. It adds method values only; older rows and all raw
  measurement contracts remain valid.
- The prior Phase 4 A/B/C model result, the interrupted partial attempt,
  earlier frozen baseline and all Phase 3 results remain unmodified.

The 100% citation result proves ID membership and constrained role rules,
not metrological causation. Truth-based verification-test scoring uses a
synthetic policy mapping; it is not a technician assessment. Model-generated
free-form quantitative conclusions remain excluded, and the explanation
sentences are fixed templates selected by model evidence IDs. Neither this
synthetic study nor the local single-user API proves production security,
real-world calibration quality or field performance. Phase 5 remains
unauthorized.
