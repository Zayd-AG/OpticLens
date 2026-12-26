import json
import base64
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

import jsonschema

from services.edge.vendors import VENDOR_A, adapt, canonical_json
from services.stream.normalize import normalize, raw_validator
from services.stream.sink import clickhouse_row
from tests.test_edge import aster_record


class NormalizeTests(unittest.TestCase):
    def setUp(self):
        self.validator = raw_validator(Path("contracts"))
        self.event, _ = adapt(VENDOR_A, aster_record(), "2026-01-01T00:00:01.000000Z")
        self.raw = canonical_json(self.event)
        self.key = self.event["instrument_id"].encode()
        self.kafka_time = datetime(2026, 1, 1, 0, 0, 2, tzinfo=timezone.utc)

    def test_valid_normalized_and_replayed_identity(self):
        first, topic, derived = normalize(self.raw, self.key, "measurements.raw.v1", 2, 10,
                                          self.kafka_time, self.validator)
        second, second_topic, second_derived = normalize(self.raw, self.key, "measurements.raw.v1", 2, 11,
                                                         self.kafka_time + timedelta(seconds=1), self.validator)
        self.assertEqual(topic, second_topic)
        self.assertEqual(first["validation_status"], "valid")
        self.assertEqual(first["value_normalized"], "94.250000000")
        self.assertEqual(first["payload_hash"], second["payload_hash"])
        self.assertEqual(first["normalized_hash"], second["normalized_hash"])
        self.assertEqual(derived["event_id"], second_derived["event_id"])
        self.assertNotEqual(first["attempt_id"], second["attempt_id"])
        schema = json.loads(Path("contracts/normalized_measurement.v1.schema.json").read_text())
        jsonschema.Draft202012Validator(schema, format_checker=jsonschema.FormatChecker()).validate(derived)

    def test_late_event_is_preserved_and_flagged(self):
        row, topic, derived = normalize(self.raw, self.key, "measurements.raw.v1", 2, 12,
                                        self.kafka_time + timedelta(days=2), self.validator)
        self.assertEqual(row["validation_status"], "valid")
        self.assertEqual(row["late_arrival"], 1)
        self.assertTrue(derived["late_arrival"])
        self.assertEqual(topic, "measurements.normalized.v1")

    def test_clickhouse_timestamp_format_preserves_utc_in_raw_event(self):
        row, _, _ = normalize(self.raw, self.key, "measurements.raw.v1", 2, 12,
                              self.kafka_time, self.validator)
        wire = clickhouse_row(row)
        self.assertEqual(wire["device_time"], "2026-01-01 00:00:00.000000")
        self.assertEqual(row["device_time"], "2026-01-01T00:00:00.000000Z")

    def test_malformed_and_key_mismatch_are_quarantined(self):
        raw = b"{not-json\xff"
        row, topic, derived = normalize(raw, None, "measurements.raw.v1", 0, 13,
                                        self.kafka_time, self.validator)
        self.assertEqual(topic, "measurements.invalid.v1")
        self.assertIsNone(row["measurement_id"])
        self.assertIn("malformed_json", row["validation_reasons"])
        self.assertIn("key_instrument_mismatch", row["validation_reasons"])
        schema = json.loads(Path("contracts/invalid_measurement.v1.schema.json").read_text())
        jsonschema.Draft202012Validator(schema, format_checker=jsonschema.FormatChecker()).validate(derived)
        row, _, _ = normalize(self.raw, b"wrong", "measurements.raw.v1", 0, 14,
                              self.kafka_time, self.validator)
        self.assertIn("key_instrument_mismatch", row["validation_reasons"])

    def test_vendor_tamper_and_future_clock_are_invalid(self):
        changed = dict(self.event, value_decimal="95.000000000")
        row, _, _ = normalize(canonical_json(changed), self.key, "measurements.raw.v1", 0, 15,
                              self.kafka_time, self.validator)
        self.assertIn("vendor_normalization_mismatch", row["validation_reasons"])
        row, _, _ = normalize(self.raw, self.key, "measurements.raw.v1", 0, 16,
                              self.kafka_time - timedelta(hours=1), self.validator)
        self.assertIn("future_device_time", row["validation_reasons"])

    def test_bad_record_cannot_block_later_offsets(self):
        variants = [
            dict(self.event, device_time=1767225600),
            dict(self.event, device_time="0001-01-01T00:00:00+14:00"),
            dict(self.event, metric_code=["optical_transmission"]),
            dict(self.event, schema_version=[1]),
            dict(self.event, source_record="unexpected"),
            dict(self.event, unit="unexpected_unit"),
            dict(self.event, instrument_id=None),
            dict(self.event, metric_code="\ud800"),
        ]
        payloads = [json.dumps(item).encode() for item in variants]
        payloads.extend([b"{broken", b"[1,2,3]", None, self.raw])
        results = [normalize(raw, self.key, "measurements.raw.v1", 0, offset,
                             self.kafka_time, self.validator)
                   for offset, raw in enumerate(payloads)]
        self.assertEqual(sum(row["validation_status"] == "valid" for row, _, _ in results), 1)
        self.assertEqual(sum(row["validation_status"] == "invalid" for row, _, _ in results),
                         len(payloads) - 1)
        self.assertEqual(results[-1][1], "measurements.normalized.v1")
        for raw, (row, topic, derived) in zip(payloads, results):
            self.assertEqual(base64.b64decode(row["raw_payload"]), raw or b"")
            canonical_json(clickhouse_row(row))
            canonical_json(derived)
            if raw is None:
                self.assertIn("null_kafka_value", row["validation_reasons"])
            elif topic == "measurements.invalid.v1":
                self.assertTrue(row["validation_reasons"])


if __name__ == "__main__":
    unittest.main()
