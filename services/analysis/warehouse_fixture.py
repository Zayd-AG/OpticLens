"""Operational fixture values for the frozen final synthetic case design.

This generator is evaluation-only. It writes truth to a separate scorer file;
warehouse cohort reconstruction never imports this module.
"""

from __future__ import annotations

import random
from dataclasses import dataclass

from .baseline import CAUSES, Evidence
from .environment import regress
from .improved import EvidenceV2


@dataclass(frozen=True)
class OperationalCase:
    original: Evidence
    improved: EvidenceV2
    current_indexes: tuple[int, ...]
    temperatures: tuple[float, ...]
    environmental_values: tuple[float, ...]


def make_case(seed: int, station: int, onset: int, magnitude: float,
              frequency: int, cause: str) -> OperationalCase:
    rng = random.Random(seed * 100003 + station * 997 + onset * 47 + int(magnitude * 100) * 13
                        + frequency * 719 + CAUSES.index(cause) * 7919)
    baseline = tuple(rng.gauss(0, 0.08) for _ in range(40))
    current_full = [rng.gauss(0, 0.08) for _ in range(16)]
    peer_baseline = tuple(rng.gauss(0, 0.055) for _ in range(24))
    peer_current = [rng.gauss(0, 0.055) for _ in range(16)]
    batch = [rng.gauss(0, 0.05) for _ in range(12)]
    operator = [rng.gauss(0, 0.05) for _ in range(12)]
    temperatures = [19.5 + i * 0.25 + rng.gauss(0, 0.2) for i in range(16)]
    env_y = [rng.gauss(0, 0.06) for _ in range(16)]
    if cause in ("instrument_drift", "combined_faults"):
        for i in range(16):
            contribution = magnitude * max(0, i - onset) / max(1, 15 - onset)
            current_full[i] += contribution
            peer_current[i] += contribution
    if cause == "instrument_bias":
        current_full = [x + magnitude for x in current_full]
        peer_current = [x + magnitude for x in peer_current]
    if cause == "increased_noise":
        current_full = [x * (1 + 9 * magnitude) for x in current_full]
    if cause in ("defective_batch", "combined_faults"):
        batch = [x + magnitude for x in batch]
    if cause == "operator_bias":
        operator = [x + magnitude for x in operator]
    if cause == "environmental_effect":
        env_y = [y + 0.08 * (t - 21.5) * (magnitude / 0.25) for y, t in zip(env_y, temperatures)]
    if cause == "insufficient_evidence":
        peer_current = [x + magnitude for x in peer_current]
    regression = regress(env_y, {"temperature_c": temperatures})
    expired = rng.random() < 0.08 or cause == "insufficient_evidence"
    missing = {i for i in range(16) if rng.random() < 0.08}
    indexes = tuple(i for i in range(0, 16, frequency) if i not in missing)
    current = tuple(current_full[i] for i in indexes)
    peer = tuple(peer_current)
    cert_valid = not expired
    original = Evidence(baseline, current, 40, len(current), True,
                        peer, tuple(batch), regression.coefficients[1], regression.standard_errors[1],
                        tuple(operator), cert_valid, 0.1)
    improved = EvidenceV2(baseline, current, peer_baseline, peer, cert_valid, 0.04,
                          tuple(batch), tuple(operator), regression.coefficients[1],
                          regression.standard_errors[1], 0.1)
    return OperationalCase(original, improved, indexes, tuple(temperatures), tuple(env_y))

