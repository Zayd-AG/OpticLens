$ErrorActionPreference = 'Stop'
Set-Location (Resolve-Path (Join-Path $PSScriptRoot '..'))
docker compose exec -T postgres sh -c 'psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" -f /migrations/001_core.sql'
if ($LASTEXITCODE -ne 0) { throw 'PostgreSQL migration failed' }
docker compose exec -T clickhouse sh -c 'clickhouse-client --user "$CLICKHOUSE_USER" --password "$CLICKHOUSE_PASSWORD" --multiquery < /migrations/001_measurements.sql'
if ($LASTEXITCODE -ne 0) { throw 'ClickHouse migration failed' }
docker compose exec -T kafka /opt/kafka/bin/kafka-topics.sh --bootstrap-server kafka:9092 --create --if-not-exists --topic measurements.raw.v1 --partitions 24 --replication-factor 1
if ($LASTEXITCODE -ne 0) { throw 'Kafka topic creation failed' }
