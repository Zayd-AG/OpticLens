#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
for file in infra/postgres/migrations/*.sql; do
  docker compose exec -T postgres sh -c "psql -v ON_ERROR_STOP=1 -U \"\$POSTGRES_USER\" -d \"\$POSTGRES_DB\" -f /migrations/$(basename "$file")"
done
for file in infra/clickhouse/migrations/*.sql; do
  docker compose exec -T clickhouse sh -c "clickhouse-client --user \"\$CLICKHOUSE_USER\" --password \"\$CLICKHOUSE_PASSWORD\" --multiquery < /migrations/$(basename "$file")"
done
docker compose exec -T kafka /opt/kafka/bin/kafka-topics.sh --bootstrap-server kafka:9092 --create --if-not-exists --topic measurements.raw.v1 --partitions 24 --replication-factor 1

