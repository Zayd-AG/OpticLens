from __future__ import annotations

import json
import tempfile
from dataclasses import replace
from pathlib import Path

from services.analysis.improved import EvidenceV2, cusum, investigate_v2, reference_residuals
from services.simulator.simulator import SimulatorConfig, generate


def test_cusum_detects_persistent_small_shift():
    flags = cusum(tuple([0.0] * 15 + [1.0] * 20), 0, 1, 1, 5)
    assert not any(flags[:15])
    assert any(flags[15:])


def test_independent_peer_trend_and_reference_confirm_drift():
    baseline = tuple([-.08, .08] * 20)
    current = tuple(0.02 * i + (-.03 if i % 2 else .03) for i in range(16))
    peer_base = tuple([-.04, .04] * 12)
    peer_current = tuple(0.02 * i + (-.02 if i % 2 else .02) for i in range(16))
    e = EvidenceV2(baseline, current, peer_base, peer_current, True, .04)
    result = investigate_v2(e, with_reference=True)
    assert result.cause == "instrument_drift"
    assert "matched_peer_trend" in result.signals
    no_ref = investigate_v2(e, with_reference=False)
    assert no_ref.cause == "insufficient_evidence" and no_ref.anomaly_detected
    assert investigate_v2(replace(e, reference_certificate_valid=False), with_reference=True).cause == "insufficient_evidence"


def test_reference_join_rejects_expired_certificate_and_keeps_truth_separate():
    raw = json.loads(Path("configs/demo.json").read_text())
    raw.update(reference_every_days=1, reference_expired_fraction=.5)
    with tempfile.TemporaryDirectory() as root:
        p = Path(root)
        generate(SimulatorConfig.from_dict(raw), p / "op", p / "truth")
        events = [json.loads(line) for line in (p / "op" / "reference_measurements.ndjson").read_text().splitlines()]
        artefacts = json.loads((p / "op" / "metadata.json").read_text())["reference_artefacts"]
        accepted, rejected = reference_residuals(events, artefacts)
        assert accepted and rejected["expired_certificate"] > 0
        assert len(accepted) + rejected["expired_certificate"] == len(events)
        assert all(x.uncertainty > 0 for x in accepted)
        assert all(not hasattr(x, "fault_ids") for x in accepted)

