# Phase 8 release preparation — owner review

**Status:** Phase 8 and the narrow matched-part correction were accepted by the owner for the synthetic MVP. The owner authorized the private release milestone and Phase 8B publication subject to final privacy, license, security and correctness gates. Accepted starting point: `ad114519dab02f651b603e069b298a2f761e8c3a`. This report preserves the pre-acceptance findings below; publication outcomes belong in the Phase 8B addendum. The private history, original backup, frozen evaluations and original Phase 5 archive must remain preserved. This is a synthetic local-first portfolio system, not a real factory release.

## Release changes and approved defect

- Rewrote the README as a technical project entry with architecture, honest measured results, limitations, instructions and the six actual release-demo images. Added a release architecture map and identity vocabulary to [architecture](ARCHITECTURE.md).
- Added [clean installation](CLEAN_INSTALL.md), [release walkthrough](RELEASE_DEMO.md), and [portfolio/interview material](PORTFOLIO_SUMMARY.md). Public-facing application branding says OpticLens; internal OptiTrace identifiers remain to avoid risky renaming.
- Added an isolated small synthetic ingestion and workflow example: `scripts/release_demo.py`, `scripts/release_demo_workflow.py`, and `web/e2e/release_demo.spec.ts`. It uses fresh test-only Kafka topic/checkpoint and guards the isolated PostgreSQL/ClickHouse/Kafka ports. The original demo stack and frozen datasets were not reset.
- **Confirmed release-blocking agreement defect:** the analytics UI derived a default peer by replacing `-PRIMARY` in the serial. For a serial without that suffix, it selected the same canonical instrument. The API also accepted identical instrument and peer UUIDs, so 60 self-matched readings appeared as perfect agreement (mean difference 0, Pearson r 1). With explicit owner approval, the UI now selects only a different canonical instrument in the same factory, and the API returns `insufficient_peer` before querying when IDs are identical. The single-station view now displays insufficient evidence. Distinct-peer comparisons retain the existing same-factory, matching product, one-hour time gap, three-pair minimum and cohort bound. Backend, component and browser regressions cover the corrected behavior.
- **Historical impact:** the defect affected the Phase 8 single-instrument analytics screenshot and could affect any prior dashboard agreement claim for a self-selected peer. The screenshot was replaced with a fresh, actual capture. The frozen Phase 3 function evaluation, Phase 4 model evaluation and Phase 7B persisted-job evaluation do not call the dashboard agreement endpoint or this UI selection; their reported accuracy values are not recomputed or reinterpreted. This is code-path scope evidence, not a rerun of frozen evaluations. Existing dashboard screenshots and statistical labels remain historical artifacts, not validated proof of station agreement.

## Demonstration evidence

The clean isolated source export installed Python dependencies with `pip install -e '.[test,ingest,api]'`, installed 266 frontend packages with `npm ci`, started isolated Compose PostgreSQL/ClickHouse/Kafka, and applied 11 ordered PostgreSQL and five ClickHouse migrations. On the controlled fixture:

| Check | Actual result |
| --- | ---: |
| SQLite outbox pending while offline / acknowledged on replay | 120 / 120 |
| Registered source aliases to one canonical instrument | 3 |
| Locally quarantined invalid source rows | 1 |
| ClickHouse attempt rows / invalid rows / canonical readings | 122 / 1 / 120 |
| Scheduled worker scan candidates / inconclusive reports / cited IDs | 1 / 1 / 8 |
| Persisted deterministic job / cause / supporting evidence | succeeded / instrument bias / 2 |
| Hybrid model-unavailable result | explicit deterministic fallback |
| Duplicate proposal / unauthorized approval / authorized approval / repeated approval | same task ID / 403 / 200 / 409 |

The actual worker log recorded `completed`, one candidate and one created review. These outputs are preserved in the private Phase 8 scratch run (`demo_result.json`, `workflow_result.json`, `worker.log`); the scripts reproduce them on a fresh isolated stack. The static example uses one instrument and intentionally cannot show matched-station agreement. The model-outage test verifies fallback, not live Qwen inference.

### Screenshot inventory

All six screenshots were recaptured with the corrected UI through Playwright against the isolated API. `screenshots/phase8/SHA256SUMS.txt` records their SHA-256 values; PNG inspection found no text, EXIF or XMP metadata chunks.

| View | File |
| --- | --- |
| Operations overview | [01-overview.png](screenshots/phase8/01-overview.png) |
| Instrument detail | [02-instruments.png](screenshots/phase8/02-instruments.png) |
| Statistical analytics; no self-peer | [03-analytics.png](screenshots/phase8/03-analytics.png) |
| Investigation and cited evidence | [04-investigations.png](screenshots/phase8/04-investigations.png) |
| Ingestion health | [05-ingestion.png](screenshots/phase8/05-ingestion.png) |
| Calibration and maintenance | [06-maintenance.png](screenshots/phase8/06-maintenance.png) |

## Verified metric inventory and unfavorable results

The README cites measured artifacts, not current production guarantees: Phase 6 staged 1,000,000/1,000,000 canonical readings with zero duplicate canonical IDs; Phase 7B mixed-route API p95 11,351.662 to 1,298.607 ms (88.6% lower) at concurrency 16 on the same isolated direct-load warehouse; corrected million-ID API run 60/60 functional responses; 45/45 independent identity checks; 40/40 fault-tested jobs with one persisted result each; 16 concurrent proposals to one task; experimental Phase 3 observable persistent-drift recall 46/50 (92%) versus overall drift recall 70/243; separate benchmark-only Spark offset-cap stage 133.163 to 52.141 s (2.554×), **not deployed**. Exact conditions and links are in [README](../README.md) and prior phase reports. The current Phase 8 Python suite has 172 passed and 19 skipped, superseding 170 passed only as a test count; it is not a new statistical evaluation.

Operational investigation evaluation: 162 completed jobs, 67/162 exact-label accuracy (41.36%), 49/64 correct when classified (76.56%), 64/162 classification coverage (39.51%), 98/162 abstention (60.49%), and 6/18 overall instrument-drift recall (33.33%). The 67 correct includes 18 correct abstentions. The scanner flagged 69/126 known-fault and 2/18 clean cases, and aborts a whole scan above 500 candidate cohorts. Forecasting missed 14/27 eligible crossings and abstained on 56/120; the failed change-point detector remains excluded. Independent LLM accuracy gain was not demonstrated. Phase 3's 92% applies to a different experimental method and selected observable subset, not the operational worker. The [operational evaluation](PHASE7_REMEDIATION.md) and [Phase 7C verification](PHASE7C_VERIFICATION.md) preserve definitions and confusion matrices.

## Local validation

| Check | Result |
| --- | --- |
| Agreement API focused tests | 16 passed |
| Real isolated registry self-peer API request in a fresh application process | HTTP 200, `insufficient_peer`, zero pairs, no result |
| Full Python suite in clean export | 172 passed, 19 skipped, one Starlette/httpx deprecation warning |
| Frontend TypeScript / ESLint | passed / passed |
| Component tests | 5 passed |
| Vite production build | passed, 1,580 modules transformed |
| Isolated browser release workflow | 1 passed; six real views recaptured and single-station insufficient-evidence asserted |
| Phase 3/4 original acceptance manifest | 22/25 present in canonical repository and matching; remaining 3/3 raw Phase 4 result files match their recorded hashes in the preserved original backup |
| Phase 7B.2 artifact manifest | 9/9 match |
| Tracked frozen `data/` and `docs/integrity/` | no Git diff |

The 19 main-suite skips are infrastructure gated. Earlier Phase 7C ran 12 separately and left seven demo-dependent cases unrerun; this release check did not repeat those 19. The browser's default Edge launch initially failed in the restricted test sandbox; a temporary scratch-only Playwright configuration used an installed Chromium headless executable and the isolated host stack. That run passed. No hosted GitHub Actions run is claimed. Existing `.github/workflows/phase1.yml` is prepared for a first hosted Python/Compose/frontend run; hosted results and runner resource behavior remain unknown. The clean demonstration's resource peak was not measured; the 1M benchmark used a 34 GB RAM host and is not a small-demo requirement.

## Publication privacy and proposed history

All five private commits include a personal commit email and must remain private. The owner supplied a verified GitHub noreply address for public commits; it is intentionally omitted from this publication candidate. Noreply configuration cannot remove metadata from existing commits. The proposed publication copy is a sanitized derivative with no private `.git` directory; it contains 340 copied project files plus a generated scan manifest. Four path-bearing frozen Phase 6 JSON results and 14 path-bearing documents were redacted in the derivative. See [publication sanitization manifest](PUBLICATION_SANITIZATION_MANIFEST.json) for every original and derivative SHA-256 and redaction count. Numeric leaves of all four JSON artifacts were compared and match. Private originals and their manifests were not edited. Three large raw Phase 4 result files are absent from the canonical Git checkout but 3/3 match their recorded hashes in the private backup; do not silently claim they are in the public copy.

Five genuine accepted private source states (`0ffde8b`, `0fcc1bb`, `099302d`, `5ad2df9`, `ad11451`) were exported to separate **uncommitted** sanitized stage trees for review. They contain respectively 153, 265, 266, 266 and 323 files. A dedicated Gitleaks 8.30.1 directory scan found 1, 5, 5, 5 and 7 generic-key pattern matches in those stages; the current derivative has seven. Manual line review identified an empty `.env.example` API-key setting, a synthetic integration-test token, and SHA-256 digest fields in integrity manifests as the seven current matches. No actionable credential was found in the scanned trees. A generic pattern scan found no remaining Windows home/project paths or common personal email patterns in the current derivative. Screenshot metadata was checked separately. **No public Git commit history exists yet**, so a literal `gitleaks git` scan of the complete public history cannot be completed until the owner accepts and authorizes creating it. That scan, author/committer verification, and final diff review remain publication gates.

The recommended public lineage is labeled “sanitized derivative imported after private development”: an initial genuine sanitized Phase 5 source state, then sanitized Phase 5B/6, the two genuine audit milestones, accepted 7B/7C, and an eventual owner-accepted Phase 8 release commit. Do not backdate or imply that these public commits were created during the original phases. Exclude actual `.env`, databases/volumes, model weights, large generated datasets, `node_modules`, virtual environments, builds and scratch runs. Publish small reproducible summaries and scripts; use private SHA-256 references for excluded raw evidence. The current copy and scan outputs are private owner-review preparation only.

## Dependencies, license and remaining gates

The current isolated frontend `npm audit` reported **zero** vulnerabilities; `pip-audit` after updating the *isolated test virtualenv's pip* to 26.3.1 reported **no known vulnerabilities**. An initial pip-audit scan had flagged two advisories in pip 26.1.2, not application libraries. These point-in-time advisory checks cover installed versions, not all future or container vulnerabilities. Direct npm packages advertise MIT, Apache-2.0 or ISC. Direct Python metadata reports MIT, BSD-3-Clause, Apache classification for `confluent-kafka`, and LGPL-3.0-only for `psycopg`/`psycopg-binary`; transitive dependencies and redistribution obligations need review.

The owner selected **MIT** for the project source. The checked-in ownership and direct-dependency review found no conflict for a source-only release; dependencies retain their own licenses. `LICENSE` and [dependency review](DEPENDENCY_LICENSE_REVIEW.md) record the decision and the distribution limits. The earlier Apache-2.0 recommendation is retained here as the historical alternative, not the selected license. References: [MIT](https://choosealicense.com/licenses/mit/), [Psycopg license](https://github.com/psycopg/psycopg/blob/master/LICENSE.txt), [GitHub noreply guidance](https://docs.github.com/en/account-and-profile/concepts/email-addresses).

Phase 8B publication is authorized only after the final sanitized derivative, public commit identities, full Git-history secret scan, screenshots and tracked artifact integrity pass review. Hosted CI must be monitored after publication and reported accurately. Real manufacturing validation, scanner completeness, model value, forecast reliability and production hardening remain outside this release scope. No unrelated application features or statistical tuning were added.

### Publication procedure authorized for Phase 8B

```powershell
# In a new, reviewed sanitized publication directory only:
git init
git config user.name 'OWNER-APPROVED PUBLIC NAME'
git config user.email 'OWNER-VERIFIED-GITHUB-NOREPLY'
# Import each reviewed genuine sanitized stage and commit with current dates.
git add -A
git diff --cached --check
git commit -m 'docs(release): prepare OpticLens documentation, demonstration and reproducible setup'
gitleaks git . --redact --report-format json --report-path public-history-scan.json
git log --format='%h %an <%ae> %cn <%ce> %s'
git status --short
# Only after the full sanitized-history checks pass: create the GitHub repository and push.
```

The commands are an outline of the required local checks. The owner's Phase 8B authorization permits publication only if the release gates pass; no force-push or overwrite is permitted.
