"""Numerical and decision regression checks for Phase 3."""

from __future__ import annotations

from dataclasses import replace
from math import isclose

import pytest

from services.analysis.agreement import matched_agreement
from services.analysis.baseline import Evidence, investigate
from services.analysis.distributions import t_critical, t_two_sided_p
from services.analysis.environment import regress
from services.analysis.evaluate import evaluate
from services.analysis.ewma import ewma
from services.analysis.gauge import crossed_anova
from services.analysis.spc import fit_individuals, screen


def test_balanced_anova_hand_calculation():
    # Additive 2x2x2 table: part means 10/14, operator means 11/13,
    # cell repeats differ by +/- 1. MS(part)=32, MS(op)=8, MS(int)=0, MS(e)=2.
    rows = [(part, op, p + o + error)
            for part, p in (("a", 10), ("b", 14))
            for op, o in (("x", -1), ("y", 1))
            for error in (-1, 1)]
    result = crossed_anova(rows)
    assert result.mean_squares == {"part": 32.0, "operator": 8.0, "interaction": 0.0, "repeat": 2.0}
    assert result.variance == {"repeatability": 2.0, "operator_part": 0.0,
                               "reproducibility": 2.0, "part_to_part": 8.0}
    assert result.total_gauge_variance == 4


def test_gauge_rejects_unbalanced_and_missing_cells():
    with pytest.raises(ValueError):
        crossed_anova([("a", "x", 1), ("a", "y", 2), ("b", "x", 3)])


def test_spc_frozen_limits_and_specification():
    baseline = [(-1 if i % 2 else 1) for i in range(20)]
    limits = fit_individuals(baseline)
    assert isclose(limits.sigma, 2 / 1.128)
    signals = screen([0, 7], limits, specification=(-10, 10), previous=0)
    assert signals[1].shift and signals[1].variance
    assert signals[1].specification_breach is False


def test_ewma_finite_sample_formula():
    points = ewma([1, 1], 0, 1, 0.2, 3)
    assert isclose(points[0].value, 0.2)
    assert isclose(points[0].upper, 0.6)
    assert isclose(points[1].upper, 3 * (0.2 ** 2 + 0.16 ** 2) ** 0.5)
    assert ewma([5], 0, 1)[0].alarm


def test_t_distribution_reference_values():
    # t(1)=1 has two-sided p=.5; t critical df=10 at 95% is 2.228139.
    assert isclose(t_two_sided_p(1, 1), 0.5, rel_tol=1e-11)
    assert isclose(t_critical(10), 2.228139, rel_tol=1e-6)


def test_agreement_correlation_is_not_agreement():
    result = matched_agreement([(x + 5, x) for x in (1, 2, 3, 4)])
    assert isclose(result.pearson_r, 1)
    assert result.mean_difference == 5
    assert result.bland_altman_limits == (5, 5)
    assert result.paired_p is None  # zero difference variance; inferential test undefined


def test_regression_known_coefficients():
    x = list(range(12))
    y = [2 + 3 * v + (0.1 if v % 2 else -0.1) for v in x]
    result = regress(y, {"temperature_c": x})
    assert isclose(result.coefficients[1], 3, abs_tol=0.01)
    assert result.ci95[1][0] < 3 < result.ci95[1][1]
    assert result.p_values[1] < 1e-8
    with pytest.raises(ValueError):
        regress(y, {"x": x, "duplicate": x})


def test_reference_gate_and_combined_fault():
    e = Evidence(tuple([-.08, .08] * 20), tuple([.25, .35] * 8), 8, 4, True,
                 batch_peer_differences=tuple([.3] * 12), certificate_valid=True)
    assert investigate(e).cause == "combined_faults"
    assert investigate(replace(e, certificate_valid=False)).cause == "insufficient_evidence"


def test_reference_shift_without_matched_peer_is_inconclusive():
    e = Evidence(tuple([-.08, .08] * 20), tuple([.25, .35] * 8), 8, 4, True,
                 certificate_valid=True)
    assert investigate(e).cause == "insufficient_evidence"


def test_heldout_study_reproducible_and_complete():
    first = evaluate((701,))
    assert first == evaluate((701,))
    assert first["cases"] == 3 * 3 * 3 * 9
    assert sum(sum(row.values()) for row in first["confusion"].values()) == first["cases"]

