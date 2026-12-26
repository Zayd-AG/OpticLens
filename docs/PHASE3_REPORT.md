# Phase 3 implementation and acceptance report — 2026-12-25

**Status: implementation and local checks completed; Phase 3 acceptance not passed.**
The final held-out screening study passed the provisional clean-case false
attribution gate but missed the drift sensitivity gate and did not exercise the
full reference/product recheck protocol. No Phase 4 work was started.

## 1. Implemented

- Independent, deterministic modules for balanced crossed Gauge R&R, frozen
  Individuals/moving-range SPC, finite-sample EWMA, matched-station agreement,
  OLS environmental association, and an evidence-gated root-cause baseline.
- Bounded, parameterized ClickHouse canonical-v1 reader; it rejects oversized
  cohorts rather than returning a silent partial sample.
- Seeded scenario evaluation with truth passed only to the scoring function,
  nine classes, a full confusion matrix, precision/recall, false alerts,
  detection delay with censoring, and an EWMA sensitivity study.
- Numerical unit tests and a live warehouse duplicate/conflict integration
  fixture. All statistics are calculated without an LLM.

The method formulas, input assumptions, negative variance treatment, and
limitations are in [PHASE3_ANALYSIS.md](PHASE3_ANALYSIS.md).

## 2. Decisions and alternatives

The analysis package uses Python's standard library, with a small tested
Student t implementation, because SciPy/statsmodels installation from PyPI
failed due DNS/network unavailability. This avoids an untested runtime
dependency, but the custom tail implementation needs broader reference
validation before high-stakes use. Classic ANOVA and OLS were chosen as
transparent baselines over hierarchical or machine-learned models. The
warehouse adapter uses the exact canonical view rather than physical rows.
Screening labels are hypotheses; the package cannot approve maintenance or
declare product conformance. The Phase 1 simulator has no certified reference
readings, so existing production rows cannot satisfy the attribution gate.

## 3. Files created or modified

- `services/analysis/{__init__,gauge,spc,ewma,distributions,agreement,environment,baseline,warehouse,evaluate}.py`
- `tests/test_analysis.py`, `tests/test_analysis_integration.py`
- `docs/PHASE3_ANALYSIS.md`, `docs/PHASE3_REPORT.md`
- `data/phase3/evaluation_result.json` is a generated, Git-ignored run
  artifact and is not part of the source deliverable.

No existing ingestion contract, migration, or public API changed.

## 4. Tests executed and results

| Check | Result |
| --- | --- |
| Final fast suite, `python -m pytest -q -p no:cacheprovider` | **35 passed, 6 skipped** in 1.56 seconds. Skips are opt-in integration tests. |
| Phase 3 live ClickHouse integration | **1 passed** in 6.26 seconds. Two identical deliveries yielded one canonical row; two conflicting payloads under another ID yielded one conflict and no canonical row. |
| Phase 2 fault integration rerun | **1 passed** in 75.50 seconds against live Kafka, Spark, ClickHouse, and SQLite. |
| Phase 1 isolated migration integration rerun | **4 passed** in 20.19 seconds. The main Compose stack was restored; PostgreSQL, ClickHouse and Kafka returned healthy. |
| Numerical checks | Hand-calculated 2×2×2 ANOVA, known Student t reference values, finite-sample EWMA limits, fixed SPC limits, paired agreement, regression coefficients and rank deficiency. |
| Held-out evaluation | **729** cases on seeds 2203/2309/2411. Development seeds 701/809/907 and earlier inspected seeds 1201/1301/1409 were excluded. Full machine-readable result is `data/phase3/evaluation_result.json`. |

### Held-out classification results

Each row has 81 cases. Nonzero confusion-matrix cells (actual → predicted):

| Actual | Predicted counts |
| --- | --- |
| Instrument drift | drift 43, bias 2, combined 5, insufficient 30, normal 1 |
| Instrument bias | bias 75, insufficient 6 |
| Increased noise | noise 49, insufficient 30, normal 2 |
| Defective batch | batch 81 |
| Environmental effect | environmental 81 |
| Operator bias | operator 81 |
| Combined faults | combined 76, batch 5 |
| Insufficient evidence | insufficient 81 |
| Normal control | normal 75, insufficient 6 |

| Class | Precision | Recall |
| --- | ---: | ---: |
| Instrument drift | 1.000 | 0.531 |
| Instrument bias | 0.974 | 0.926 |
| Increased noise | 1.000 | 0.605 |
| Defective batch | 0.942 | 1.000 |
| Environmental effect | 1.000 | 1.000 |
| Operator bias | 1.000 | 1.000 |
| Combined faults | 0.938 | 0.938 |
| Insufficient evidence | 0.529 | 1.000 |
| Normal control | 0.962 | 0.926 |

The attributed false-positive rate on clean cases was **0/81 = 0%**,
below the provisional 5% gate. Another 6/81 clean cases were inconclusive
EWMA candidates; counting all non-normal outputs gives **6/81 = 7.41%**.
Observed drift/bias detection delay averaged **4.78 sessions among 124
detected cases**, with **38/162 censored misses**. The conditional mean must
not be read as an overall mean. Drift recall is below the provisional 80%
persistent-shift gate in this simplified study. The production simulator
cannot currently exercise the independent reference/product recheck gates,
so those gates are also unverified. No confidence interval for the case
metrics was computed; cases within a seed share the generator and are not
independent factory deployments.

### EWMA false-alarm/delay trade-off

There were 300 trajectories per setting, each with 20 stable sessions then
20 sessions shifted by 0.6 sigma. Delay is the mean among detections only.

| Lambda | L | Stable-sequence alarm rate | Detected / 300 | Mean detected delay (sessions) |
| ---: | ---: | ---: | ---: | ---: |
| 0.1 | 2.5 | 0.113 | 210 | 11.75 |
| 0.1 | 3.0 | 0.047 | 132 | 13.00 |
| 0.2 | 2.5 | 0.160 | 221 | 10.99 |
| 0.2 | 3.0 | 0.043 | 129 | 11.30 |
| 0.4 | 2.5 | 0.210 | 200 | 9.99 |
| 0.4 | 3.0 | 0.057 | 107 | 10.82 |

## 5. Remaining limitations and acceptance blockers

- The accepted Phases 1 and 2 remain healthy under the named local tests, but
  their original host-loss, long-outage, and scale limits remain.
- The Phase 3 classifier has weak drift/noise sensitivity. The final held-out seeds must not be reused for
  tuning; revise on development seeds and evaluate on new held-out seeds.
- Evaluation uses a separate simplified evidence generator rather than
  end-to-end Phase 1 simulator → Kafka → warehouse reference/product cases.
  It does not meet the existing `docs/EVALUATION.md` primary protocol.
- The warehouse v1 canonical view omits temperature, and there is no
  production reference-artefact reader or certified calibration join. The
  environmental OLS accepts factors supplied by a caller but cannot infer
  their provenance.
- SPC moving-range flags large adjacent changes; sustained variance-change
  power, autocorrelation robustness, and non-normality were not evaluated.
- Gauge component and Bland–Altman uncertainty intervals, multiple-test
  correction, session-block confirmation, bootstrap coverage, and persisted
  versioned anomaly reports remain unimplemented. The conservative baseline
  output is screening evidence, not the complete architecture policy.

## 6. Exact reproduction commands

From `<LOCAL_PROJECT>` in PowerShell, with the local Compose stack and `.env`
configured as in the README:

```powershell
<LOCAL_PROJECT>\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider
$env:OPTITRACE_PHASE3_INTEGRATION = '1'
<LOCAL_PROJECT>\.venv\Scripts\python.exe -m pytest -q tests\test_analysis_integration.py -p no:cacheprovider
Remove-Item Env:OPTITRACE_PHASE3_INTEGRATION
<LOCAL_PROJECT>\.venv\Scripts\python.exe -m services.analysis.evaluate --output data\phase3\evaluation_result.json
```

For Phase 2, set `OPTITRACE_DOCKER` to the Docker CLI path and
`OPTITRACE_PHASE2_INTEGRATION=1`, then run
`python -m pytest -q tests/test_phase2_integration.py -p no:cacheprovider`.
For Phase 1's isolated migration suite, stop the main Compose stack, set
`OPTITRACE_INTEGRATION=1`, run
`python -m pytest -q tests/test_migrations_integration.py -p no:cacheprovider`,
then run `docker compose up -d --wait` to restore it.

## 7. Interview concepts

- Why a balanced crossed Gauge R&R separates repeat, operator and part effects,
  and why negative variance components need an explicit policy.
- Why control limits describe process stability while specifications describe
  acceptable product values.
- How EWMA smoothing and limit width trade false alarms for detection delay,
  and why censored misses matter.
- Why high matched-part correlation can coexist with unacceptable station bias.
- Why regression association and an instrument's own production measurements
  do not independently prove a root cause.
- Why canonical ClickHouse grouping protects every statistical denominator
  from duplicate deliveries and conflicting identities.

## Phase 3 remediation review

The original result above is retained as a historical record. The follow-up
implementation, 38-case diagnosis, new simulator reference path, frozen
method, three-split study and actual regression results are in
[PHASE3_REMEDIATION.md](PHASE3_REMEDIATION.md). Its untouched final synthetic
split scored **46/50 (92%)** persistent, observable drift cases correctly
with certified references and **3/243 (1.23%)** attributed false alerts on
clean cases. Sparse or expired references caused substantial abstention;
overall drift recall was **70/243 (28.8%)**. Passing the provisional local
gates does not remove the documented end-to-end evaluation gaps. No Phase 4
work has begun.


## Final synthetic-MVP acceptance

The owner-authorized final review is documented in [PHASE3_ACCEPTANCE.md](PHASE3_ACCEPTANCE.md). It reconciled 421,174 canonical warehouse observations across 2,187 final cases, found zero case-level decision mismatches with the frozen direct evaluation, and confirmed 46/50 (92%) eligible drift recall and 3/243 (1.23%) clean attributed false alerts. The synthetic MVP Phase 3 gate is accepted; the earlier results and limitations above remain historical. Phase 4 work starts after this review.

