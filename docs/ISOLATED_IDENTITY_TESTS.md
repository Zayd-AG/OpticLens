# Isolated identity and scan-outcome tests

These tests check the stable-content identity contract ([design](PHASE7B2_IDENTITY_DESIGN.md)) against real services. Each run starts its own containers with random names, ports and passwords, and removes them afterwards. They never contact the demo stack, and they write no files under `data/`.

Requirements: Docker running, and Python 3.13 with `python -m pip install -e ".[test,ingest,api]"`. Run every command from the repository root.

## Commands (PowerShell)

Identity rules, the canonical reader and scan outcomes, on ClickHouse and PostgreSQL. This takes about 30 seconds once the images are present:

```powershell
$env:OPTITRACE_ISOLATED_INTEGRATION='1'; $env:OPTITRACE_PHASE3_INTEGRATION='1'
python -m pytest -q tests/test_material_identity_integration.py tests/test_analysis_integration.py tests/test_anomaly_scan_status_integration.py
```

Add the Kafka and Spark checkpoint replay (about 30 seconds more):

```powershell
$env:OPTITRACE_ISOLATED_STREAM='1'
python -m pytest -q tests/test_material_identity_integration.py -k kafka
```

Clear the switches afterwards:

```powershell
Remove-Item Env:OPTITRACE_ISOLATED_INTEGRATION, Env:OPTITRACE_PHASE3_INTEGRATION, Env:OPTITRACE_ISOLATED_STREAM -ErrorAction SilentlyContinue
```

In Bash, put the same variables before the command, for example `OPTITRACE_ISOLATED_INTEGRATION=1 python -m pytest -q tests/test_material_identity_integration.py`.

The first replay run builds the Spark image if it is missing and downloads the Spark Kafka connector from Maven Central. The connector is cached in the Docker volume `optitrace_isolated_ivy`, which is kept between runs and holds no project data. Remove it with `docker volume rm optitrace_isolated_ivy`.

## What is covered

| Property | Expected |
| --- | --- |
| Recollection with a new collection time | One canonical measurement, all attempts kept |
| Repeated deliveries and a replayed batch | Unchanged result |
| Old and new hash versions of the same content | One canonical measurement |
| Mixed hash versions with a changed value | Conflict |
| A change to, or removal of, any material column | Conflict |
| A change to a material field held only in the raw payload | Conflict |
| Rejected delivery followed by a valid one | Conflict, by conservative design |
| Two instruments with otherwise identical source rows | Never merged |
| Kafka/Spark restart from the same checkpoint | No additional attempts |
| Completed, partly skipped, aborted and failed scans | Four different recorded outcomes |

CI runs the first command. The Spark replay is not in CI.

## Setup files for the earlier Phase 7B scripts

The Phase 7B and 7B.2 check scripts need `OPTITRACE_PHASE7B_OVERRIDE` and `OPTITRACE_PHASE7B_ENV`. The original files were never committed. [compose.override.yaml](../infra/isolated/compose.override.yaml) and [isolated.env.example](../infra/isolated/isolated.env.example) are equivalent replacements, not the originals.

Use a **separate copy of the repository**. `check_phase7b2_identity.py` overwrites `data/phase7b2/identity_real_stack.json`, which the 7B.2 manifest protects. The scripts also fix the Compose project name as `optitrace_phase7b`. If that project already exists on the machine, do not start this stack over it: its volumes hold earlier evidence and use different passwords.

```powershell
docker volume create optitrace_isolated_ivy
$env:OPTITRACE_PHASE7B_OVERRIDE="$PWD\infra\isolated\compose.override.yaml"; $env:OPTITRACE_PHASE7B_ENV="$PWD\infra\isolated\isolated.env.example"
$env:OPTITRACE_PHASE7B_ISOLATED='1'; $env:PYTHONPATH='.'
$env:OPTITRACE_POSTGRES_DSN='postgresql://phase7b:isolated-test-only@127.0.0.1:15432/phase7b'
$env:OPTITRACE_CLICKHOUSE_URL='http://127.0.0.1:18123'; $env:CLICKHOUSE_USER='phase7b'; $env:CLICKHOUSE_PASSWORD='isolated-test-only'
$env:COMPOSE_PROJECT_NAME='optitrace_phase7b'; $env:COMPOSE_FILE="compose.yaml;infra/isolated/compose.override.yaml"; $env:COMPOSE_ENV_FILES='infra/isolated/isolated.env.example'
docker compose up -d --wait postgres clickhouse kafka
.\scripts\migrate.ps1
python scripts/check_phase7b2_identity.py
```
