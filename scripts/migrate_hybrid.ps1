$ErrorActionPreference = 'Stop'
Set-Location (Resolve-Path (Join-Path $PSScriptRoot '..'))
docker compose exec -T postgres sh -c 'psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" -f /migrations/004_hybrid_agent_method.sql'
if ($LASTEXITCODE -ne 0) { throw 'Hybrid agent method migration failed' }
