$ErrorActionPreference = 'Stop'
Set-Location (Resolve-Path (Join-Path $PSScriptRoot '..'))
foreach ($file in (Get-ChildItem 'infra/postgres/migrations' -Filter '*.sql' | Sort-Object Name)) {
  $inside = 'psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" -f /migrations/' + $file.Name
  docker compose exec -T postgres sh -c $inside
  if ($LASTEXITCODE -ne 0) { throw "PostgreSQL migration failed: $($file.Name)" }
}
foreach ($file in (Get-ChildItem 'infra/clickhouse/migrations' -Filter '*.sql' | Sort-Object Name)) {
  $inside = 'clickhouse-client --user "$CLICKHOUSE_USER" --password "$CLICKHOUSE_PASSWORD" --multiquery < /migrations/' + $file.Name
  docker compose exec -T clickhouse sh -c $inside
  if ($LASTEXITCODE -ne 0) { throw "ClickHouse migration failed: $($file.Name)" }
}
docker compose exec -T kafka /opt/kafka/bin/kafka-topics.sh --bootstrap-server kafka:9092 --create --if-not-exists --topic measurements.raw.v1 --partitions 24 --replication-factor 1
if ($LASTEXITCODE -ne 0) { throw 'Kafka topic creation failed' }
