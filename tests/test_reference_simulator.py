from __future__ import annotations

import json
import tempfile
from pathlib import Path

import jsonschema

from scripts.verify_dataset import verify
from services.simulator.simulator import SimulatorConfig, generate
from services.stream.normalize import normalize, raw_validator
from services.edge.collector import EdgeStore, ingest_file
from services.edge.vendors import VENDOR_REFERENCE
from datetime import datetime, timezone


def _config(**changes):
    raw = json.loads(Path("configs/demo.json").read_text(encoding="utf-8"))
    raw.update(reference_every_days=1, reference_missing_fraction=0,
               reference_expired_fraction=0)
    raw.update(changes)
    return SimulatorConfig.from_dict(raw)


def test_reference_events_are_deterministic_separate_and_contract_valid():
    config = _config(reference_missing_fraction=0.2, reference_expired_fraction=0.3)
    with tempfile.TemporaryDirectory() as root:
        p = Path(root)
        generate(config, p / "op1", p / "truth1")
        generate(config, p / "op2", p / "truth2")
        for name in ("metadata.json", "reference_measurements.ndjson", "manifest.json"):
            assert (p / "op1" / name).read_bytes() == (p / "op2" / name).read_bytes()
        result = verify(p / "op1", p / "truth1")
        assert 0 < result["reference_measurements"] < 7 * 12 * 3
        metadata = json.loads((p / "op1" / "metadata.json").read_text())
        artefacts = {a["id"]: a for a in metadata["reference_artefacts"]}
        events = [json.loads(line) for line in (p / "op1" / "reference_measurements.ndjson").read_text().splitlines()]
        assert any(e["device_time"] >= artefacts[e["reference_id"]]["valid_to"] for e in events)
        assert any(e["device_time"] < artefacts[e["reference_id"]]["valid_to"] for e in events)
        schema = json.loads(Path("contracts/raw_measurement.v1.schema.json").read_text())
        validator = jsonschema.Draft202012Validator(schema, format_checker=jsonschema.FormatChecker())
        for e in events:
            validator.validate(e)
            assert e["product_id"] is None and e["lot_id"] is None
            assert "fault_ids" not in e and "true_quality" not in e
        invalid = dict(events[0], product_id="P001")
        assert list(validator.iter_errors(invalid))
        row, topic, derived = normalize(json.dumps(events[0]).encode(), events[0]["instrument_id"].encode(),
                                         "measurements.raw.v1", 0, 1, datetime(2026, 1, 10, tzinfo=timezone.utc),
                                         raw_validator(Path("contracts")), [("contract_version", b"1")])
        assert row["validation_status"] == "valid"
        assert row["reference_id"] == events[0]["reference_id"]
        assert derived["reference_id"] == events[0]["reference_id"]
        derived_schema = json.loads(Path("contracts/normalized_measurement.v1.schema.json").read_text())
        jsonschema.Draft202012Validator(derived_schema, format_checker=jsonschema.FormatChecker()).validate(derived)


def test_reference_readings_experience_instrument_drift():
    raw = json.loads(Path("configs/demo.json").read_text())
    raw.update(reference_every_days=1, reference_missing_fraction=0,
               reference_expired_fraction=0)
    control = SimulatorConfig.from_dict(raw)
    raw["faults"] = [{"kind": "gradual_drift", "target": "instrument:0",
                      "metric_code": "optical_transmission", "magnitude": -0.7,
                      "start_fraction": 0.2, "end_fraction": 0.9}]
    altered = SimulatorConfig.from_dict(raw)
    with tempfile.TemporaryDirectory() as root:
        p = Path(root)
        generate(control, p / "control", p / "control_truth")
        generate(altered, p / "altered", p / "altered_truth")
        a = [json.loads(line) for line in (p / "control" / "reference_measurements.ndjson").read_text().splitlines()]
        b = [json.loads(line) for line in (p / "altered" / "reference_measurements.ndjson").read_text().splitlines()]
        assert [e["measurement_id"] for e in a] == [e["measurement_id"] for e in b]
        target = json.loads((p / "control" / "metadata.json").read_text())["instruments"][0]["id"]
        shifted = [float(y["value_decimal"]) - float(x["value_decimal"]) for x, y in zip(a, b)
                   if x["instrument_id"] == target and x["metric_code"] == "optical_transmission"]
        assert shifted[0] == 0
        assert shifted[-1] < -0.6
        assert all(abs(float(y["value_decimal"]) - float(x["value_decimal"])) < 1e-8
                   for x, y in zip(a, b) if x["instrument_id"] != target)


def test_reference_vendor_is_durable_and_replay_stable():
    with tempfile.TemporaryDirectory() as root:
        p = Path(root)
        generate(_config(), p / "op", p / "truth")
        event = json.loads((p / "op" / "reference_measurements.ndjson").read_text().splitlines()[0])
        source = {"factory_id": event["factory_id"], "instrument_id": event["instrument_id"],
                  "boot_id": event["boot_id"], "sample_seq": event["sample_seq"],
                  "cycle_id": event["cycle_id"], "device_time": event["device_time"],
                  "reference_id": event["reference_id"], "operator_id": event["operator_id"],
                  "metric_code": event["metric_code"], "reading": event["value_decimal"],
                  "unit": event["unit"], "ambient_temp_c": event["ambient_temp_c"]}
        path = p / "reference.jsonl"
        path.write_text(json.dumps(source) + "\n", encoding="utf-8")
        store = EdgeStore(p / "edge.sqlite")
        try:
            assert ingest_file(store, path, VENDOR_REFERENCE)["accepted"] == 1
            assert ingest_file(store, path, VENDOR_REFERENCE)["duplicate"] == 1
            row = store.due(10)[0]
            raw = json.loads(row[2])
            assert raw["measurement_id"] == event["measurement_id"]
            assert raw["product_id"] is None and raw["reference_id"] == event["reference_id"]
            source["reading"] = str(float(source["reading"]) + 0.1)
            path.write_text(json.dumps(source) + "\n", encoding="utf-8")
            assert ingest_file(store, path, VENDOR_REFERENCE)["quarantined"] == 1
        finally:
            store.close()


def test_reference_environment_and_abrupt_bias_are_observable():
    raw = json.loads(Path("configs/demo.json").read_text())
    raw["reference_every_days"] = 1
    control = SimulatorConfig.from_dict(raw)
    raw["faults"] = [
        {"kind": "sudden_bias", "target": "instrument:0", "metric_code": "resolution",
         "magnitude": -2.0, "start_fraction": 0.4},
        {"kind": "environment_shift", "target": "factory:1", "magnitude": 3.0,
         "start_fraction": 0.4},
    ]
    altered = SimulatorConfig.from_dict(raw)
    with tempfile.TemporaryDirectory() as root:
        p = Path(root)
        generate(control, p / "control", p / "control_truth")
        generate(altered, p / "altered", p / "altered_truth")
        a = [json.loads(line) for line in (p / "control" / "reference_measurements.ndjson").read_text().splitlines()]
        b = [json.loads(line) for line in (p / "altered" / "reference_measurements.ndjson").read_text().splitlines()]
        bias = [float(y["value_decimal"]) - float(x["value_decimal"]) for x, y in zip(a, b)
                if x["instrument_id"] == json.loads((p / "control" / "metadata.json").read_text())["instruments"][0]["id"]
                and x["metric_code"] == "resolution"]
        assert abs(bias[-1] + 2) < 0.001
        environmental = [float(y["value_decimal"]) - float(x["value_decimal"]) for x, y in zip(a, b)
                         if x["factory_id"] == "F02" and x["metric_code"] == "optical_transmission"]
        assert abs(environmental[-1] + .075) < .001

