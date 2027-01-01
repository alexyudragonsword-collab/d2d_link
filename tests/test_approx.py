"""The suite's ``pytest.approx`` has no absolute floor (``tests/conftest.py``)."""

import pytest


def test_approx_compares_sub_picosecond_numbers():
    """With pytest's default ``abs=1e-12`` the first three held: every
    jitter in seconds equalled every other."""
    assert 214.7e-15 != pytest.approx(198.2e-15, rel=0.03)
    assert 0.0 != pytest.approx(198.2e-15, rel=0.03)
    assert 454.1e-15 != pytest.approx(500e-15)                  # no tolerance given: pytest's relative 1e-6
    assert 198.3e-15 == pytest.approx(198.2e-15, rel=0.03)
    assert 0.1 + 0.2 == pytest.approx(0.3) and (0.1 + 0.2, 1e-13) == pytest.approx((0.3, 1e-13))
    assert [1e-13, 2e-13] != pytest.approx([1e-13, 3e-13], rel=0.1)
    # an absolute tolerance is still what the call says, and zero needs one
    assert 1e-13 == pytest.approx(0.0, abs=1e-12)
    assert 1e-13 != pytest.approx(0.0)
