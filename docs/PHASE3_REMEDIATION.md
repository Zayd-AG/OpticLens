# Phase 3 remediation study — 2026-12-25

This is a local, synthetic evaluation of deterministic statistical screening.
It does not certify real manufacturing performance. The original Phase 3
artifact remains unchanged as `data/phase3/evaluation_result_pre_remediation.json`.
The case-level reproduction of its drift errors is
`data/phase3/drift_diagnostics.json`. The new final score is
`data/phase3/remediation_final.json`; development and tuning scores are saved
separately. The parameter and acceptance freeze was written before the final
run in [PHASE3_FREEZE.md](PHASE3_FREEZE.md).

## Diagnosis of the prior 38 drift errors

The prior study had 81 instrument-drift cases and classified 43 correctly.
The 38 errors by *primary, mutually exclusive* category were:

| Stage | Category | Cases | Evidence from reconstructed cases |
| --- | --- | ---: | --- |
| Anomaly detection | No signal at all | 1 | Neither reference nor matched-peer screening raised a candidate. |
| Reference detection | Matched-peer candidate, no reference alarm or shift | 13 | A peer shift was visible, but the reference stream did not provide an instrument-specific signal. |
| Attribution confirmation | Reference EWMA candidate plus matched-peer shift | 16 | An anomaly was detected, but the old shift/trend rule did not confirm an instrument cause. |
| Attribution | Raw variance interpreted trend as extra noise | 5 | All five had an `instrument_drift` signal plus `increased_noise`, yielding `combined_faults`; four began at onset 10 with magnitude 0.45. Detrending before the noise check addresses this implementation error. |
| Attribution | Trend labeled abrupt bias | 2 | A reference shift was detected, but slope classification chose bias. |
| Attribution | Matched-peer gate | 1 | A 0.12 case had a reference signal but the mean matched-peer difference fell below the practical shift. |

Across all 38 errors, 25 had magnitude 0.12, seven 0.25, and six 0.45;
19 began at onset 10. Of the 30 cases without a confirmed reference shift,
23 had magnitude 0.12, six 0.25 and one 0.45; 15 began at onset 10. Their
baseline SD ranged 0.060–0.102 (mean 0.080). The old case generator always supplied 40 baseline and
16 current reference readings, 12 matched-peer observations, and a valid
certificate. Thus insufficient reference history, missing/expired references,
and sparse matched measurements caused **zero** of these 38 errors. The
original method's frozen mean/SD and slope threshold did not use a robust
baseline; these data show sensitivity limitations but do not isolate a
baseline-estimation error. There was no injected batch fault in these drift
cases. The 38 prior drift errors are distinct from the earlier report's
38 censored drift-or-bias delay paths; the equal counts are coincidental.

| Requested possible cause | Finding in the 38 prior cases |
| --- | --- |
| Drift below sensitivity | Supported: 25/38 had magnitude 0.12, only 1.5 times the mean baseline SD; 19/38 began at onset 10, leaving a shorter ramp. |
| Insufficient history | Not present in this fixture: all had 40 baseline and 16 current reference observations. |
| Excessive noise | The baseline SD averaged 0.080 for the 30 unconfirmed cases. This lowers signal-to-noise ratio for 0.12 drift, but there was no injected increased-noise fault in these cases. |
| EWMA parameters/control limits | Sixteen cases already crossed the EWMA candidate limit; the evidence points to confirmation/attribution after screening, not simply an EWMA limit that was too wide. The other cases do not isolate an EWMA parameter effect. |
| Incorrect baseline estimation | Not established by these cases; baseline estimation is changed to median/MAD for robustness, but no injected contaminated baseline was present in the prior generator. |
| Manufacturing-batch confounding | Not injected in the 38 drift cases. The five `combined_faults` errors came from raw-variance confounding, not a batch shift. |
| Too few matched parts | Not present: each case had 12 matched-peer observations. One low-magnitude case failed the peer *effect-size* gate. |
| Overly conservative attribution | Supported by 16 cases with reference EWMA and peer candidates but no confirmed shift, plus one peer-effect gate case. |
| Missing independent reference | Not present in the prior study; all 38 had a valid certificate and reference readings. Sparse/expired references are evaluated separately in the remediation study. |
| Implementation error | Supported in five cases: raw variance counted a deterministic trend as increased noise. |

## Certified reference data and compatibility

The simulator has an opt-in `reference_every_days` cadence, missing fraction,
expired-certificate fraction, and uncertainty multiplier. Default cadence zero
preserves the original production artifact layout. With references enabled,
it emits `reference_measurements.ndjson` and certificate metadata containing
nominal value, uncertainty, UTC validity window, metric and unit. A separate
reference boot/sequence gives stable UUIDv5 event identities. Production
measurements and existing IDs are unchanged. Instrument bias, gradual drift,
abrupt bias, noise, relevant factory temperature and operator effects are
applied to reference observations. Product/batch faults are not. The hidden
reference fault labels are written only to `restricted_truth`.

The v1 raw contract was widened additively: a reference event has a UUID
`reference_id`, null product/lot, and `recipe_id=REF`; existing production
events retain their required string product/lot fields. The new explicit
`certified_reference_json_v1` edge vendor uses the existing SQLite outbox and
Kafka topic. Spark validates context, preserves the reference ID in the
ClickHouse attempt ledger, and adds it only when present to the normalized v1
event. Bad reference context goes to the existing invalid path. ClickHouse
already had `reference_id` in the ledger and canonical view, and PostgreSQL
already had `reference_artefacts` with nominal, uncertainty and validity
fields, so **no database DDL migration was necessary**. Certificate expiry is
an analysis exclusion, not an ingestion error. A live Kafka/Spark/ClickHouse
test confirmed the reference path and invalid-context quarantine.

## Revised analysis and alternatives

The revised method uses frozen median and MAD scale with a prespecified noise
floor, and reference residuals against certificate nominal values. A valid
certificate and minimum independent reference counts gate attribution.
Certificate uncertainty contributes to the practical shift threshold. A
finite-sample EWMA and two-sided tabular CUSUM screen sustained deviations;
they do not by themselves name a cause. CUSUM was added because the prior
early/late mean and slope rule missed moderate accumulating drift. A
matched-part peer *trend*, rather than only its average shift, can corroborate
reference evidence. Trend is removed before variance screening, eliminating
the old drift/noise confound. Abrupt mean shifts with no supported trend are
classified as bias. Without valid reference evidence, the improved method
can raise a peer-based candidate but returns `insufficient_evidence` for
root cause. It never approves maintenance.

Alternatives considered: lowering the old slope or EWMA limits alone would
raise chance alerts without repairing the evidence or variance-confounding
problem; a hierarchical model would add assumptions and complexity before
the reference path was validated. The adopted method still assumes
independent sessions, stable certified artefacts, normal-like baseline
residuals for EWMA/CUSUM calibration, and adequate matched parts. It is a
screening baseline, not a metrological proof of causation.

## Three-split evaluation

Development seeds: 3101/3203/3307. Parameter tuning seeds:
4103/4201/4307. Untouched final seeds: 5101/5209/5303. Each method was
scored on the same **2,187** entity/window cases: three stations, onsets
2/6/10, magnitudes 0.12/0.25/0.45, reference cadence 1/2/4 sessions, and
nine cause classes. Eight percent of certificates were expired independently
of cause, and individual reference sessions were randomly missing. Ambiguous
cases contain a peer shift without a valid certificate. No truth label or
injected drift parameter is passed to either analysis method.

| Final metric | Original baseline | Improved, references withheld | Improved, references available |
| --- | ---: | ---: | ---: |
| Attributed clean false alerts | 3/243 (1.23%) | 0/243 (0%) | 3/243 (1.23%) |
| Drift anomaly screening recall | 33.3% | 81.9% candidate only | 86.0% |
| Drift root-cause recall, all 243 drift cases | 30/243 (12.3%) | 0/243 (0%) | 70/243 (28.8%) |
| Persistent, observable drift recall | 30/50 (60%) | 0/50 (0%) | **46/50 (92%)** |
| Overall abstention rate | 63.9% | 100% | 62.6% |
| Clean-case abstention rate | 55.1% | 100% | 57.2% |
| Drift detection delay, detected cases only | 8.30 sessions (33 observed, 210 censored) | no attributable detection | 7.70 sessions (70 observed, 173 censored) |

The no-reference candidate detector flagged 199/243 drift cases and 2/243
clean cases; it attributed **no** instrument fault. This is the intended
distinction between anomaly screening and cause attribution. The overall
drift recall stays low because cadence 4 produces fewer than eight current
references, missingness further reduces samples, and expired certificates
force abstention. Those cases remain in the denominator.

### Per-class precision and recall on the untouched final split

Each class has 243 true cases. `—` means no cases were assigned that label.
The no-reference method assigns all cases `insufficient_evidence` (recall 1
for that class, precision 0.111; other class recalls 0 and precisions —).

| Class | Original P / R | Improved with reference P / R |
| --- | ---: | ---: |
| Instrument drift | .833 / .123 | .886 / .288 |
| Instrument bias | .990 / .403 | 1.000 / .399 |
| Increased noise | .950 / .235 | 1.000 / .276 |
| Defective batch | .690 / .412 | .699 / .412 |
| Environmental effect | .950 / .395 | .960 / .395 |
| Operator bias | 1.000 / .436 | 1.000 / .436 |
| Combined faults | .866 / .292 | .901 / .300 |
| Insufficient evidence | .174 / 1.000 | .178 / 1.000 |
| Normal control | .658 / .436 | .692 / .416 |

### Nonzero confusion-matrix cells

For compactness, each row lists predicted classes and counts for the improved
reference method. The final JSON contains the complete 9×9 matrix for **all
three methods**, including zero cells.

| Actual | Improved-reference predictions |
| --- | --- |
| Instrument drift | drift 70, combined 2, insufficient 162, normal 9 |
| Instrument bias | bias 97, drift 8, insufficient 137, normal 1 |
| Increased noise | noise 67, combined 2, environmental 1, insufficient 163, normal 10 |
| Defective batch | batch 100, combined 1, insufficient 141, normal 1 |
| Environmental effect | environmental 96, insufficient 129, normal 18 |
| Operator bias | operator 106, insufficient 128, normal 6, combined 3 |
| Combined faults | combined 73, batch 43, drift 1, insufficient 126 |
| Insufficient evidence | insufficient 243 |
| Normal control | environmental 3, insufficient 139, normal 101 |

### Drift by magnitude and reference cadence

Each row below has 81 drift cases, including expired and sparse cases.

| Group | Original correct | Improved-reference correct | Improved-reference abstained |
| --- | ---: | ---: | ---: |
| Magnitude 0.12 | 0 | 6 | see full artifact |
| Magnitude 0.25 | 8 | 27 | see full artifact |
| Magnitude 0.45 | 22 | 37 | see full artifact |
| Reference every 1 session | 21 | 50 | 23 |
| Reference every 2 sessions | 9 | 20 | 58 |
| Reference every 4 sessions | 0 | 0 | 81 |

The frozen eligible subset required magnitude >=0.25, onset <=6, cadence
<=2, valid certificate and >=8 current references. Its 50 final cases had
46 correct improved-reference classifications. Per-seed results were 15/17,
15/17 and 16/16; clean attributed alerts were 2/81, 0/81 and 1/81. These
are only three synthetic seeds; no narrow confidence interval or real-world
accuracy claim is justified.

## Acceptance and remaining gaps

The frozen local synthetic gates passed: no instrument attribution without
valid reference evidence, no product/batch attribution from one unverified
instrument, 1.23% clean attributed false alerts against the <=5% gate, and
92% eligible persistent-drift recall against the >=80% gate. Deterministic
unit and replay tests passed. This is **not** full Phase 3 acceptance under
the architecture's broader end-to-end evaluation: the case scorer uses
session-level synthetic arrays rather than warehouse-derived cohorts, the
Phase 1 simulator has no automated certificate import into PostgreSQL,
and the evaluation does not yet measure non-normal tails, autocorrelation,
certificate artefact bias, or bootstrap interval coverage. The project owner
must review these limits before accepting Phase 3; no Phase 4 work began.

## Files changed and decisions

- Simulator and verifier: `services/simulator/simulator.py`, `scripts/verify_dataset.py`.
- Edge, stream and contracts: `services/edge/{vendors,collector,__main__}.py`,
  `services/stream/normalize.py`, and both raw/normalized v1 JSON Schemas.
- Analysis: `services/analysis/{improved,evaluate_remediation,diagnose,warehouse}.py`.
- Tests: `tests/{test_reference_simulator,test_improved_analysis,
  test_remediation_evaluation,test_reference_integration}.py`.
- Documentation: `docs/{ARCHITECTURE,CONTRACTS,IMPLEMENTATION,EVALUATION,
  INGESTION,PHASE3_ANALYSIS,PHASE3_REPORT,PHASE3_FREEZE,
  PHASE3_REMEDIATION}.md`.

No database table changed: the preexisting reference certificate table and
ClickHouse reference ID columns meet this phase's storage needs. Generated
datasets and scored case artifacts remain Git-ignored under `data/phase3`.

## Tests actually executed

| Check | Result |
| --- | --- |
| Final fast suite, `python -m pytest -q -p no:cacheprovider` | **45 passed, 7 skipped** in 6.68 seconds; skips require explicit live-integration opt-in. |
| Reference Kafka/Spark/ClickHouse integration | **1 passed** in 18.70 seconds; valid reference reached canonical warehouse and invalid context was quarantined. |
| Phase 3 canonical/conflict integration | **1 passed** in 6.26 seconds. |
| Phase 2 fault regression | **1 passed** in 81.10 seconds. |
| Phase 1 isolated migration suite | **4 passed** in 21.07 seconds; main Compose stack was restored healthy. |
| Frozen final evaluation | **2,187 cases per method**; source hashes matched the freeze. |

The accepted Phase 1 million-event generation artifact was preserved, not
regenerated. A million-event reference-enabled generation and streaming
throughput run was not executed; no throughput claim is made.

## Reproduction commands

From `<LOCAL_PROJECT>` in PowerShell, with `.env` populated and Docker Desktop
running:

```powershell
$env:PATH = "$(Join-Path $env:LOCALAPPDATA 'Programs\DockerDesktop\resources\bin');$env:PATH"
docker compose up -d --wait
<LOCAL_PROJECT>\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider
<LOCAL_PROJECT>\.venv\Scripts\python.exe -m services.analysis.diagnose --output data\phase3\drift_diagnostics_repro.json
<LOCAL_PROJECT>\.venv\Scripts\python.exe -m services.analysis.evaluate_remediation --split development --output data\phase3\remediation_development_repro.json
<LOCAL_PROJECT>\.venv\Scripts\python.exe -m services.analysis.evaluate_remediation --split tuning --output data\phase3\remediation_tuning_repro.json
<LOCAL_PROJECT>\.venv\Scripts\python.exe -m services.analysis.evaluate_remediation --split final --output data\phase3\remediation_final_repro.json
$env:OPTITRACE_DOCKER = Join-Path (Join-Path $env:LOCALAPPDATA 'Programs\DockerDesktop\resources\bin') 'docker.exe'
$env:OPTITRACE_REFERENCE_INTEGRATION = '1'
<LOCAL_PROJECT>\.venv\Scripts\python.exe -m pytest -q tests\test_reference_integration.py -p no:cacheprovider
Remove-Item Env:OPTITRACE_REFERENCE_INTEGRATION
$env:OPTITRACE_PHASE3_INTEGRATION = '1'
<LOCAL_PROJECT>\.venv\Scripts\python.exe -m pytest -q tests\test_analysis_integration.py -p no:cacheprovider
Remove-Item Env:OPTITRACE_PHASE3_INTEGRATION
$env:OPTITRACE_PHASE2_INTEGRATION = '1'
<LOCAL_PROJECT>\.venv\Scripts\python.exe -m pytest -q tests\test_phase2_integration.py -p no:cacheprovider
Remove-Item Env:OPTITRACE_PHASE2_INTEGRATION
docker compose stop
try {
    $env:OPTITRACE_INTEGRATION = '1'
    <LOCAL_PROJECT>\.venv\Scripts\python.exe -m pytest -q tests\test_migrations_integration.py -p no:cacheprovider
} finally {
    Remove-Item Env:OPTITRACE_INTEGRATION -ErrorAction SilentlyContinue
    docker compose up -d --wait
}
```

For a reference-enabled simulator fixture, copy `configs/demo.json` to a new
config and add `"reference_every_days": 1`, then run the simulator with
fresh `--operational-dir` and `--truth-dir` paths and verify it with
`python -m scripts.verify_dataset`.

## Interview concepts

- Why reference readings see instrument drift while a defective batch does
  not change a certified artefact's nominal value.
- Why certificate expiry excludes attribution without invalidating the raw
  observation, and how that differs from ingestion validation.
- Why CUSUM/EWMA screen for deviations, matched-peer trends corroborate them,
  and peer-only signals without a reference must abstain from attribution.
- How trend inflates raw variance, and why detrending avoids a false
  increased-noise conclusion.
- Why eligible persistent-case recall must be reported alongside all-case
  recall, sparse-cadence abstentions and censored detection delays.


## Final acceptance supplement

[PHASE3_ACCEPTANCE.md](PHASE3_ACCEPTANCE.md) records the frozen final-set acceptance audit and the warehouse-derived cohort evaluation. The reference event revision required no new reference storage table; the later cohort evaluation did add the compatible ClickHouse 003 canonical analysis view for operator and environment context. All remediation results remain unchanged.

