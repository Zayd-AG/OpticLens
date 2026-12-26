from services.analysis.evaluate_remediation import _observations
from services.analysis.warehouse_fixture import make_case


def test_operational_fixture_matches_frozen_final_case_generator():
    for cause in ("normal_control", "instrument_drift", "instrument_bias",
                  "increased_noise", "defective_batch", "environmental_effect",
                  "operator_bias", "combined_faults", "insufficient_evidence"):
        for frequency in (1, 2, 4):
            prior, improved, indexes = _observations(5101, 3, 6, .25, frequency, cause)
            row = make_case(5101, 3, 6, .25, frequency, cause)
            assert row.original == prior
            assert row.improved == improved
            assert row.current_indexes == indexes

