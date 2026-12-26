$ErrorActionPreference = 'Stop'
Set-Location (Resolve-Path (Join-Path $PSScriptRoot '..'))
docker compose exec -T clickhouse sh -c 'clickhouse-client --user "$CLICKHOUSE_USER" --password "$CLICKHOUSE_PASSWORD" --multiquery < /migrations/002_ingestion.sql'
if ($LASTEXITCODE -ne 0) { throw 'ClickHouse ingestion migration failed' }
foreach ($item in @(@('measurements.normalized.v1','24'),@('measurements.invalid.v1','12'),@('measurements.alert.v1','6'))) {
    docker compose exec -T kafka /opt/kafka/bin/kafka-topics.sh --bootstrap-server kafka:9092 --create --if-not-exists --topic $item[0] --partitions $item[1] --replication-factor 1
    if ($LASTEXITCODE -ne 0) { throw "Kafka topic creation failed: $($item[0])" }
}
