# Phase 3 final acceptance review — synthetic MVP

**Status: accepted for the local synthetic MVP.** The project owner authorized
proceeding to Phase 4 if the checks below passed. This acceptance is limited
to the stated synthetic design and local warehouse behavior. It is not a
claim of real manufacturing validation, production deployment, or general
fault tolerance.

## 1. Eligibility was fixed independently of outcomes

`PHASE3_FREEZE.md` recorded the eligibility rule before the final split was
run. Persistent, observable drift requires injected magnitude >=0.25,
onset <=6, reference cadence <=2, a valid certificate and at least eight
current reference readings. The magnitude/onset terms identify the test
population; the certificate and reading-count terms are observable. The
predicate uses no predicted label, alarm, confidence score or detection time.
The acceptance unit test changes a prediction while holding those inputs
fixed and confirms eligibility count is unchanged. The audit independently
recomputed **50 eligible drift cases** from the preserved truth and
operational counts. The all-case denominator of 243 drift cases is reported
alongside the eligible subset.

The frozen algorithm source SHA-256 and evaluation source SHA-256 in the final
artifact match `PHASE3_FREEZE.md`. The previously inspected seeds remain
development evidence; no parameter was tuned against final seeds 5101, 5209
or 5303.

## 2. Original and revised methods used the same final data

For each of 2,187 final cases, the scorer generated one operational evidence
object, then called the original baseline, improved method with references
withheld, and improved method with references available. The warehouse replay
serialized those same observations into 421,174 attempt-ledger rows. An
additive `canonical_analysis_v1` view applies global ID/hash/status conflict
checks before cohort filters and exposes operator and temperature context.
The warehouse reader reconstructed references, matched parts, independent
batch rechecks, operator pairs and environmental regression inputs solely
from canonical rows plus operational certificate metadata. Truth was opened
in a separate scoring step **after** decisions were saved.

The warehouse run returned exactly 421,174 canonical fixture rows. Its
per-case predictions matched the direct final run for all **2,187/2,187**
cases, with **zero mismatches**. All three complete aggregate result objects
matched, including every confusion-matrix cell, class metric, false-alert
rate, abstention rate, eligibility result, magnitude/cadence stratum and
detection-delay summary. The original final artifact was retained unchanged.
The additive view's duplicate/conflict behavior passed a separate live test.

## 3. Final performance and coverage

| Metric | Original | Improved, no references | Improved, references |
| --- | ---: | ---: | ---: |
| Overall drift recall | 30/243 (12.35%) | 0/243 (0%) | 70/243 (28.81%) |
| Observable persistent-drift recall | 30/50 (60%) | 0/50 (0%) | **46/50 (92%)** |
| Observable subset coverage of all drift cases | 50/243 (20.58%) | 50/243 (20.58%) | 50/243 (20.58%) |
| Overall abstention rate | 63.88% | 100% | 62.55% |
| Classification coverage (non-abstaining cases) | 36.12% | 0% | 37.45% |
| Clean attributed false-alert rate | 3/243 (1.23%) | 0/243 (0%) | 3/243 (1.23%) |
| Drift anomaly screening recall | 33.33% | 81.89% candidate only | 86.01% |
| Drift delay among detections | 8.30 sessions; 210 censored | no attributed detection | 7.70 sessions; 173 censored |

The no-reference method deliberately abstains from root-cause attribution.
It still flagged 199/243 drift cases as peer-based candidates and 2/243 clean
cases as candidates. Those candidates are not counted as attributed alerts.
Sparse/expired reference cases remain in every overall denominator. The
complete per-class precision/recall, three 9×9 confusion matrices and
performance by magnitude and reference cadence are in the preserved
`remediation_final.json` and the matching `warehouse_score.json`.

## 4. Truth boundary

The audit scanned all **421,174** operational attempt rows, their embedded
source payloads and all case metadata. None contained truth labels, injected
cause, magnitude, onset, seed, or latent product quality fields. The hidden
truth file is in a disjoint directory. The canonical cohort
builder accepts only rows and certificate metadata and has no evaluation or
truth import. The numerical classifier functions contain no truth-file access.
The separate scorer joins truth to saved decisions after analysis. These
checks establish the boundary for this synthetic run; they do not substitute
for future deployment permissions or mount-isolation tests.

## 5. Checks, artifacts and limits

- Final fast suite: **48 passed, 7 skipped**. Skips are opt-in infrastructure
  tests; the relevant live tests were run separately.
- Additive canonical analysis view migration: applied successfully.
- Live duplicate/conflict fixture against the old and new canonical views:
  **1 passed** in 10.72 seconds.
- Previous remediation's reference ingestion, Phase 2 fault and Phase 1
  migration integration tests had passed; these components were not modified
  by this acceptance review. The main Compose services remained healthy.
- Acceptance audit: 2,187 cases, 421,174 rows, zero per-case mismatches,
  matching aggregate metrics, 50 outcome-independent eligible cases and no
  truth-like operational fields.

The full warehouse fixture was inserted directly into the ClickHouse attempt
ledger so this review isolates canonical cohort reads and deterministic
analysis. A separate live test already covered edge/Kafka/Spark ingestion of
reference events. This evaluation does not measure 421,174-event Kafka/Spark
throughput or replay beyond retention. Certificate metadata came from the
synthetic operational registry file; automated PostgreSQL import and
authorization checks remain to be built. Other remaining limitations are
synthetic normal-like session noise, only three independent seeds, no
real artefact bias, serial correlation or heavy-tail evaluation, no
bootstrap interval coverage study, no model of host/disk loss, and no
metrological conformance decision. The 92% recall is an eligible synthetic
result, while 28.81% is the honest all-case drift recall.

## Reproduce

From `<LOCAL_PROJECT>` with `.env` and Docker Desktop configured:

```powershell
$env:PATH = "$(Join-Path $env:LOCALAPPDATA 'Programs\DockerDesktop\resources\bin');$env:PATH"
./scripts/migrate_analysis.ps1
python -m pytest -q -p no:cacheprovider
$env:OPTITRACE_PHASE3_INTEGRATION = '1'
python -m pytest -q tests/test_analysis_integration.py -p no:cacheprovider
Remove-Item Env:OPTITRACE_PHASE3_INTEGRATION
python -m services.analysis.warehouse_acceptance generate --operational-dir data/phase3/warehouse_repro/operational --truth-dir data/phase3/warehouse_repro/restricted_truth
python -m services.analysis.warehouse_acceptance load --operational-dir data/phase3/warehouse_repro/operational --root .
python -m services.analysis.warehouse_acceptance analyze --operational-dir data/phase3/warehouse_repro/operational --root . --output data/phase3/warehouse_repro/warehouse_decisions.json
python -m services.analysis.warehouse_acceptance score --operational-dir data/phase3/warehouse_repro/operational --truth-dir data/phase3/warehouse_repro/restricted_truth --output data/phase3/warehouse_repro/warehouse_score.json
python -m services.analysis.acceptance_audit --operational-dir data/phase3/warehouse_repro/operational --truth-dir data/phase3/warehouse_repro/restricted_truth --decisions data/phase3/warehouse_repro/warehouse_decisions.json --warehouse-score data/phase3/warehouse_repro/warehouse_score.json --direct-score data/phase3/remediation_final.json --output data/phase3/warehouse_repro/acceptance_audit.json
```

Use fresh output directories. The warehouse load is replay-safe at the
canonical-query level; rerunning it adds physical attempts but does not
change canonical case counts. The three fixture files total about 510 MB,
so ensure local disk capacity before reproducing. The exact operational file
hashes and row counts are recorded in the generated manifest.


