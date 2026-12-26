# Phase 3 deterministic analysis design

Phase 3 is a Python-only analysis package under `services/analysis`. Numerical
calculations do not call an LLM. Its inputs are either explicitly supplied
study arrays or bounded reads from the global ClickHouse
`canonical_measurements_v1` view. It does not interpret physical ledger rows
as independent measurements. Truth labels are never passed to `investigate`.

## Methods and assumptions

| Module | Method | Assumptions and limits |
| --- | --- | --- |
| `gauge.py` | Balanced, fully crossed random-effects two-way ANOVA of part, operator, part×operator and repeat error. `repeatability=MS_error`; `interaction=max(0,(MS_interaction-MS_error)/r)`; `operator=max(0,(MS_operator-MS_interaction)/(p*r))`; `part=max(0,(MS_part-MS_interaction)/(o*r))`. Total gauge includes repeatability, interaction and operator. | Equal repeats in every cell, independently randomized repeated measurements, stable parts and instruments, normal random effects for traditional inference. Point estimates are method of moments; each negative variance component is truncated to zero and not silently redistributed. Truncation biases near-zero components upward. No uncertainty intervals or ANOVA F tests yet. Study one instrument at a time; crossing stations needs an additional design factor. |
| `spc.py` | Frozen Individuals and moving-range chart. Center is baseline mean; `sigma=MRbar/1.128`; individual limits `center±3 sigma`; moving-range upper limit `3.267 MRbar`. Specification breach is a separate output. | At least 20 stable, ordered baseline values. The constants assume approximately independent normal observations; serial correlation, mixtures, or rational subgroups require different charts. An MR signal indicates a large adjacent change, not a causal variance diagnosis. No automatic baseline refit. |
| `ewma.py` | Two-sided EWMA with initial state at frozen center. At time `t`, limits are `center±L sigma sqrt(lambda/(2-lambda) * (1-(1-lambda)^(2t)))`. | Frozen independent-observation sigma and center. Caller must aggregate correlated within-session repeats. Alarm is screening evidence, not proof of drift. |
| `agreement.py` | Pearson correlation, paired mean difference, 95% t interval for mean bias, Bland–Altman mean±1.96 SD of differences, two-sided paired t test. | Independently selected matched parts, approximately normal paired differences for small-sample t inference. Bland–Altman limits are descriptive normal-theory limits, with no confidence bands. Constant differences produce an undefined paired t test. High correlation does not imply agreement. |
| `environment.py` | OLS with intercept and named numeric covariates; classical residual mean-square covariance, t intervals and p-values. | Full-rank design, linear conditional mean, independent equal-variance residuals for uncertainty. Temperature and time-since-calibration can be passed as factors. Association cannot establish environmental causation. No autocorrelation, confounding, errors-in-variables, or nonlinear adjustment. |
| `baseline.py` | Evidence-gated, deterministic screening rules for reference shift/trend, repeat noise, matched-peer batch shift, environmental association, operator shift, combinations, and insufficiency. | At least 30 valid baseline reference readings across 5 sessions and 8 current readings across 3 sessions, a valid certificate, ordered current sessions and a declared practical shift. The method presumes pre-aggregated independent reference sessions. It is a transparent baseline, not a calibrated causal classifier. |

The Student t tail uses a deterministic continued-fraction regularized beta
implementation in `distributions.py`. Numerical tests compare against known
t critical and hand-calculated ANOVA examples. The library has no new runtime
dependency. For use beyond the current local evaluation, compare the custom
distribution implementation with SciPy across extreme degrees of freedom and
tails; SciPy was unavailable from the local package index during this run.

## Warehouse boundary

`warehouse.canonical_rows` binds factory, metric, time and limit parameters in
ClickHouse. A query exceeding the row cap fails instead of truncating an
analysis cohort. The view groups all attempts by measurement ID before cohort
filters, so duplicate attempts are counted once and conflicting IDs are
excluded. The Phase 3 integration test inserts a distinct fixture and checks
that behavior against live ClickHouse. Existing canonical v1 fields do not
expose temperature or a calibration timeline; callers must join reviewed
metadata for environmental analysis. This phase does not add an API, scheduled
analysis runner, report persistence, or a production reference-artefact feed.

## Evaluation protocol

`evaluate.py` creates separate operational evidence and truth labels for
synthetic cases. The evaluation code supplies only `Evidence` to the screening
function. Each case is one entity/window decision. The final study spans three
held-out seeds (2203, 2309, 2411), three station assignments, three onset
positions, three fault magnitudes, and nine cause classes: 729 cases. Seeds
701, 809 and 907 were used for method development. An initial inspection on
1201, 1301 and 1409 led to the matched-peer evidence gate; those seeds were
excluded from the final score. The scenario generator is simplified and does not use the
Phase 1 simulator's warehouse output. It has independent normal session noise,
complete observations, and known reference certification except in an
explicit ambiguous case. These favorable conditions limit external validity.

The reported confusion matrix includes `insufficient_evidence` in every
denominator. Precision and recall use the full case table. A false attributed
alert is any specific cause reported for a normal-control case; an
insufficient-evidence candidate is counted separately. Detection delay is
reported only among detections, with censored misses shown separately. The
EWMA trade-off study simulates 300 independent 40-session trajectories per
configuration: 20 stable observations and 20 observations shifted by 0.6
baseline sigma. It reports the probability of any stable-period alarm,
conditional mean detection delay, and censored trajectories. This is not an
in-control average run length estimate.

## Architectural decisions and alternatives

- Keep modules independent and side-effect free, except the bounded warehouse
  adapter. This makes numerical regression tests reproducible. An integrated
  API service can compose them in a later phase.
- Use exact canonical reads rather than a faster physical-row scan because
  replay correctness is required. A materialized summary remains a benchmark
  decision, subject to conflict-rebuild tests.
- Use classical ANOVA/OLS and explicit assumptions rather than a hierarchical
  model. Missing cells, serial correlation, or confounding require new models
  and validation before causal attribution.
- Treat confirmed labels as hypotheses requiring independent verification.
  Maintenance remains human-approved; this module performs no workflow write.

## Remediation update

The original case-level failure diagnosis, frozen revised parameters, and
three-split evaluation are documented in [PHASE3_REMEDIATION.md](PHASE3_REMEDIATION.md)
and [PHASE3_FREEZE.md](PHASE3_FREEZE.md). Of the original 38 drift errors,
one had no anomaly signal, 13 had a peer-only candidate, 16 had an EWMA plus
peer candidate without confirmation, and eight were misattributed after an
instrument shift signal. Five of those eight came from testing raw variance
without first removing a linear trend.

The opt-in reference simulator emits certified nominal values, uncertainty,
validity intervals and instrument-specific observations. The analysis joins
events to certificates by UUID and rejects missing, expired or metric/unit
mismatched certificates for attribution. The improved method uses robust
median/MAD reference residuals, finite-sample EWMA, tabular CUSUM, matched
part trends, and a combined-uncertainty decision threshold. Peer-only
signals remain candidates with an `insufficient_evidence` root-cause result.
Its limits remain synthetic-session independence, unmeasured tail robustness,
and lack of an end-to-end warehouse cohort evaluation.


## Final acceptance supplement

The warehouse-derived final cohort review and immutable direct-evaluation comparison are in [PHASE3_ACCEPTANCE.md](PHASE3_ACCEPTANCE.md). The prior limitation about a missing end-to-end warehouse cohort evaluation is resolved for direct ClickHouse ledger loading and canonical reads; Kafka/Spark throughput and replay at this scale remain unmeasured. All prior method results are retained.

