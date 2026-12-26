import json
import tempfile
import unittest
from pathlib import Path

from services.simulator.simulator import METRICS, SimulatorConfig, generate


class ContractTests(unittest.TestCase):
    def test_schema_matches_emitted_metric_units(self):
        schema = json.loads(Path("contracts/raw_measurement.v1.schema.json").read_text())
        self.assertEqual(schema["properties"]["schema_version"]["const"], 1)
        self.assertEqual(set(schema["properties"]["metric_code"]["enum"]), {m.code for m in METRICS})
        self.assertEqual(set(schema["properties"]["unit"]["enum"]), {m.unit for m in METRICS})
        self.assertIn("operator_id", schema["properties"])
        self.assertIn("ambient_temp_c", schema["properties"])

    def test_json_schema_accepts_emitted_event_and_rejects_wrong_unit(self):
        try:
            import jsonschema
        except ImportError:
            self.skipTest("jsonschema dependency is unavailable")
        schema = json.loads(Path("contracts/raw_measurement.v1.schema.json").read_text())
        config = SimulatorConfig.from_dict(json.loads(Path("configs/demo.json").read_text()))
        with tempfile.TemporaryDirectory() as root:
            op, truth = Path(root) / "op", Path(root) / "truth"
            generate(config, op, truth)
            examples = {}
            for line in (op / "measurements.ndjson").read_text(encoding="utf-8").splitlines():
                event = json.loads(line)
                examples.setdefault(event["metric_code"], event)
        validator = jsonschema.Draft202012Validator(schema, format_checker=jsonschema.FormatChecker())
        self.assertEqual(set(examples), {m.code for m in METRICS})
        for event in examples.values():
            validator.validate(event)
            invalid = dict(event, unit="lp/mm" if event["unit"] != "lp/mm" else "percent")
            self.assertTrue(list(validator.iter_errors(invalid)))
            invalid_id = dict(event, measurement_id="not-a-uuid")
            self.assertTrue(list(validator.iter_errors(invalid_id)))


if __name__ == "__main__":
    unittest.main()
