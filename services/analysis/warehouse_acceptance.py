"""Synthetic final-case replay into the canonical warehouse and scoring.

Generation writes operational observations and truth to disjoint directories.
The cohort builder receives only warehouse rows and operational certificates.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import uuid
from dataclasses import asdict, replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.request import Request, urlopen

from .baseline import CAUSES, investigate
from .evaluate_remediation import FREQUENCIES, MAGNITUDES, ONSETS, SPLITS, STATIONS, _summary
from .improved import investigate_v2
from .warehouse import canonical_analysis_rows
from .warehouse_cohorts import build_case_evidence
from .warehouse_cohorts import _warehouse_time
from .warehouse_fixture import make_case

NS = uuid.UUID("9e4c5071-c8f3-4aa3-bec8-7dc83e4b2a69")
NOMINAL = 94.0


def _uid(name: str) -> str:
    return str(uuid.uuid5(NS, "warehouse-phase3:" + name))


def _stamp(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%d %H:%M:%S.%f")


def _attempt(case_id: str, key: str, factory: str, instrument: str, operator: str,
             device_time: datetime, value: float, product_id: str | None,
             lot_id: str | None, reference_id: str | None, ambient: float | None,
             offset: int) -> dict:
    measurement_id = _uid(case_id + ":" + key)
    normalized_value = f"{value:.9f}"
    logical = {"measurement_id": measurement_id, "instrument_id": instrument,
               "device_time": _stamp(device_time), "value": normalized_value,
               "product_id": product_id, "lot_id": lot_id, "reference_id": reference_id,
               "operator_id": operator, "ambient_temp_c": f"{ambient:.3f}" if ambient is not None else None}
    raw = json.dumps(logical, sort_keys=True, separators=(",", ":"))
    digest = hashlib.sha256(raw.encode()).hexdigest()
    return {"attempt_id": _uid(case_id + ":attempt:" + key), "measurement_id": measurement_id,
            "payload_hash": digest, "normalized_hash": digest, "raw_payload": raw,
            "kafka_topic": "phase3.warehouse.fixture", "kafka_partition": 0,
            "kafka_offset": offset, "schema_version": 1, "validation_version": 1,
            "validation_status": "valid", "validation_reasons": [],
            "instrument_id": instrument, "factory_id": factory,
            "device_time": _stamp(device_time), "product_id": product_id,
            "lot_id": lot_id, "recipe_id": "REF" if reference_id else "R01",
            "operator_id": operator, "ambient_temp_c": f"{ambient:.3f}" if ambient is not None else None,
            "metric_code": "optical_transmission", "value_normalized": normalized_value,
            "canonical_unit": "percent", "reference_id": reference_id}


def generate_files(operational_dir: Path, truth_dir: Path) -> dict:
    if operational_dir.exists() or truth_dir.exists():
        raise FileExistsError("choose new, disjoint output directories")
    operational_dir.mkdir(parents=True)
    truth_dir.mkdir(parents=True)
    if operational_dir in truth_dir.parents or truth_dir in operational_dir.parents:
        raise ValueError("operational and truth directories must be disjoint")
    case_meta = []
    truth = []
    counts = {}
    for seed_index, seed in enumerate(SPLITS["final"]):
        factory = f"F{901 + seed_index}"
        path = operational_dir / f"{factory}.ndjson"
        count = 0
        with path.open("w", encoding="utf-8", newline="\n") as output:
            local = 0
            for station in STATIONS:
                for onset in ONSETS:
                    for magnitude in MAGNITUDES:
                        for frequency in FREQUENCIES:
                            for cause in CAUSES:
                                case_id = f"W{seed_index}{local:04d}"
                                local += 1
                                observation = make_case(seed, station, onset, magnitude, frequency, cause)
                                base = datetime(2020, 1, 1, tzinfo=timezone.utc) + timedelta(days=3 * (local - 1))
                                suspect, peer = _uid(case_id + ":suspect"), _uid(case_id + ":peer")
                                primary, secondary = _uid(case_id + ":operator-a"), _uid(case_id + ":operator-b")
                                cert_id = _uid(case_id + ":certificate")
                                cert = {"id": cert_id, "metric_code": "optical_transmission",
                                        "unit": "percent", "nominal_value": f"{NOMINAL:.9f}",
                                        "uncertainty": "0.040000000",
                                        "valid_from": (base - timedelta(days=30)).isoformat().replace("+00:00", "Z"),
                                        "valid_to": (base + timedelta(days=3) if observation.improved.reference_certificate_valid
                                                     else base - timedelta(days=1)).isoformat().replace("+00:00", "Z")}
                                case_meta.append({"case_id": case_id, "factory_id": factory,
                                                  "start_time": base.isoformat().replace("+00:00", "Z"),
                                                  "certificate": cert, "suspect_id": suspect, "peer_id": peer,
                                                  "primary_operator": primary, "secondary_operator": secondary})
                                truth.append({"case_id": case_id, "seed": seed, "station": station,
                                              "onset": onset, "magnitude": magnitude, "frequency": frequency,
                                              "truth": cause})

                                def emit(key: str, instrument: str, operator: str, day: int, minute: int,
                                         value: float, product: str | None, reference: str | None = None,
                                         ambient: float | None = None) -> None:
                                    nonlocal count
                                    row = _attempt(case_id, key, factory, instrument, operator,
                                                   base + timedelta(days=day, minutes=minute), value,
                                                   product, None if reference else case_id, reference, ambient, count)
                                    output.write(json.dumps(row, sort_keys=True, separators=(",", ":")) + "\n")
                                    count += 1

                                for i, residual in enumerate(observation.improved.baseline_reference):
                                    emit(f"reference-baseline:{i}", suspect, primary, 0, i,
                                         NOMINAL + residual, None, cert_id, 22.0)
                                for i, residual in zip(observation.current_indexes, observation.improved.current_reference):
                                    emit(f"reference-current:{i}", suspect, primary, 1, i,
                                         NOMINAL + residual, None, cert_id, 22.0)
                                for period, values, day in (("peer_baseline", observation.improved.matched_peer_baseline, 0),
                                                            ("peer_current", observation.improved.matched_peer_current, 1)):
                                    for i, difference in enumerate(values):
                                        product = f"{period}:{i}"
                                        emit(f"{period}:{i}:suspect", suspect, primary, day, 60 + i,
                                             NOMINAL + difference, product)
                                        emit(f"{period}:{i}:peer", peer, primary, day, 60 + i,
                                             NOMINAL, product)
                                for i, difference in enumerate(observation.improved.batch_peer_differences):
                                    product = f"batch:{i}"
                                    emit(f"batch:{i}:suspect", suspect, primary, 1, 120 + i,
                                         NOMINAL + difference, product)
                                    emit(f"batch:{i}:peer", peer, primary, 1, 120 + i,
                                         NOMINAL + difference, product)
                                for i, difference in enumerate(observation.improved.operator_differences):
                                    product = f"operator:{i}"
                                    emit(f"operator:{i}:primary", suspect, primary, 1, 180 + i,
                                         NOMINAL + difference, product)
                                    emit(f"operator:{i}:secondary", suspect, secondary, 1, 180 + i,
                                         NOMINAL, product)
                                for i, (temp, value) in enumerate(zip(observation.temperatures,
                                                                       observation.environmental_values)):
                                    emit(f"environment:{i}", peer, primary, 1, 240 + i,
                                         NOMINAL + value, f"environment:{i}", ambient=temp)
        counts[factory] = count
    (operational_dir / "cases.json").write_text(json.dumps(case_meta, sort_keys=True) + "\n", encoding="utf-8")
    (truth_dir / "truth.json").write_text(json.dumps(truth, sort_keys=True) + "\n", encoding="utf-8")
    manifest = {"cases": len(case_meta), "rows_by_factory": counts,
                "operational_hashes": {f: hashlib.sha256((operational_dir / f"{f}.ndjson").read_bytes()).hexdigest()
                                       for f in counts}}
    (operational_dir / "manifest.json").write_text(json.dumps(manifest, sort_keys=True) + "\n", encoding="utf-8")
    return manifest


def _credentials(root: Path) -> tuple[str, str]:
    env = {}
    for line in (root / ".env").read_text(encoding="utf-8").splitlines():
        if "=" in line and not line.lstrip().startswith("#"):
            key, value = line.split("=", 1)
            env[key] = value.strip().strip('"')
    return env["CLICKHOUSE_USER"], env["CLICKHOUSE_PASSWORD"]


def _post(url: str, user: str, password: str, data: bytes) -> bytes:
    request = Request(url, data=data, headers={"X-ClickHouse-User": user,
                                              "X-ClickHouse-Key": password})
    with urlopen(request, timeout=120) as response:
        return response.read()


def load_files(operational_dir: Path, root: Path) -> None:
    user, password = _credentials(root)
    for factory in ("F901", "F902", "F903"):
        with (operational_dir / f"{factory}.ndjson").open("rb") as source:
            while True:
                chunk = [source.readline() for _ in range(5000)]
                chunk = [row for row in chunk if row]
                if not chunk:
                    break
                _post("http://localhost:8123", user, password,
                      b"INSERT INTO optitrace.measurement_attempts FORMAT JSONEachRow\n" + b"".join(chunk))


def analyze_files(operational_dir: Path, root: Path, output: Path) -> dict:
    user, password = _credentials(root)
    cases = json.loads((operational_dir / "cases.json").read_text(encoding="utf-8"))
    by_factory = {factory: canonical_analysis_rows("http://localhost:8123", user, password,
                                                    factory, "2020-01-01T00:00:00Z", "2027-01-01T00:00:00Z")
                  for factory in ("F901", "F902", "F903")}
    by_case = {c["case_id"]: [] for c in cases}
    certificate_case = {c["certificate"]["id"]: c["case_id"] for c in cases}
    for factory, rows in by_factory.items():
        for row in rows:
            case_id = certificate_case.get(row.reference_id) if row.reference_id else row.lot_id
            if case_id not in by_case:
                raise ValueError("unexpected canonical case row")
            by_case[case_id].append(row)
    decisions = []
    for case in cases:
        original, improved = build_case_evidence(case, by_case[case["case_id"]])
        base = datetime.fromisoformat(case["start_time"].replace("Z", "+00:00"))
        cutoff = base + timedelta(days=1)
        ref_current = sorted((r for r in by_case[case["case_id"]]
                              if r.reference_id == case["certificate"]["id"] and
                              _warehouse_time(r.device_time) >= cutoff),
                             key=lambda r: r.device_time)
        indexes = [int((_warehouse_time(r.device_time) - cutoff).total_seconds() / 60)
                   for r in ref_current]
        first = {"original": None, "improved_reference": None}
        for count in range(8, len(indexes) + 1):
            if first["original"] is None and investigate(replace(original,
                    current_reference=original.current_reference[:count],
                    reference_sessions_current=count)).cause == "instrument_drift":
                first["original"] = indexes[count - 1]
            if first["improved_reference"] is None and investigate_v2(replace(improved,
                    current_reference=improved.current_reference[:count]),
                    with_reference=True).cause == "instrument_drift":
                first["improved_reference"] = indexes[count - 1]
        decisions.append({"case_id": case["case_id"],
                          "reference_count": len(improved.current_reference),
                          "certificate_valid": improved.reference_certificate_valid,
                          "first_drift_index": first,
                          "original": asdict(investigate(original)),
                          "improved_no_reference": asdict(investigate_v2(improved, with_reference=False)),
                          "improved_reference": asdict(investigate_v2(improved, with_reference=True))})
    result = {"cases": len(decisions), "canonical_rows_by_factory": {f: len(r) for f, r in by_factory.items()},
              "decisions": decisions}
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, sort_keys=True) + "\n", encoding="utf-8")
    return result


def score_files(operational_decisions: Path, truth_dir: Path, output: Path) -> dict:
    decisions = json.loads(operational_decisions.read_text(encoding="utf-8"))["decisions"]
    truth = {r["case_id"]: r for r in json.loads((truth_dir / "truth.json").read_text(encoding="utf-8"))}
    rows = {name: [] for name in ("original", "improved_no_reference", "improved_reference")}
    for decision in decisions:
        target = truth[decision["case_id"]]
        for name in rows:
            predicted = decision[name]
            first = decision["first_drift_index"].get(name)
            delay = max(0, first - target["onset"] + 1) if target["truth"] == "instrument_drift" and first is not None else None
            rows[name].append({"truth": target["truth"], "prediction": predicted["cause"],
                               "anomaly": bool(predicted["signals"]), "delay": delay,
                               "seed": target["seed"], "magnitude": target["magnitude"],
                               "frequency": target["frequency"], "onset": target["onset"],
                               "station": target["station"],
                               "certificate_valid": decision["certificate_valid"],
                               "reference_count": decision["reference_count"]})
    result = {"cases": len(decisions), "variants": {name: _summary(values) for name, values in rows.items()}}
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return result


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=("generate", "load", "analyze", "score"))
    parser.add_argument("--operational-dir", type=Path, required=True)
    parser.add_argument("--truth-dir", type=Path)
    parser.add_argument("--root", type=Path, default=Path.cwd())
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.command == "generate":
        if args.truth_dir is None:
            parser.error("--truth-dir required")
        print(json.dumps(generate_files(args.operational_dir, args.truth_dir), sort_keys=True))
    elif args.command == "load":
        load_files(args.operational_dir, args.root)
    elif args.command == "analyze":
        if args.output is None:
            parser.error("--output required")
        result = analyze_files(args.operational_dir, args.root, args.output)
        print(json.dumps({"cases": result["cases"], "canonical_rows_by_factory": result["canonical_rows_by_factory"]}))
    else:
        if args.truth_dir is None or args.output is None:
            parser.error("--truth-dir and --output required")
        result = score_files(args.output.with_name("warehouse_decisions.json"), args.truth_dir, args.output)
        print(json.dumps({k: v["eligible_strong_drift"] for k, v in result["variants"].items()}))


if __name__ == "__main__":
    main()

