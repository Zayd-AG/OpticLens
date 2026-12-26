"""Kafka Structured Streaming job with replay-safe ClickHouse attempt writes."""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path

from pyspark.sql import SparkSession

from services.edge.vendors import canonical_json
from services.stream.normalize import normalize, raw_validator
from services.stream.sink import write_clickhouse

LOGGER = logging.getLogger("optitrace.stream")


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    bootstrap = os.environ.get("KAFKA_BOOTSTRAP", "kafka:9092")
    raw_topic = os.environ.get("RAW_TOPIC", "measurements.raw.v1")
    checkpoint = os.environ["SPARK_CHECKPOINT_DIR"]
    clickhouse_url = os.environ["CLICKHOUSE_URL"].rstrip("/")
    ch_user = os.environ["CLICKHOUSE_USER"]
    ch_password = os.environ["CLICKHOUSE_PASSWORD"]
    validator = raw_validator(Path("/opt/optitrace/contracts"))
    spark = (SparkSession.builder.appName("OptiTraceIngestion")
             .config("spark.sql.session.timeZone", "UTC")
             .config("spark.sql.shuffle.partitions", "2").getOrCreate())
    spark.sparkContext.setLogLevel("WARN")
    source = (spark.readStream.format("kafka")
              .option("kafka.bootstrap.servers", bootstrap)
              .option("subscribe", raw_topic)
              .option("startingOffsets", "earliest")
              .option("failOnDataLoss", "true")
              .option("includeHeaders", "true")
              .option("maxOffsetsPerTrigger", os.environ.get("MAX_OFFSETS_PER_TRIGGER", "1000"))
              .load())

    def process_batch(batch, batch_id: int) -> None:
        rows: list[dict] = []
        outputs: dict[str, list[tuple[str, str]]] = {
            "measurements.normalized.v1": [], "measurements.invalid.v1": [],
        }
        for item in batch.select("key", "value", "topic", "partition", "offset", "timestamp", "headers").toLocalIterator():
            row, topic, derived = normalize(bytes(item.value) if item.value is not None else None,
                                            bytes(item.key) if item.key is not None else None,
                                            item.topic, item.partition, item.offset, item.timestamp,
                                            validator, [(h.key, bytes(h.value) if h.value is not None else b"")
                                                        for h in (item.headers or [])])
            rows.append(row)
            key = row["instrument_id"] or row["attempt_id"]
            outputs[topic].append((key, canonical_json(derived).decode("utf-8")))
        write_clickhouse(rows, clickhouse_url, ch_user, ch_password)
        if os.environ.get("OPTITRACE_TEST_CRASH_AFTER_CH") == "1" and rows:
            # Real process failure after the external sink accepted the batch but before checkpoint commit.
            os._exit(43)
        # These two Kafka writes are at least once. The deterministic event_id is the consumer dedup key.
        for topic, values in outputs.items():
            if values:
                spark.createDataFrame(values, ["key", "value"]).write.format("kafka") \
                    .option("kafka.bootstrap.servers", bootstrap).option("topic", topic).save()
        LOGGER.info(json.dumps({"event": "microbatch_committed", "batch_id": batch_id,
                                "attempts": len(rows), "valid": len(outputs["measurements.normalized.v1"]),
                                "invalid": len(outputs["measurements.invalid.v1"])}))

    writer = source.writeStream.foreachBatch(process_batch).option("checkpointLocation", checkpoint)
    if os.environ.get("STREAM_ONCE") == "1":
        query = writer.trigger(availableNow=True).start()
    else:
        query = writer.trigger(processingTime="5 seconds").start()
    query.awaitTermination()


if __name__ == "__main__":
    main()
