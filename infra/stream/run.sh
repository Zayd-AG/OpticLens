#!/usr/bin/env bash
set -euo pipefail
exec /opt/spark/bin/spark-submit \
  --master 'local[2]' \
  --packages org.apache.spark:spark-sql-kafka-0-10_2.12:3.5.10 \
  --conf spark.jars.ivy=/opt/optitrace/ivy \
  --conf spark.driver.memory=1g \
  --conf spark.sql.session.timeZone=UTC \
  /opt/optitrace/services/stream/job.py
