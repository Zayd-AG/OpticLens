# Clean local installation

This procedure was verified from an isolated source export on Windows with Python 3.13, Node.js, Docker Desktop/Compose v2, PostgreSQL, ClickHouse and Kafka. It uses synthetic data and does not require a paid model API. Allow several GB of free disk and memory for the three containers; the 1M benchmark is a separate, much heavier workload. The optional Qwen3 14B model needs substantially more RAM or VRAM.

## Source and dependencies

From the repository root in PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e '.[test,ingest,api]'
cd web
npm ci
cd ..
```

Keep credentials in a private `.env` or process environment; `.env.example` is a template. Use distinct local passwords. For the release demo, choose the isolated Compose project and the loopback ports below. The `infra/isolated/isolated.env.example` values protect throwaway synthetic data only; replace them for a longer-lived installation.

```powershell
$env:COMPOSE_PROJECT_NAME='opticlens_phase8_demo'
$env:COMPOSE_FILE='compose.yaml;infra/isolated/compose.override.yaml'
$env:COMPOSE_ENV_FILES='infra/isolated/isolated.env.example'
Get-Content infra/isolated/isolated.env.example | Where-Object { $_ -match '^[A-Z_]+=' } | ForEach-Object {
  $name,$value = $_ -split '=',2
  [Environment]::SetEnvironmentVariable($name,$value,'Process')
}
docker volume create optitrace_isolated_ivy
docker compose --env-file infra/isolated/isolated.env.example up -d --wait postgres clickhouse kafka
.\scripts\migrate.ps1
```

If your Compose version does not honor `COMPOSE_FILE` or `COMPOSE_ENV_FILES`, supply `-p opticlens_phase8_demo -f compose.yaml -f infra/isolated/compose.override.yaml --env-file infra/isolated/isolated.env.example` explicitly to each `docker compose` invocation in the migration script. Migration order is filename order: PostgreSQL 001–011, ClickHouse 001–005, then the raw Kafka topic. Linux/WSL2 users can use `scripts/migrate.sh` with the same Compose project and files; the semicolon in `COMPOSE_FILE` is Windows-specific, so use a colon on Linux.

## Demo and services

```powershell
$env:OPTITRACE_POSTGRES_DSN="postgresql://$($env:POSTGRES_USER):$($env:POSTGRES_PASSWORD)@127.0.0.1:15432/phase7b"
$env:OPTITRACE_CLICKHOUSE_URL='http://127.0.0.1:18123/'
$env:OPTICLENS_DEMO_KAFKA='localhost:29092'
$env:OPTICLENS_RELEASE_DEMO='1'
$env:OPTITRACE_PHASE7B_ISOLATED='1'
$env:OPTITRACE_API_TOKEN='choose-a-private-local-token'
$env:OPTITRACE_API_ROLES='viewer,investigator,maintainer'
$env:OPTITRACE_API_FACTORY_IDS='' # set to the demo factory UUID for scoped access
.\.venv\Scripts\python.exe -m scripts.release_demo --output-dir .\release-demo-output
.\.venv\Scripts\python.exe -m scripts.release_demo_workflow --output-dir .\release-demo-output
```

`release_demo.py --help` lists its arguments. The workflow script runs a temporary worker, waits for scheduled screening, creates and completes an investigation, checks the explicit model-outage fallback and exercises human approval. Its fixed IDs and measured counts are in `demo_result.json` and `workflow_result.json` in the chosen output directory. The scripts guard the isolated ports and project. Use a fresh isolated stack for repeated runs because identity and approval records are durable; never reset the accepted demo volumes to rerun this example.

Start the ordinary services in separate terminals after setting the same environment variables:

```powershell
.\.venv\Scripts\python.exe -m uvicorn services.api.app:app --host 127.0.0.1 --port 8000
.\.venv\Scripts\python.exe -m scripts.serve_worker
cd web
$env:OPTITRACE_VITE_API_TARGET='http://127.0.0.1:8000'
npm run dev
```

Open the Vite address printed in the terminal and enter the configured bearer token. The application has local bearer roles, not enterprise identity management. The worker is needed for scheduled screening and durable investigations; API browsing remains possible if Ollama is absent. For optional local inference, install Ollama separately, pull an authorized model such as `qwen3:14b`, and set `OPTITRACE_MODEL_PROVIDER=ollama`, `OPTITRACE_MODEL_ENDPOINT=http://127.0.0.1:11434/api/chat`, model name and token/time limits from `.env.example`. Bind Ollama to loopback only. Invalid model annotations are explicitly labeled as deterministic fallback.

## Verification and troubleshooting

```powershell
.\.venv\Scripts\python.exe -m pytest -q
cd web
npm run typecheck
npm run lint
npm test
npm run build
```

The main Python suite intentionally skips infrastructure-gated tests; run them only with an isolated stack and the documented guards. Check `docker compose ps`, the API `/health`, `worker.log`, and the output JSON before diagnosing a blank dashboard. Use the exact isolated ports above; a port collision can reach the preserved demo or another service. ClickHouse unavailable produces bounded API failures rather than fabricated analytics. An empty time window or a single station can correctly show insufficient evidence. The browser release test requires a running isolated API/Vite pair and `OPTICLENS_DEMO_*` environment values; see [release demo](RELEASE_DEMO.md).
