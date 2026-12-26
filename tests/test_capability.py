from math import isclose

import pytest

from services.analysis.capability import capability


def test_manual_two_sided_example():
    # Repeated alternating 9/11 has MRbar=2, sigma=2/1.128 exactly.
    baseline = [9., 11.] * 20
    current = [9., 11.] * 20
    result = capability(current, baseline, lower=0, upper=20)
    assert result.status == "available"
    assert result.n == 40 and result.mean == 10
    assert isclose(result.within_sigma, 2 / 1.128)
    assert isclose(result.cp, 20 / (6 * (2 / 1.128)))
    assert isclose(result.cpk, 10 / (3 * (2 / 1.128)))


def test_one_sided_and_no_spec():
    baseline = [9., 11.] * 20
    result = capability(baseline, baseline, lower=0, upper=None)
    assert result.status == "available" and result.cp is None
    assert isclose(result.cpk, 10 / (3 * (2 / 1.128)))
    with pytest.raises(ValueError):
        capability(baseline, baseline, lower=None, upper=None)


def test_unstable_insufficient_and_zero_variance():
    baseline = [9., 11.] * 20
    assert capability([10.] * 8, baseline, lower=0, upper=20).status == "insufficient_data"
    shifted = [16.] * 40
    result = capability(shifted, baseline, lower=0, upper=20)
    assert result.status == "unstable" and result.cp is None
    assert capability([10.] * 40, [10.] * 40, lower=0, upper=20).status == "zero_variance"
