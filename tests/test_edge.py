import csv
import json
import sqlite3
import tempfile
import unittest
import uuid
from pathlib import Path

from services.edge.collector import EdgeStore, backoff_seconds, ingest_file
from services.edge.vendors import VENDOR_A, VENDOR_B, adapt


def aster_record(sequence: str = "7", reading: str = "94.2500") -> dict[str, str]:
    return {
        "factory_id": "F01", "instrument_id": str(uuid.UUID(int=1)), "session_id": "shift-2026-01-01",
        "sample_seq": sequence, "cycle_id": str(uuid.UUID(int=3)),
        "device_time": "2026-01-01T00:00:00Z", "product_id": "P001", "lot_id": "B001",
        "recipe_id": "R01", "operator_id": str(uuid.UUID(int=2)),
        "metric_code": "optical_transmission", "reading": reading, "unit": "percent",
        "ambient_temp_c": "22.0",
    }


def prism_record(sequence: int = 9, reading: str = "0.9425", metric: str = "transmission",
                 unit: str = "fraction") -> dict:
    return {
        "factory": "F01", "instrument": str(uuid.UUID(int=4)), "boot": str(uuid.UUID(int=5)),
        "sequence": sequence, "cycle": str(uuid.UUID(int=6)),
        "timestamp": "2026-01-01T00:00:00Z", "part": "P002", "batch": "B001",
        "recipe": "R01", "operator": str(uuid.UUID(int=2)),
        "measurement": {"kind": metric, "value": reading, "unit": unit},
        "temperature_c": "22.0",
    }


class EdgeTests(unittest.TestCase):
    def test_extra_csv_column_quarantines_only_that_row(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "aster.csv"
            fields = list(aster_record())
            with path.open("w", newline="", encoding="utf-8") as file:
                writer = csv.writer(file)
                writer.writerow(fields)
                writer.writerow(list(aster_record("101").values()))
                writer.writerow(list(aster_record("102").values()) + ["extra"])
                writer.writerow(list(aster_record("103").values()))
            store = EdgeStore(Path(root) / "edge.db")
            result = ingest_file(store,path,VENDOR_A)
            self.assertEqual(result,{"accepted":2,"duplicate":0,"quarantined":1})
            self.assertEqual(store.counts()["local_quarantine"],1)
            store.close()

    def test_vendor_units_and_identity(self):
        a, _ = adapt(VENDOR_A, aster_record(), "2026-01-01T00:00:01Z")
        b, _ = adapt(VENDOR_B, prism_record(), "2026-01-01T00:00:01Z")
        self.assertEqual(a["value_decimal"], "94.250000000")
        self.assertEqual(b["value_decimal"], "94.250000000")
        self.assertEqual(a["unit"], b["unit"])
        self.assertNotEqual(a["measurement_id"], b["measurement_id"])
        alignment, _ = adapt(VENDOR_B, prism_record(10, "0.02", "alignment", "degree"),
                             "2026-01-01T00:00:01Z")
        self.assertEqual(alignment["unit"], "mrad")
        self.assertEqual(alignment["value_decimal"], "0.349065850")
        resolution, _ = adapt(VENDOR_B, prism_record(11, "80.2", "resolving_power", "cycles/mm"),
                              "2026-01-01T00:00:01Z")
        self.assertEqual((resolution["value_decimal"], resolution["unit"]), ("80.200000000", "lp/mm"))

    def test_sqlite_commit_restart_replay_and_conflict_quarantine(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "edge.db"
            csv_path = Path(root) / "aster.csv"
            with csv_path.open("w", newline="", encoding="utf-8") as file:
                writer = csv.DictWriter(file, fieldnames=list(aster_record()))
                writer.writeheader()
                writer.writerow(aster_record())
            store = EdgeStore(path)
            self.assertEqual(ingest_file(store, csv_path, VENDOR_A)["accepted"], 1)
            first = store.due(10)[0]
            self.assertEqual(store.counts()["pending"], 1)
            store.close()
            store = EdgeStore(path)
            self.assertEqual(ingest_file(store, csv_path, VENDOR_A)["duplicate"], 1)
            self.assertEqual(store.due(10)[0], first)
            with csv_path.open("w", newline="", encoding="utf-8") as file:
                writer = csv.DictWriter(file, fieldnames=list(aster_record()))
                writer.writeheader()
                writer.writerow(aster_record(reading="95.2500"))
            self.assertEqual(ingest_file(store, csv_path, VENDOR_A)["quarantined"], 1)
            self.assertEqual(store.counts()["local_quarantine"], 1)
            self.assertEqual(store.due(10)[0], first)
            store.delivered(first[0], 1, 42)
            self.assertEqual(store.counts().get("pending", 0), 0)
            self.assertEqual(store.counts()["acked"], 1)
            store.close()

    def test_malformed_json_is_retained_locally(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "prism.jsonl"
            path.write_bytes(json.dumps(prism_record()).encode() + b"\n{bad json\n")
            store = EdgeStore(Path(root) / "edge.db")
            result = ingest_file(store, path, VENDOR_B)
            self.assertEqual(result, {"accepted": 1, "duplicate": 0, "quarantined": 1})
            raw = store.connection.execute("SELECT source_payload FROM local_quarantine").fetchone()[0]
            self.assertEqual(raw, b"{bad json\n")
            store.close()

    def test_identical_malformed_rows_keep_distinct_quarantine_evidence(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "bad.jsonl"
            path.write_bytes(b"{bad json\n{bad json\n")
            store = EdgeStore(Path(root) / "edge.db")
            self.assertEqual(ingest_file(store, path, VENDOR_B)["quarantined"], 2)
            self.assertEqual(store.counts()["local_quarantine"], 2)
            store.close()

    def test_backoff_is_bounded_and_due_rows_wait(self):
        with tempfile.TemporaryDirectory() as root:
            store = EdgeStore(Path(root) / "edge.db")
            store.ingest(VENDOR_A, aster_record(), "a.csv", 2)
            measurement_id = store.due(1)[0][0]
            store.failed(measurement_id, "network unavailable")
            self.assertEqual(store.due(1), [])
            self.assertLessEqual(backoff_seconds(measurement_id, 100), 30.0)
            store.connection.execute("UPDATE outbox SET next_attempt_at=0")
            self.assertEqual(len(store.due(1)), 1)
            store.close()


if __name__ == "__main__":
    unittest.main()
