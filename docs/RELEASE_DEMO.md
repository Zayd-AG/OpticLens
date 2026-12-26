# OpticLens release demonstration

This is a small **synthetic** isolated demonstration, separate from frozen evaluations and the older accepted dashboard seed. Follow [clean installation](CLEAN_INSTALL.md) first. The script uses fixed instrument and reading patterns but a rounded recent UTC anchor and fresh Kafka topic so the worker's scheduled screening window includes the cohort. A new, empty output directory is required.

## Reproduce

In the isolated PowerShell environment from the install guide:

```powershell
$env:OPTICLENS_RELEASE_DEMO='1'
$env:OPTICLENS_DEMO_KAFKA='localhost:29092'
$env:OPTITRACE_POSTGRES_DSN="postgresql://$($env:POSTGRES_USER):$($env:POSTGRES_PASSWORD)@127.0.0.1:15432/phase7b"
$env:OPTITRACE_CLICKHOUSE_URL='http://127.0.0.1:18123/'
.\.venv\Scripts\python.exe -m scripts.release_demo --output-dir .\release-demo-output
.\.venv\Scripts\python.exe -m scripts.release_demo_workflow --output-dir .\release-demo-output
```

The second command launches a temporary investigation worker and waits for its scheduled scanner. It does not insert a pre-seeded anomaly report. It also creates a deterministic investigation and a hybrid investigation with the local model endpoint unavailable; the latter must be explicitly labeled as fallback. The resulting maintenance proposal is approved only through a human-role API request. The script checks unauthorized rejection and duplicate-action protection. It does not execute maintenance.

Expected measurements from the verified isolated run: 120 readings buffered while offline and acknowledged after replay, three aliases registered for one canonical instrument, one locally quarantined record, 122 Kafka warehouse attempts (including one repeat delivery and one malformed payload), one invalid warehouse attempt, and 120 canonical readings. The worker produced one scheduled review candidate with eight evidence IDs. These counts are assertions for this controlled fixture, not general pipeline reliability claims. See `demo_result.json`, `workflow_result.json` and `worker.log` in the selected output folder.

## Browser walkthrough (about 60–90 seconds)

1. **0–15 s: Operations overview.** Show the recent synthetic candidate, scanner completion status and ingestion freshness. The candidate is a review trigger, not an attributed cause.
2. **15–30 s: Instrument record.** Open `RELEASE-DEMO-01` and show the production step, certified-reference residuals and calibration history.
3. **30–45 s: Statistical analytics.** Explain the 40-reading stable baseline, control limits and subsequent alarm sequence. Point out that the single station has **insufficient peer evidence**; it cannot be compared with itself. Specification-based capability is also withheld without one effective specification for the whole window.
4. **45–65 s: Investigations.** Open the persisted report and its cited evidence. The operational root cause is deterministic. The hybrid job is visibly marked as deterministic fallback when local Ollama is unavailable.
5. **65–80 s: Ingestion health.** Reconcile attempts, invalid payload and canonical count. Explain that an attempt is not necessarily a new physical measurement.
6. **80–90 s: Maintenance.** Show the one proposed action, human approval state and audit history. The model cannot approve or execute it.

The six actual screenshots from this run are under `screenshots/phase8/`; `SHA256SUMS.txt` records their hashes. The analytics image was regenerated after the approved peer-selection correction. The Playwright script `web/e2e/release_demo.spec.ts` verifies the live single-station insufficient-evidence state and captures each view. It requires an isolated API and Vite instance plus `OPTICLENS_DEMO_TOKEN`, `OPTICLENS_DEMO_API_URL`, `OPTICLENS_DEMO_SCREENSHOT_DIR`, `PHASE7B_E2E_BASE_URL`, and a date window containing the generated anchor. Browser images are evidence of one local run, not factory validation.

If the local model is running, the hybrid result can differ; the core walkthrough does not require it. Keep API, Vite and Ollama bound to loopback. Never use the preserved original demo volumes for a release-demo reset.
