"""Retrospective onset estimate after the frozen Phase 3 CUSUM alarms.

Detection uses the existing CUSUM unchanged. The onset estimate minimizes a
two-segment squared-error objective over observations available by the first
alarm; it is not an independent detector or a causal diagnosis.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from math import isfinite

from .improved import cusum
from .spc import fit_individuals


@dataclass(frozen=True)
class ChangePoint:
    status: str
    onset_index: int | None
    first_alarm_index: int | None
    detection_delay_observations: int | None
    method: str = "frozen_cusum_then_two_segment_sse_v1"

    def asdict(self) -> dict:
        return asdict(self)


def estimate_onset(baseline: list[float], current: list[float]) -> ChangePoint:
    if len(baseline) < 20 or len(current) < 8 or not all(isfinite(x) for x in (*baseline,*current)):
        return ChangePoint("insufficient_data",None,None,None)
    try:
        limits = fit_individuals(baseline)
    except ValueError:
        return ChangePoint("invalid_baseline",None,None,None)
    alarms = cusum(tuple(current),limits.center,limits.sigma,1.0,5.0)
    first = next((i for i,alarm in enumerate(alarms) if alarm),None)
    if first is None:
        return ChangePoint("no_detected_change",None,None,None)
    observed = current[:first+1]
    # A short pre-alarm sequence cannot identify a unique onset reliably.
    if len(observed) < 6:
        return ChangePoint("detected_onset_uncertain",None,first,None)
    best = None
    for onset in range(2,len(observed)-2):
        post = observed[onset:]
        mean_post = sum(post)/len(post)
        score = sum((x-limits.center)**2 for x in observed[:onset]) + sum((x-mean_post)**2 for x in post)
        if best is None or score < best[0]:
            best = (score,onset)
    onset = best[1]
    return ChangePoint("detected",onset,first,first-onset)
