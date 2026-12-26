"""Phase 1 synthetic data generator. No warehouse or streaming dependencies."""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import math
import random
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterator

LOGGER = logging.getLogger("optitrace.simulator")
NAMESPACE = uuid.UUID("9e4c5071-c8f3-4aa3-bec8-7dc83e4b2a69")


@dataclass(frozen=True)
class Metric:
    code: str
    unit: str
    minimum: float
    maximum: float
    center: float
    product_sd: float
    batch_sd: float
    instrument_sd: float
    noise_sd: float
    environment_per_c: float
    operator_sd: float


METRICS: tuple[Metric, ...] = (
    Metric("optical_transmission", "percent", 0.0, 100.0, 94.0, 0.8, 0.35, 0.12, 0.10, -0.025, 0.04),
    Metric("alignment_error", "mrad", 0.0, 5.0, 0.40, 0.055, 0.025, 0.012, 0.015, 0.004, 0.006),
    Metric("resolution", "lp/mm", 0.0, 200.0, 82.0, 3.0, 1.4, 0.5, 0.7, -0.10, 0.25),
)
METRIC_BY_CODE = {m.code: m for m in METRICS}
FAULT_TARGETS = {
    "gradual_drift": "instrument",
    "sudden_bias": "instrument",
    "increased_noise": "instrument",
    "defective_batch": "batch",
    "environment_shift": "factory",
    "operator_bias": "operator",
}


@dataclass(frozen=True)
class Fault:
    kind: str
    target: str
    metric_code: str | None
    magnitude: float
    start_fraction: float = 0.0
    end_fraction: float = 1.0

    @classmethod
    def from_dict(cls, raw: dict[str, Any], counts: dict[str, int]) -> Fault:
        allowed = {"kind", "target", "metric_code", "magnitude", "start_fraction", "end_fraction"}
        if set(raw) - allowed:
            raise ValueError(f"unknown fault fields: {sorted(set(raw) - allowed)}")
        kind = raw.get("kind")
        if kind not in FAULT_TARGETS:
            raise ValueError(f"unsupported fault kind: {kind}")
        target = raw.get("target")
        target_type = FAULT_TARGETS[kind]
        if not isinstance(target, str) or not target.startswith(target_type + ":"):
            raise ValueError(f"{kind} requires {target_type}:<index> target")
        try:
            target_index = int(target.split(":", 1)[1])
        except ValueError as exc:
            raise ValueError(f"invalid fault target: {target}") from exc
        if target_index < 0 or target_index >= counts[target_type]:
            raise ValueError(f"fault target out of range: {target}")
        metric_code = raw.get("metric_code")
        if kind == "environment_shift":
            if metric_code is not None:
                raise ValueError("environment_shift applies to all metrics; omit metric_code")
        elif metric_code not in METRIC_BY_CODE:
            raise ValueError(f"invalid fault metric: {metric_code}")
        magnitude = float(raw.get("magnitude"))
        start = float(raw.get("start_fraction", 0.0))
        end = float(raw.get("end_fraction", 1.0))
        if not all(math.isfinite(x) for x in (magnitude, start, end)):
            raise ValueError("fault values must be finite")
        if not 0.0 <= start < end <= 1.0:
            raise ValueError("fault interval must satisfy 0 <= start < end <= 1")
        if kind == "defective_batch" and (start != 0.0 or end != 1.0):
            raise ValueError("defective_batch is an intrinsic batch quality shift and must span the full history")
        if kind == "increased_noise" and magnitude < 0:
            raise ValueError("increased_noise magnitude must be nonnegative")
        return cls(kind, target, metric_code, magnitude, start, end)

    def active(self, fraction: float) -> bool:
        if self.kind == "gradual_drift":
            return fraction >= self.start_fraction
        return self.start_fraction <= fraction <= self.end_fraction

    def contribution(self, fraction: float) -> float:
        if not self.active(fraction):
            return 0.0
        if self.kind == "gradual_drift":
            progress = min((fraction - self.start_fraction) / (self.end_fraction - self.start_fraction), 1.0)
            return self.magnitude * progress
        return self.magnitude


@dataclass(frozen=True)
class SimulatorConfig:
    seed: int = 20260101
    factories: int = 3
    instruments: int = 80
    operators_per_factory: int = 4
    batches: int = 200
    parts_per_batch: int = 100
    days: int = 90
    measurements: int = 1_000_000
    start_time: str = "2026-01-01T00:00:00Z"
    matched_fraction: float = 0.10
    rr_parts: int = 10
    rr_instruments: int = 3
    rr_operators: int = 2
    rr_repeats: int = 2
    scenario_split: str = "development"
    reference_every_days: int = 0
    reference_missing_fraction: float = 0.0
    reference_expired_fraction: float = 0.0
    reference_uncertainty_multiplier: float = 0.5
    metadata_defects: dict[str, float] = field(default_factory=dict)
    faults: tuple[Fault, ...] = field(default_factory=tuple)

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> SimulatorConfig:
        fields = set(cls.__dataclass_fields__)
        if set(raw) - fields:
            raise ValueError(f"unknown config fields: {sorted(set(raw) - fields)}")
        values = {name: raw.get(name, getattr(cls(), name)) for name in fields if name != "faults"}
        for name in ("seed", "factories", "instruments", "operators_per_factory", "batches",
                     "parts_per_batch", "days", "measurements", "rr_parts", "rr_instruments",
                     "rr_operators", "rr_repeats", "reference_every_days"):
            if isinstance(values[name], bool) or not isinstance(values[name], int):
                raise ValueError(f"{name} must be an integer")
        for name in ("factories", "instruments", "operators_per_factory", "batches",
                     "parts_per_batch", "days", "measurements", "rr_parts", "rr_instruments",
                     "rr_operators", "rr_repeats"):
            if values[name] <= 0:
                raise ValueError(f"{name} must be positive")
        if values["instruments"] < values["factories"] * values["rr_instruments"]:
            raise ValueError("not enough instruments for balanced factory Gauge R&R")
        if values["parts_per_batch"] < values["rr_parts"]:
            raise ValueError("rr_parts exceeds parts_per_batch")
        if values["operators_per_factory"] < values["rr_operators"]:
            raise ValueError("rr_operators exceeds operators_per_factory")
        rr_count = values["rr_parts"] * values["rr_instruments"] * values["rr_operators"] * values["rr_repeats"] * len(METRICS)
        if values["measurements"] < rr_count:
            raise ValueError(f"measurements must be at least {rr_count} for Gauge R&R")
        match_fraction = values["matched_fraction"]
        if isinstance(match_fraction, bool) or not isinstance(match_fraction, (int, float)) or not 0 <= match_fraction <= 0.5:
            raise ValueError("matched_fraction must be between 0 and 0.5")
        if values["scenario_split"] not in ("development", "heldout"):
            raise ValueError("scenario_split must be development or heldout")
        if values["reference_every_days"] < 0:
            raise ValueError("reference_every_days must be nonnegative")
        for name in ("reference_missing_fraction", "reference_expired_fraction"):
            if not isinstance(values[name], (int, float)) or not 0 <= values[name] <= 1:
                raise ValueError(f"{name} must be between zero and one")
        allowed_defects = {"missing_operator", "missing_batch", "missing_instrument",
                           "missing_unit", "missing_environment", "missing_calibration_reference",
                           "unknown_station_alias"}
        defects = values["metadata_defects"]
        if not isinstance(defects, dict) or set(defects) - allowed_defects or any(
                not isinstance(rate,(int,float)) or isinstance(rate,bool) or not math.isfinite(rate)
                or not 0 <= rate <= 1 for rate in defects.values()):
            raise ValueError("metadata_defects requires known names with rates from zero to one")
        if not math.isfinite(values["reference_uncertainty_multiplier"]) or values["reference_uncertainty_multiplier"] <= 0:
            raise ValueError("reference_uncertainty_multiplier must be positive and finite")
        start = datetime.fromisoformat(values["start_time"].replace("Z", "+00:00"))
        if start.tzinfo is None or start.utcoffset() != timedelta(0):
            raise ValueError("start_time must be UTC")
        counts = {"instrument": values["instruments"], "batch": values["batches"],
                  "factory": values["factories"], "operator": values["factories"] * values["operators_per_factory"]}
        fault_values = raw.get("faults", [])
        if not isinstance(fault_values, list):
            raise ValueError("faults must be a list")
        values["faults"] = tuple(Fault.from_dict(f, counts) for f in fault_values)
        return cls(**values)


def _id(name: str) -> str:
    return str(uuid.uuid5(NAMESPACE, name))


def _stable_rng(seed: int, name: str) -> random.Random:
    digest = hashlib.sha256(f"{seed}:{name}".encode("utf-8")).digest()
    return random.Random(int.from_bytes(digest[:8], "big"))


def _json_line(value: dict[str, Any]) -> bytes:
    return (json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False) + "\n").encode("utf-8")


def _timestamp(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z")


def _metadata_defect(event: dict[str, Any], rates: dict[str, float], rng: random.Random,
                     *, reference: bool = False) -> list[str]:
    """Mutate only emitted operational metadata; never infer or fill a value."""
    applied = []
    for name, rate in sorted(rates.items()):
        if name == "missing_calibration_reference" and not reference:
            continue
        if reference and name == "missing_batch":
            continue
        if rng.random() >= rate:
            continue
        applied.append(name)
        if name == "missing_operator":
            event["operator_id"] = None
            event["schema_version"] = 2
        elif name == "missing_batch":
            event["lot_id"] = None
            event["schema_version"] = 2
        elif name == "missing_instrument":
            event.pop("instrument_id", None)
            event["schema_version"] = 2
        elif name == "missing_unit":
            event.pop("unit", None)
            event["schema_version"] = 2
        elif name == "missing_environment":
            event["ambient_temp_c"] = None
            event["schema_version"] = 2
        elif name == "missing_calibration_reference":
            event["reference_id"] = None
            event["schema_version"] = 2
        elif name == "unknown_station_alias":
            event["source_station_id"] = "UNKNOWN-" + str(event.get("instrument_id") or "missing")[:8]
            event["instrument_id"] = None
            event["schema_version"] = 2
    return applied


def _metadata(config: SimulatorConfig) -> dict[str, Any]:
    start = datetime.fromisoformat(config.start_time.replace("Z", "+00:00"))
    factories = [{"id": _id(f"factory:{i}"), "code": f"F{i + 1:02d}", "name": f"Synthetic factory {i + 1}"}
                 for i in range(config.factories)]
    instruments = [{"id": _id(f"instrument:{i}"), "factory_id": factories[i % config.factories]["id"],
                    "serial": f"SIM-{i + 1:04d}", "instrument_type": "optical_bench",
                    "installed_at": _timestamp(start - timedelta(days=30))}
                   for i in range(config.instruments)]
    operators = [{"id": _id(f"operator:{i}"), "factory_id": factories[i // config.operators_per_factory]["id"],
                  "operator_code": f"OP-{i + 1:03d}"}
                 for i in range(config.factories * config.operators_per_factory)]
    batches = [{"id": _id(f"batch:{i}"), "factory_id": factories[i % config.factories]["id"],
                "batch_code": f"B{i + 1:04d}", "recipe_id": "R01",
                "started_at": _timestamp(start - timedelta(days=1))}
               for i in range(config.batches)]
    products = [{"id": _id(f"product:{b}:{p}"), "batch_id": batches[b]["id"],
                 "product_code": f"P{b + 1:04d}-{p + 1:03d}", "part_number": p + 1}
                for b in range(config.batches) for p in range(config.parts_per_batch)]
    metrics = [{"code": m.code, "canonical_unit": m.unit, "decimal_scale": 4,
                "min_value": m.minimum, "max_value": m.maximum,
                "direction": "lower" if m.code == "alignment_error" else "higher"} for m in METRICS]
    return {"factories": factories, "instruments": instruments, "operators": operators,
            "manufacturing_batches": batches, "products": products, "metrics": metrics}


def _rr_plan(config: SimulatorConfig) -> Iterator[tuple[int, int, int, int, Metric]]:
    # Factory 0, batch 0. Full crossing makes every part measurable by each operator/instrument.
    for part in range(config.rr_parts):
        for metric in METRICS:
            for instrument_local in range(config.rr_instruments):
                instrument = instrument_local * config.factories
                for operator_local in range(config.rr_operators):
                    operator = operator_local
                    for _repeat in range(config.rr_repeats):
                        yield 0, part, instrument, operator, metric


def _effect(config: SimulatorConfig, metric: Metric, batch_index: int, part_index: int,
            instrument_index: int, operator_index: int, factory_index: int, fraction: float,
            noise_rng: random.Random, quality_cache: dict[tuple[int, int, str], float]) -> tuple[float, float, list[str], float]:
    key = (batch_index, part_index, metric.code)
    if key not in quality_cache:
        batch_effect = _stable_rng(config.seed, f"batch:{batch_index}:{metric.code}").gauss(0, metric.batch_sd)
        part_effect = _stable_rng(config.seed, f"part:{batch_index}:{part_index}:{metric.code}").gauss(0, metric.product_sd)
        quality_cache[key] = metric.center + batch_effect + part_effect
    true_quality = quality_cache[key]
    bias = _stable_rng(config.seed, f"instrument:{instrument_index}:{metric.code}").gauss(0, metric.instrument_sd)
    operator = _stable_rng(config.seed, f"operator:{operator_index}:{metric.code}").gauss(0, metric.operator_sd)
    temperature = 22.0 + 2.0 * math.sin(2.0 * math.pi * (fraction * config.days / 7.0 + factory_index / 3.0))
    drift = 0.0
    noise_scale = 1.0
    labels: list[str] = []
    targets = {"batch": batch_index, "instrument": instrument_index,
               "operator": operator_index, "factory": factory_index}
    for fault_index, fault in enumerate(config.faults):
        target_type, target_number = fault.target.split(":", 1)
        if targets[target_type] != int(target_number) or not fault.active(fraction):
            continue
        if fault.metric_code is not None and fault.metric_code != metric.code:
            continue
        contribution = fault.contribution(fraction)
        if fault.kind == "defective_batch":
            true_quality += contribution
        elif fault.kind in ("gradual_drift", "sudden_bias"):
            drift += contribution
        elif fault.kind == "increased_noise":
            noise_scale += contribution
        elif fault.kind == "operator_bias":
            operator += contribution
        elif fault.kind == "environment_shift":
            temperature += contribution
        labels.append(f"fault:{fault_index}")
    environment = metric.environment_per_c * (temperature - 22.0)
    observed = true_quality + bias + drift + environment + operator + noise_rng.gauss(0, metric.noise_sd * noise_scale)
    if not metric.minimum <= observed <= metric.maximum:
        raise ValueError(f"generated {metric.code}={observed} outside [{metric.minimum}, {metric.maximum}]; adjust config")
    return observed, temperature, labels, true_quality


def generate(config: SimulatorConfig, operational_dir: Path, truth_dir: Path) -> dict[str, Any]:
    operational_dir = operational_dir.resolve()
    truth_dir = truth_dir.resolve()
    if operational_dir == truth_dir or operational_dir in truth_dir.parents or truth_dir in operational_dir.parents:
        raise ValueError("operational and truth directories must be disjoint")
    if operational_dir.exists() or truth_dir.exists():
        raise FileExistsError("output directories must not exist; choose new paths")
    operational_dir.mkdir(parents=True)
    truth_dir.mkdir(parents=True)
    metadata = _metadata(config)
    reference_artefacts = []
    start = datetime.fromisoformat(config.start_time.replace("Z", "+00:00"))
    if config.reference_every_days:
        for metric in METRICS:
            reference_artefacts.append({
                "id": _id(f"reference:{metric.code}"), "metric_code": metric.code,
                "nominal_value": f"{metric.center:.4f}",
                "uncertainty": f"{metric.noise_sd * config.reference_uncertainty_multiplier:.4f}",
                "valid_from": _timestamp(start - timedelta(days=30)),
                "valid_to": _timestamp(start + timedelta(days=config.days + 30)),
                "certificate_ref": f"SYNTH-{metric.code}-V1", "unit": metric.unit,
            })
        metadata["reference_artefacts"] = reference_artefacts
    (operational_dir / "metadata.json").write_bytes(_json_line(metadata))
    fault_bytes = _json_line({"scenario_split": config.scenario_split,
                              "faults": [f.__dict__ for f in config.faults]})
    (truth_dir / "faults.json").write_bytes(fault_bytes)
    factories = metadata["factories"]
    instruments = metadata["instruments"]
    operators = metadata["operators"]
    batches = metadata["manufacturing_batches"]
    products = metadata["products"]
    rng = random.Random(config.seed)
    quality_cache: dict[tuple[int, int, str], float] = {}
    sequences = [0] * config.instruments
    boots = [_id(f"boot:{config.seed}:{i}") for i in range(config.instruments)]
    rr = list(_rr_plan(config))
    event_hash = hashlib.sha256()
    truth_hash = hashlib.sha256()
    labeled_count = 0
    matched_count = 0
    defect_counts = {name: 0 for name in config.metadata_defects}
    next_match: tuple[int, int, int, int, Metric] | None = None
    with (operational_dir / "measurements.ndjson").open("wb") as events, (truth_dir / "event_labels.ndjson").open("wb") as labels_out:
        for index in range(config.measurements):
            fraction = index / max(config.measurements - 1, 1)
            if index < len(rr):
                batch_index, part_index, instrument_index, operator_index, metric = rr[index]
            elif next_match is not None:
                batch_index, part_index, instrument_index, operator_index, metric = next_match
                next_match = None
                matched_count += 1
            else:
                batch_index = rng.randrange(config.batches)
                factory_index = batch_index % config.factories
                part_index = rng.randrange(config.parts_per_batch)
                candidates = list(range(factory_index, config.instruments, config.factories))
                instrument_index = rng.choice(candidates)
                operator_index = factory_index * config.operators_per_factory + rng.randrange(config.operators_per_factory)
                metric = METRICS[index % len(METRICS)]
                if (rng.random() < config.matched_fraction and index + 1 < config.measurements
                        and len(candidates) >= 2):
                    peer = rng.choice([candidate for candidate in candidates if candidate != instrument_index])
                    peer_operator = factory_index * config.operators_per_factory + rng.randrange(config.operators_per_factory)
                    next_match = (batch_index, part_index, peer, peer_operator, metric)
            factory_index = batch_index % config.factories
            if instrument_index % config.factories != factory_index:
                raise AssertionError("instrument/factory assignment mismatch")
            if operator_index // config.operators_per_factory != factory_index:
                raise AssertionError("operator/factory assignment mismatch")
            observed, temperature, active_labels, _true_quality = _effect(
                config, metric, batch_index, part_index, instrument_index, operator_index,
                factory_index, fraction, rng, quality_cache)
            device_time = start + timedelta(seconds=fraction * config.days * 86400)
            boot_id = boots[instrument_index]
            sample_seq = sequences[instrument_index]
            sequences[instrument_index] += 1
            instrument_id = instruments[instrument_index]["id"]
            measurement_id = str(uuid.uuid5(NAMESPACE, f"{instrument_id}:{boot_id}:{sample_seq}"))
            product = products[batch_index * config.parts_per_batch + part_index]
            event = {
                "schema_version": 1, "measurement_id": measurement_id,
                "instrument_id": instrument_id, "factory_id": factories[factory_index]["code"],
                "boot_id": boot_id, "sample_seq": sample_seq,
                "cycle_id": _id(f"cycle:{config.seed}:{index}"),
                "device_time": _timestamp(device_time),
                "collector_time": _timestamp(device_time + timedelta(seconds=1)),
                "product_id": product["product_code"], "lot_id": batches[batch_index]["batch_code"],
                "recipe_id": batches[batch_index]["recipe_id"],
                "operator_id": operators[operator_index]["id"],
                "ambient_temp_c": f"{temperature:.3f}",
                "metric_code": metric.code, "value_decimal": f"{observed:.4f}",
                "unit": metric.unit, "device_status": "ok", "reference_id": None,
                "supersedes_measurement_id": None,
            }
            if config.metadata_defects:
                for name in _metadata_defect(event, config.metadata_defects,
                                             _stable_rng(config.seed, f"metadata:{index}")):
                    defect_counts[name] += 1
            encoded = _json_line(event)
            events.write(encoded)
            event_hash.update(encoded)
            if active_labels:
                label_line = _json_line({"measurement_id": measurement_id, "fault_ids": active_labels})
                labels_out.write(label_line)
                truth_hash.update(label_line)
                labeled_count += 1
    reference_count = 0
    if config.reference_every_days:
        # References are separate operational events, with the same stable
        # instrument boot/sequence identity scheme as production measurements.
        with (operational_dir / "reference_measurements.ndjson").open("wb") as output:
            reference_sequences = [0] * config.instruments
            reference_boots = [_id(f"reference-boot:{config.seed}:{i}") for i in range(config.instruments)]
            for day in range(0, config.days, config.reference_every_days):
                for instrument_index, instrument in enumerate(instruments):
                    factory_index = instrument_index % config.factories
                    operator_index = factory_index * config.operators_per_factory
                    for metric_index, metric in enumerate(METRICS):
                        rng_ref = _stable_rng(config.seed, f"reference:{day}:{instrument_index}:{metric.code}")
                        if rng_ref.random() < config.reference_missing_fraction:
                            continue
                        fraction = (day + 0.5) / config.days
                        nominal = metric.center
                        bias = _stable_rng(config.seed, f"instrument:{instrument_index}:{metric.code}").gauss(0, metric.instrument_sd)
                        temperature = 22.0 + 2.0 * math.sin(2.0 * math.pi * ((day + 0.5) / 7.0 + factory_index / 3.0))
                        drift, noise_scale, operator_effect = 0.0, 1.0, 0.0
                        labels_ref = []
                        for fault_index, fault in enumerate(config.faults):
                            target_type, target_index = fault.target.split(":", 1)
                            match = ((target_type == "instrument" and int(target_index) == instrument_index)
                                     or (target_type == "factory" and int(target_index) == factory_index)
                                     or (target_type == "operator" and int(target_index) == operator_index))
                            if not match or (fault.metric_code is not None and fault.metric_code != metric.code) or not fault.active(fraction):
                                continue
                            effect = fault.contribution(fraction)
                            if fault.kind in ("gradual_drift", "sudden_bias"):
                                drift += effect
                            elif fault.kind == "increased_noise":
                                noise_scale += effect
                            elif fault.kind == "environment_shift":
                                temperature += effect
                            elif fault.kind == "operator_bias":
                                operator_effect += effect
                            else:
                                continue
                            labels_ref.append(f"fault:{fault_index}")
                        observed = (nominal + bias + drift + metric.environment_per_c * (temperature - 22)
                                    + operator_effect + rng_ref.gauss(0, metric.noise_sd * noise_scale))
                        if not metric.minimum <= observed <= metric.maximum:
                            raise ValueError("reference reading outside metric range; adjust faults")
                        sample_seq = reference_sequences[instrument_index]
                        reference_sequences[instrument_index] += 1
                        measurement_id = str(uuid.uuid5(NAMESPACE, f"{instrument['id']}:{reference_boots[instrument_index]}:{sample_seq}"))
                        device_time = start + timedelta(days=day, hours=12)
                        artefact = reference_artefacts[metric_index]
                        certificate_expired = rng_ref.random() < config.reference_expired_fraction
                        if certificate_expired:
                            # The event remains valid evidence, but analysis
                            # must reject the expired certificate for attribution.
                            artefact_id = _id(f"expired-reference:{metric.code}")
                        else:
                            artefact_id = artefact["id"]
                        event = {
                            "schema_version": 1, "measurement_id": measurement_id,
                            "instrument_id": instrument["id"], "factory_id": factories[factory_index]["code"],
                            "boot_id": reference_boots[instrument_index], "sample_seq": sample_seq,
                            "cycle_id": _id(f"reference-cycle:{config.seed}:{day}:{instrument_index}:{metric.code}"),
                            "device_time": _timestamp(device_time),
                            "collector_time": _timestamp(device_time + timedelta(seconds=1)),
                            "product_id": None, "lot_id": None, "recipe_id": "REF",
                            "operator_id": operators[operator_index]["id"],
                            "ambient_temp_c": f"{temperature:.3f}",
                            "metric_code": metric.code, "value_decimal": f"{observed:.4f}",
                            "unit": metric.unit, "device_status": "ok", "reference_id": artefact_id,
                            "supersedes_measurement_id": None,
                        }
                        if config.metadata_defects:
                            for name in _metadata_defect(event, config.metadata_defects,
                                                         _stable_rng(config.seed, f"reference-metadata:{day}:{instrument_index}:{metric.code}"),
                                                         reference=True):
                                defect_counts[name] += 1
                        output.write(_json_line(event))
                        reference_count += 1
                        if labels_ref:
                            label_line = _json_line({"measurement_id": measurement_id, "fault_ids": labels_ref})
                            labels_out_path = truth_dir / "reference_event_labels.ndjson"
                            with labels_out_path.open("ab") as reference_labels:
                                reference_labels.write(label_line)
        for metric in METRICS:
            reference_artefacts.append({
                "id": _id(f"expired-reference:{metric.code}"), "metric_code": metric.code,
                "nominal_value": f"{metric.center:.4f}",
                "uncertainty": f"{metric.noise_sd * config.reference_uncertainty_multiplier:.4f}",
                "valid_from": _timestamp(start - timedelta(days=60)),
                "valid_to": _timestamp(start - timedelta(days=1)),
                "certificate_ref": f"SYNTH-{metric.code}-EXPIRED", "unit": metric.unit,
            })
        (operational_dir / "metadata.json").write_bytes(_json_line(metadata))
    operational_manifest = {
        "schema_version": 1, "generator_version": "phase1.1", "seed": config.seed,
        "scenario_split": config.scenario_split, "measurements": config.measurements,
        "factories": config.factories, "instruments": config.instruments,
        "batches": config.batches, "days": config.days, "gauge_rr_measurements": len(rr),
        "matched_peer_measurements": matched_count,
        "events_sha256": event_hash.hexdigest(),
        "metadata_sha256": hashlib.sha256((operational_dir / "metadata.json").read_bytes()).hexdigest(),
    }
    if config.metadata_defects:
        operational_manifest["metadata_defects"] = defect_counts
    if config.reference_every_days:
        operational_manifest["reference_measurements"] = reference_count
        operational_manifest["reference_frequency_days"] = config.reference_every_days
        operational_manifest["metadata_sha256"] = hashlib.sha256((operational_dir / "metadata.json").read_bytes()).hexdigest()
        operational_manifest["reference_events_sha256"] = hashlib.sha256(
            (operational_dir / "reference_measurements.ndjson").read_bytes()).hexdigest()
    truth_manifest = {"schema_version": 1,
        "labeled_measurements": labeled_count, "labels_sha256": truth_hash.hexdigest(),
        "faults_sha256": hashlib.sha256(fault_bytes).hexdigest(),
        "operational_events_sha256": event_hash.hexdigest()}
    if config.reference_every_days:
        labels_ref_path = truth_dir / "reference_event_labels.ndjson"
        if not labels_ref_path.exists():
            labels_ref_path.write_bytes(b"")
        truth_manifest["reference_labels_sha256"] = hashlib.sha256(labels_ref_path.read_bytes()).hexdigest()
        truth_manifest["operational_reference_events_sha256"] = operational_manifest["reference_events_sha256"]
    (truth_dir / "manifest.json").write_bytes(_json_line(truth_manifest))
    (operational_dir / "manifest.json").write_bytes(_json_line(operational_manifest))
    LOGGER.info(json.dumps({"event": "generation_complete", "measurements": config.measurements,
                 "labeled": labeled_count, "events_sha256": event_hash.hexdigest()}))
    return operational_manifest


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate deterministic OptiTrace synthetic measurements")
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--operational-dir", type=Path, required=True)
    parser.add_argument("--truth-dir", type=Path, required=True)
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format='%(message)s')
    try:
        config = SimulatorConfig.from_dict(json.loads(args.config.read_text(encoding="utf-8")))
        generate(config, args.operational_dir, args.truth_dir)
    except (OSError, ValueError, TypeError, json.JSONDecodeError) as exc:
        LOGGER.error(json.dumps({"event": "generation_failed", "error": str(exc)}))
        parser.exit(2, f"generation failed: {exc}\n")

