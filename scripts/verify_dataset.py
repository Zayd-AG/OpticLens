"""Verify complete simulator artifacts without loading the event file into memory."""

from __future__ import annotations

import argparse
import hashlib
import json
import uuid
from pathlib import Path

from services.simulator.simulator import METRIC_BY_CODE, NAMESPACE


def _digest(path: Path) -> str:
    hasher = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            hasher.update(chunk)
    return hasher.hexdigest()


def verify(operational_dir: Path, truth_dir: Path) -> dict[str, int | str]:
    operational_dir = operational_dir.resolve()
    truth_dir = truth_dir.resolve()
    if operational_dir == truth_dir or operational_dir in truth_dir.parents or truth_dir in operational_dir.parents:
        raise ValueError("operational and truth directories must be disjoint")
    manifest = json.loads((operational_dir / "manifest.json").read_text(encoding="utf-8"))
    expected_files = {"manifest.json", "metadata.json", "measurements.ndjson"}
    if "reference_measurements" in manifest:
        expected_files.add("reference_measurements.ndjson")
    if {p.name for p in operational_dir.iterdir()} != expected_files:
        raise ValueError("unexpected operational artifact set")
    truth_manifest = json.loads((truth_dir / "manifest.json").read_text(encoding="utf-8"))
    if _digest(operational_dir / "measurements.ndjson") != manifest["events_sha256"]:
        raise ValueError("measurement file checksum mismatch")
    if _digest(operational_dir / "metadata.json") != manifest["metadata_sha256"]:
        raise ValueError("metadata checksum mismatch")
    if _digest(truth_dir / "event_labels.ndjson") != truth_manifest["labels_sha256"]:
        raise ValueError("truth labels checksum mismatch")
    if _digest(truth_dir / "faults.json") != truth_manifest["faults_sha256"]:
        raise ValueError("fault definition checksum mismatch")
    if truth_manifest["operational_events_sha256"] != manifest["events_sha256"]:
        raise ValueError("operational/truth manifests refer to different runs")
    metadata = json.loads((operational_dir / "metadata.json").read_text(encoding="utf-8"))
    factories = {row["id"]: row for row in metadata["factories"]}
    instruments = {row["id"]: row for row in metadata["instruments"]}
    operators = {row["id"]: row for row in metadata["operators"]}
    batches = {row["batch_code"]: row for row in metadata["manufacturing_batches"]}
    products = {row["product_code"]: row for row in metadata["products"]}
    truth_ids: set[str] = set()
    label_count = 0
    with (truth_dir / "event_labels.ndjson").open(encoding="utf-8") as labels:
        for line in labels:
            label = json.loads(line)
            label_count += 1
            if label["measurement_id"] in truth_ids:
                raise ValueError("duplicate truth label ID")
            truth_ids.add(label["measurement_id"])
    if label_count != truth_manifest["labeled_measurements"]:
        raise ValueError("truth label count mismatch")
    sequences = {instrument_id: 0 for instrument_id in instruments}
    count = 0
    with (operational_dir / "measurements.ndjson").open(encoding="utf-8") as events:
        for line in events:
            event = json.loads(line)
            count += 1
            if any(key in event for key in ("fault_ids", "true_quality", "ground_truth")):
                raise ValueError(f"truth field in operational event {count}")
            instrument = instruments[event["instrument_id"]]
            operator = operators[event["operator_id"]]
            batch = batches[event["lot_id"]]
            product = products[event["product_id"]]
            factory = factories[batch["factory_id"]]
            if (product["batch_id"] != batch["id"] or instrument["factory_id"] != factory["id"]
                    or operator["factory_id"] != factory["id"] or event["factory_id"] != factory["code"]):
                raise ValueError(f"broken metadata reference at event {count}")
            metric = METRIC_BY_CODE[event["metric_code"]]
            value = float(event["value_decimal"])
            if event["unit"] != metric.unit or not metric.minimum <= value <= metric.maximum:
                raise ValueError(f"unit or range violation at event {count}")
            if event["sample_seq"] != sequences[instrument["id"]]:
                raise ValueError(f"sequence gap or duplicate at event {count}")
            sequences[instrument["id"]] += 1
            expected = str(uuid.uuid5(NAMESPACE, f'{instrument["id"]}:{event["boot_id"]}:{event["sample_seq"]}'))
            if event["measurement_id"] != expected:
                raise ValueError(f"identity mismatch at event {count}")
            if event["collector_time"] < event["device_time"]:
                raise ValueError(f"collector timestamp precedes device timestamp at event {count}")
            truth_ids.discard(event["measurement_id"])
    if count != manifest["measurements"]:
        raise ValueError(f"measurement count mismatch: {count} != {manifest['measurements']}")
    if truth_ids:
        raise ValueError(f"{len(truth_ids)} truth labels have no operational measurement")
    reference_count = 0
    if "reference_measurements" in manifest:
        ref_path = operational_dir / "reference_measurements.ndjson"
        if _digest(ref_path) != manifest["reference_events_sha256"] or (
            truth_manifest["operational_reference_events_sha256"] != manifest["reference_events_sha256"]
        ):
            raise ValueError("reference event checksum mismatch")
        labels_path = truth_dir / "reference_event_labels.ndjson"
        if _digest(labels_path) != truth_manifest["reference_labels_sha256"]:
            raise ValueError("reference label checksum mismatch")
        artefacts = {row["id"]: row for row in metadata["reference_artefacts"]}
        ref_ids = set()
        with ref_path.open(encoding="utf-8") as references:
            for line in references:
                event = json.loads(line)
                reference_count += 1
                if any(k in event for k in ("fault_ids", "true_quality", "ground_truth")):
                    raise ValueError("truth leaked into reference event")
                if event["product_id"] is not None or event["lot_id"] is not None or event["recipe_id"] != "REF":
                    raise ValueError("reference carries production identity")
                if event["reference_id"] not in artefacts:
                    raise ValueError("unknown reference certificate")
                if artefacts[event["reference_id"]]["metric_code"] != event["metric_code"]:
                    raise ValueError("reference metric mismatch")
                expected = str(uuid.uuid5(NAMESPACE, f'{event["instrument_id"]}:{event["boot_id"]}:{event["sample_seq"]}'))
                if event["measurement_id"] != expected or expected in ref_ids:
                    raise ValueError("reference identity mismatch or duplicate")
                ref_ids.add(expected)
        if reference_count != manifest["reference_measurements"]:
            raise ValueError("reference count mismatch")
        with labels_path.open(encoding="utf-8") as labels:
            for line in labels:
                if json.loads(line)["measurement_id"] not in ref_ids:
                    raise ValueError("orphan reference truth label")
    return {
        "measurements": count,
        "reference_measurements": reference_count,
        "labeled_measurements": label_count,
        "events_sha256": manifest["events_sha256"],
        "operational_bytes": sum(p.stat().st_size for p in operational_dir.iterdir()),
        "truth_bytes": sum(p.stat().st_size for p in truth_dir.iterdir()),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Verify complete OptiTrace simulator artifacts")
    parser.add_argument("--operational-dir", type=Path, required=True)
    parser.add_argument("--truth-dir", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(verify(args.operational_dir, args.truth_dir), sort_keys=True))


if __name__ == "__main__":
    main()
