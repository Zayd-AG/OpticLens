"""Build deterministic analysis evidence from canonical warehouse rows only.

This module has no truth labels, fault configuration, or simulator import.
Certificate metadata is operational registry input supplied by the caller.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta, timezone

from .baseline import Evidence
from .environment import regress
from .improved import EvidenceV2
from .warehouse import AnalysisMeasurement


def _warehouse_time(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return parsed.replace(tzinfo=timezone.utc) if parsed.tzinfo is None else parsed.astimezone(timezone.utc)


def build_case_evidence(case: dict, rows: list[AnalysisMeasurement]) -> tuple[Evidence, EvidenceV2]:
    nominal = float(case["certificate"]["nominal_value"])
    cert_id = case["certificate"]["id"]
    start = datetime.fromisoformat(case["start_time"].replace("Z", "+00:00"))
    cutoff = start + timedelta(days=1)
    valid_from = datetime.fromisoformat(case["certificate"]["valid_from"].replace("Z", "+00:00"))
    valid_to = datetime.fromisoformat(case["certificate"]["valid_to"].replace("Z", "+00:00"))
    refs = sorted((r for r in rows if r.reference_id == cert_id), key=lambda r: r.device_time)
    if not refs or any(r.product_id is not None or r.lot_id is not None for r in refs):
        raise ValueError("missing or malformed reference cohort")
    certificate_valid = all(valid_from <= _warehouse_time(r.device_time) < valid_to
                            for r in refs)
    baseline_ref = tuple(r.value - nominal for r in refs
                         if _warehouse_time(r.device_time) < cutoff)
    current_ref = tuple(r.value - nominal for r in refs
                        if _warehouse_time(r.device_time) >= cutoff)
    production = [r for r in rows if r.lot_id == case["case_id"]]
    groups: dict[str, dict[int, list[AnalysisMeasurement]]] = defaultdict(lambda: defaultdict(list))
    for row in production:
        if row.reference_id is not None or row.product_id is None:
            raise ValueError("invalid production cohort")
        kind, index = row.product_id.rsplit(":", 1)
        groups[kind][int(index)].append(row)

    def station_differences(kind: str) -> tuple[float, ...]:
        result = []
        for index, pair in sorted(groups[kind].items()):
            if len(pair) != 2 or {r.instrument_id for r in pair} != {case["suspect_id"], case["peer_id"]}:
                raise ValueError(f"unmatched station pair {kind}:{index}")
            suspect = next(r.value for r in pair if r.instrument_id == case["suspect_id"])
            peer = next(r.value for r in pair if r.instrument_id == case["peer_id"])
            result.append(suspect - peer)
        return tuple(result)

    peer_base = station_differences("peer_baseline")
    peer_current = station_differences("peer_current")
    if len(baseline_ref) != 40 or len(peer_base) != 24 or len(peer_current) != 16:
        raise ValueError("incomplete frozen reference or matched-peer cohort")
    batch = []
    for index, pair in sorted(groups["batch"].items()):
        if len(pair) != 2 or len({r.instrument_id for r in pair}) != 2:
            raise ValueError(f"batch recheck missing independent station {index}")
        batch.append(sum(r.value for r in pair) / 2 - nominal)
    operators = []
    for index, pair in sorted(groups["operator"].items()):
        if len(pair) != 2 or {r.operator_id for r in pair} != {case["primary_operator"], case["secondary_operator"]}:
            raise ValueError(f"operator repeat pair missing {index}")
        primary = next(r.value for r in pair if r.operator_id == case["primary_operator"])
        secondary = next(r.value for r in pair if r.operator_id == case["secondary_operator"])
        operators.append(primary - secondary)
    if len(batch) != 12 or len(operators) != 12:
        raise ValueError("incomplete batch or operator cohort")
    environment = [group[0] for _, group in sorted(groups["environment"].items())]
    if len(environment) != 16 or any(r.ambient_temp_c is None for r in environment):
        raise ValueError("incomplete environmental cohort")
    regression = regress([r.value - nominal for r in environment],
                         {"temperature_c": [r.ambient_temp_c for r in environment]})
    original = Evidence(baseline_ref, current_ref, len(baseline_ref), len(current_ref), True,
                        peer_current, tuple(batch), regression.coefficients[1],
                        regression.standard_errors[1], tuple(operators), certificate_valid, 0.1)
    improved = EvidenceV2(baseline_ref, current_ref, peer_base, peer_current, certificate_valid,
                          float(case["certificate"]["uncertainty"]), tuple(batch), tuple(operators),
                          regression.coefficients[1], regression.standard_errors[1], 0.1)
    return original, improved

