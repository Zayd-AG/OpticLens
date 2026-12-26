from __future__ import annotations

import inspect
from pathlib import Path

from services.analysis.evaluate_remediation import _summary
from services.analysis.warehouse_cohorts import build_case_evidence
from services.analysis.improved import investigate_v2


def _row(prediction: str) -> dict:
    return {"truth": "instrument_drift", "prediction": prediction,
            "anomaly": prediction != "normal_control", "delay": None,
            "seed": 1, "magnitude": .25, "frequency": 1, "onset": 2,
            "station": 0, "certificate_valid": True, "reference_count": 12}


def test_eligibility_count_does_not_depend_on_prediction():
    clean = dict(_row("normal_control"), truth="normal_control")
    positive = _summary([_row("instrument_drift"), clean])["eligible_strong_drift"]
    negative = _summary([_row("insufficient_evidence"), clean])["eligible_strong_drift"]
    assert positive["n"] == negative["n"] == 1
    assert positive["correct"] == 1 and negative["correct"] == 0


def test_detector_and_warehouse_cohort_builder_have_no_truth_dependency():
    assert set(inspect.signature(build_case_evidence).parameters) == {"case", "rows"}
    package = Path(inspect.getfile(investigate_v2)).parent
    for name in ("improved.py", "warehouse_cohorts.py", "warehouse.py"):
        source = (package / name).read_text(encoding="utf-8")
        assert "restricted_truth" not in source
        assert "truth.json" not in source
        assert "from .evaluate" not in source
        assert "from .warehouse_fixture" not in source

