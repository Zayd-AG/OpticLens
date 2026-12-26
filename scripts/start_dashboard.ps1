param([switch]$NoSeed)
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
Set-Location $root
if (Test-Path '.env') {
  Get-Content '.env' | ForEach-Object {
    if ($_ -match '^([A-Z][A-Z0-9_]*)=(.*)$') {
      $name = $Matches[1]
      if (-not [Environment]::GetEnvironmentVariable($name, 'Process')) {
        [Environment]::SetEnvironmentVariable($name, $Matches[2].Trim('"'), 'Process')
      }
    }
  }
}
if (-not $env:OPTITRACE_API_TOKEN) {
  throw 'Set OPTITRACE_API_TOKEN in the process environment or .env before starting the dashboard.'
}
foreach ($port in @(8000, 5173)) {
  if (Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue) {
    throw "Port $port is already in use. Stop the existing dashboard before starting another instance."
  }
}
if (-not $env:OPTITRACE_POSTGRES_DSN) {
  $user = [Uri]::EscapeDataString($env:POSTGRES_USER)
  $password = [Uri]::EscapeDataString($env:POSTGRES_PASSWORD)
  $database = [Uri]::EscapeDataString($env:POSTGRES_DB)
  $env:OPTITRACE_POSTGRES_DSN = "postgresql://${user}:${password}@127.0.0.1:5432/$database"
}
if (-not $env:OPTITRACE_CLICKHOUSE_URL) { $env:OPTITRACE_CLICKHOUSE_URL = 'http://127.0.0.1:8123/' }
if (-not $env:OPTITRACE_MODEL_PROVIDER) { $env:OPTITRACE_MODEL_PROVIDER = 'ollama' }
if (-not $env:OPTITRACE_MODEL_NAME) { $env:OPTITRACE_MODEL_NAME = 'qwen3:14b' }
if (-not $env:OPTITRACE_MODEL_ENDPOINT) { $env:OPTITRACE_MODEL_ENDPOINT = 'http://127.0.0.1:11434/api/chat' }
docker compose up -d postgres clickhouse kafka
docker compose exec -T postgres sh -c 'psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" -f /migrations/005_dashboard_jobs.sql'
docker compose exec -T postgres sh -c 'psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" -f /migrations/006_quality_operations.sql'
docker compose exec -T clickhouse sh -c 'clickhouse-client --user "$CLICKHOUSE_USER" --password "$CLICKHOUSE_PASSWORD" --multiquery < /migrations/004_quality_context.sql'
if (-not $NoSeed) { & '.\.venv\Scripts\python.exe' 'scripts\seed_dashboard.py' }
$api = Start-Process -FilePath (Join-Path $root '.venv\Scripts\python.exe') -ArgumentList '-m','scripts.serve_api' -WorkingDirectory $root -WindowStyle Hidden -PassThru
$worker = Start-Process -FilePath (Join-Path $root '.venv\Scripts\python.exe') -ArgumentList '-m','scripts.serve_worker' -WorkingDirectory $root -WindowStyle Hidden -PassThru
$web = Start-Process -FilePath 'npm.cmd' -ArgumentList 'run','dev','--','--host','127.0.0.1','--strictPort' -WorkingDirectory (Join-Path $root 'web') -WindowStyle Hidden -PassThru
"API PID: $($api.Id); worker PID: $($worker.Id); web PID: $($web.Id)"
'Dashboard: http://127.0.0.1:5173 (enter the configured API token)'
