import dataclasses
import hashlib
import json
import tempfile
import unittest
import uuid
from collections import Counter, defaultdict
from pathlib import Path

from services.simulator.simulator import METRIC_BY_CODE, NAMESPACE, Fault, SimulatorConfig, generate
from scripts.verify_dataset import verify


class SimulatorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = tempfile.TemporaryDirectory()
        cls.config = SimulatorConfig.from_dict(json.loads(Path("configs/demo.json").read_text()))
        cls.op = Path(cls.root.name) / "operational"
        cls.truth = Path(cls.root.name) / "restricted_truth"
        cls.manifest = generate(cls.config, cls.op, cls.truth)
        cls.metadata = json.loads((cls.op / "metadata.json").read_text())
        cls.events = [json.loads(line) for line in (cls.op / "measurements.ndjson").read_text().splitlines()]

    @classmethod
    def tearDownClass(cls):
        cls.root.cleanup()

    def test_exact_count_units_ranges_and_identity(self):
        self.assertEqual(len(self.events), self.config.measurements)
        self.assertEqual(self.manifest["measurements"], len(self.events))
        ids = set()
        for event in self.events:
            metric = METRIC_BY_CODE[event["metric_code"]]
            self.assertEqual(event["unit"], metric.unit)
            self.assertGreaterEqual(float(event["value_decimal"]), metric.minimum)
            self.assertLessEqual(float(event["value_decimal"]), metric.maximum)
            expected = str(uuid.uuid5(NAMESPACE, f'{event["instrument_id"]}:{event["boot_id"]}:{event["sample_seq"]}'))
            self.assertEqual(event["measurement_id"], expected)
            self.assertNotIn(event["measurement_id"], ids)
            ids.add(event["measurement_id"])
            self.assertLessEqual(event["device_time"], event["collector_time"])

    def test_referential_integrity_and_factory_consistency(self):
        instruments = {row["id"]: row for row in self.metadata["instruments"]}
        factories = {row["id"]: row for row in self.metadata["factories"]}
        operators = {row["id"]: row for row in self.metadata["operators"]}
        batches = {row["batch_code"]: row for row in self.metadata["manufacturing_batches"]}
        products = {row["product_code"]: row for row in self.metadata["products"]}
        batch_ids = {row["id"] for row in batches.values()}
        for product in products.values():
            self.assertIn(product["batch_id"], batch_ids)
        for event in self.events:
            batch = batches[event["lot_id"]]
            product = products[event["product_id"]]
            factory = factories[batch["factory_id"]]
            self.assertEqual(product["batch_id"], batch["id"])
            self.assertEqual(instruments[event["instrument_id"]]["factory_id"], factory["id"])
            self.assertEqual(operators[event["operator_id"]]["factory_id"], factory["id"])
            self.assertEqual(event["factory_id"], factory["code"])

    def test_gauge_rr_is_balanced_and_production_has_matched_parts(self):
        rr_count = self.manifest["gauge_rr_measurements"]
        self.assertEqual(rr_count, 6 * 3 * 2 * 2 * 3)
        cells = Counter((e["product_id"], e["metric_code"], e["instrument_id"], e["operator_id"])
                        for e in self.events[:rr_count])
        self.assertEqual(len(cells), 6 * 3 * 3 * 2)
        self.assertEqual(set(cells.values()), {2})
        peers = defaultdict(set)
        for event in self.events[rr_count:]:
            peers[(event["product_id"], event["metric_code"])].add(event["instrument_id"])
        self.assertTrue(any(len(instruments) >= 2 for instruments in peers.values()))
        self.assertGreater(self.manifest["matched_peer_measurements"], 0)

    def test_truth_is_separate_from_operational_artifacts(self):
        self.assertFalse(set(self.op.iterdir()) & set(self.truth.iterdir()))
        self.assertEqual({p.name for p in self.op.iterdir()}, {"metadata.json", "measurements.ndjson", "manifest.json"})
        for event in self.events:
            self.assertNotIn("fault_ids", event)
            self.assertNotIn("true_quality", event)
        self.assertNotIn("faults", self.manifest)
        with self.assertRaises(ValueError):
            generate(self.config, self.op / "nested", self.op)

    def test_manifests_match_generated_bytes(self):
        event_bytes = (self.op / "measurements.ndjson").read_bytes()
        meta_bytes = (self.op / "metadata.json").read_bytes()
        labels_bytes = (self.truth / "event_labels.ndjson").read_bytes()
        faults_bytes = (self.truth / "faults.json").read_bytes()
        truth_manifest = json.loads((self.truth / "manifest.json").read_text())
        self.assertEqual(self.manifest["events_sha256"], hashlib.sha256(event_bytes).hexdigest())
        self.assertEqual(self.manifest["metadata_sha256"], hashlib.sha256(meta_bytes).hexdigest())
        self.assertEqual(truth_manifest["labels_sha256"], hashlib.sha256(labels_bytes).hexdigest())
        self.assertEqual(truth_manifest["faults_sha256"], hashlib.sha256(faults_bytes).hexdigest())

    def test_complete_artifact_verifier(self):
        result = verify(self.op, self.truth)
        self.assertEqual(result["measurements"], self.config.measurements)
        self.assertEqual(result["labeled_measurements"], 0)

    def test_identical_seeds_are_byte_reproducible(self):
        with tempfile.TemporaryDirectory() as root:
            op = Path(root) / "operational"
            truth = Path(root) / "truth"
            manifest = generate(self.config, op, truth)
            self.assertEqual(manifest, self.manifest)
            for name in ("metadata.json", "measurements.ndjson", "manifest.json"):
                self.assertEqual((op / name).read_bytes(), (self.op / name).read_bytes())
            for name in ("faults.json", "event_labels.ndjson", "manifest.json"):
                self.assertEqual((truth / name).read_bytes(), (self.truth / name).read_bytes())

    def test_faults_shift_only_eligible_measurements(self):
        raw = json.loads(Path("configs/demo.json").read_text())
        raw["faults"] = [
            {"kind": "defective_batch", "target": "batch:0", "metric_code": "optical_transmission", "magnitude": -2.0},
            {"kind": "sudden_bias", "target": "instrument:3", "metric_code": "resolution", "magnitude": -2.0, "start_fraction": 0.4},
            {"kind": "gradual_drift", "target": "instrument:0", "metric_code": "alignment_error", "magnitude": 0.1, "start_fraction": 0.2},
            {"kind": "environment_shift", "target": "factory:1", "magnitude": 3.0, "start_fraction": 0.5},
            {"kind": "operator_bias", "target": "operator:1", "metric_code": "alignment_error", "magnitude": 0.05, "start_fraction": 0.4},
        ]
        config = SimulatorConfig.from_dict(raw)
        with tempfile.TemporaryDirectory() as root:
            op, truth = Path(root) / "op", Path(root) / "truth"
            generate(config, op, truth)
            altered = [json.loads(line) for line in (op / "measurements.ndjson").read_text().splitlines()]
            labels = [json.loads(line) for line in (truth / "event_labels.ndjson").read_text().splitlines()]
            self.assertGreater(len(labels), 0)
            label_ids = {row["measurement_id"] for row in labels}
            found_batch = found_bias = found_drift = found_environment = found_operator = False
            for index, (base, changed) in enumerate(zip(self.events, altered)):
                self.assertEqual(base["measurement_id"], changed["measurement_id"])
                delta = float(changed["value_decimal"]) - float(base["value_decimal"])
                fraction = index / (len(self.events) - 1)
                if base["lot_id"] == "B0001" and base["metric_code"] == "optical_transmission":
                    self.assertAlmostEqual(delta, -2.0, places=3)
                    found_batch = True
                if base["instrument_id"] == self.metadata["instruments"][3]["id"] and base["metric_code"] == "resolution" and fraction >= 0.4:
                    self.assertAlmostEqual(delta, -2.0, places=3)
                    found_bias = True
                if base["instrument_id"] == self.metadata["instruments"][0]["id"] and base["metric_code"] == "alignment_error" and fraction > 0.6:
                    self.assertGreater(delta, 0.03)
                    found_drift = True
                if base["factory_id"] == "F02" and base["metric_code"] == "optical_transmission" and fraction >= 0.5:
                    self.assertAlmostEqual(delta, -0.075, places=3)
                    found_environment = True
                if base["operator_id"] == self.metadata["operators"][1]["id"] and base["metric_code"] == "alignment_error" and fraction >= 0.4:
                    self.assertGreater(delta, 0.04)
                    found_operator = True
                if abs(delta) > 0.0001:
                    self.assertIn(base["measurement_id"], label_ids)
            self.assertTrue(all((found_batch, found_bias, found_drift, found_environment, found_operator)))

    def test_increased_noise_changes_spread_only_for_target(self):
        raw = json.loads(Path("configs/demo.json").read_text())
        raw["faults"] = [{"kind": "increased_noise", "target": "instrument:0",
                          "metric_code": "resolution", "magnitude": 2.0, "start_fraction": 0.2}]
        with tempfile.TemporaryDirectory() as root:
            op, truth = Path(root) / "op", Path(root) / "truth"
            generate(SimulatorConfig.from_dict(raw), op, truth)
            changed = [json.loads(line) for line in (op / "measurements.ndjson").read_text().splitlines()]
            target_id = self.metadata["instruments"][0]["id"]
            differences = []
            for index, (base, current) in enumerate(zip(self.events, changed)):
                delta = float(current["value_decimal"]) - float(base["value_decimal"])
                if (base["instrument_id"] == target_id and base["metric_code"] == "resolution"
                        and index / (len(self.events) - 1) >= 0.2):
                    differences.append(delta)
                else:
                    self.assertAlmostEqual(delta, 0.0, places=4)
            self.assertGreater(len(differences), 10)
            self.assertGreater(max(differences) - min(differences), 1.0)

    def test_defaults_are_target_scale_and_control_labels_are_empty(self):
        default = SimulatorConfig.from_dict({})
        self.assertEqual((default.factories, default.instruments, default.batches, default.days, default.measurements),
                         (3, 80, 200, 90, 1_000_000))
        self.assertEqual((self.truth / "event_labels.ndjson").read_bytes(), b"")

    def test_drift_persists_after_ramp_completion(self):
        fault = Fault("gradual_drift", "instrument:0", "resolution", -2.0, 0.2, 0.6)
        self.assertEqual(fault.contribution(0.1), 0.0)
        self.assertAlmostEqual(fault.contribution(0.4), -1.0)
        self.assertEqual(fault.contribution(0.6), -2.0)
        self.assertEqual(fault.contribution(0.95), -2.0)

    def test_invalid_config_and_out_of_range_fault_fail(self):
        with self.assertRaises(ValueError):
            SimulatorConfig.from_dict({"measurements": 10})
        with self.assertRaises(ValueError):
            SimulatorConfig.from_dict({"faults": [{"kind": "sudden_bias", "target": "instrument:999", "metric_code": "resolution", "magnitude": 1}]})
        with self.assertRaises(ValueError):
            SimulatorConfig.from_dict({"faults": [{"kind": "defective_batch", "target": "batch:0", "metric_code": "resolution", "magnitude": -5, "start_fraction": 0.5}]})
        config = dataclasses.replace(self.config, faults=SimulatorConfig.from_dict({"faults": [
            {"kind": "sudden_bias", "target": "instrument:0", "metric_code": "alignment_error", "magnitude": 100.0}
        ]}).faults)
        with tempfile.TemporaryDirectory() as root:
            with self.assertRaises(ValueError):
                generate(config, Path(root) / "op", Path(root) / "truth")
            self.assertFalse((Path(root) / "op" / "manifest.json").exists())


if __name__ == "__main__":
    unittest.main()

