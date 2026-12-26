# Phase 4 exploratory deterministic policy diagnostic

**Status: post-final diagnostic, not a frozen or independently validated test.**
This calculation was proposed after reviewing the fresh hybrid evaluation.
It did not participate in the [prospective hybrid freeze](PHASE4_HYBRID_FREEZE.md),
was not a third frozen method, and must not be used as a Phase 4 acceptance
score or evidence of generalization. No model was called or tuned for it.

The diagnostic read the preserved 162 paired cases in
`data/phase4/final_hybrid_qwen3_14b_v1/results.jsonl`. For each case, it
took the already recorded deterministic cause and selected that cause's
verification-test set from the `VERIFY_BY_CAUSE` mapping in the frozen
`services/agent/hybrid.py`. It then compared this set with the synthetic
hidden-truth verification-test proxy used by the frozen scorer. It changed
neither the saved case results nor the scorer or model.

| Verification-test exact-set match on the inspected fresh cases | Cases |
| --- | ---: |
| Original generic deterministic report (frozen comparator) | 72/162 (44.44%) |
| Hybrid report (frozen comparator) | 98/162 (60.49%) |
| Post-final deterministic policy diagnostic | 99/162 (61.11%) |

The exploratory policy diagnostic had 69.71% micro precision and 75.79%
micro recall on the same synthetic recommendation proxy; the hybrid had
69.60% and 75.40%. These differences are descriptive for this inspected set.
There is no untouched validation set for the post-final comparator and no
uncertainty interval supporting a general performance claim.

The hybrid prompt supplied the same permitted test mapping, while the
application rendered its factual explanation sentences from validated
evidence IDs. The diagnostic therefore weakens any claim that the measured
recommendation gain over the old generic report came from independent LLM
reasoning. It does not prove that a deterministic policy will always be
better, nor does synthetic test-set agreement establish real maintenance
recommendation correctness. The accepted architecture keeps the model as a
bounded assistant and requires human approval for maintenance.
