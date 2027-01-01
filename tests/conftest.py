import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "src"))

_approx = pytest.approx


def _approx_without_the_floor(expected, rel=None, abs=None, nan_ok=False):  # noqa: A002 (pytest's own name)
    """``pytest.approx`` with ``abs`` defaulting to 0 instead of 1e-12.

    pytest's tolerance is max(rel * |expected|, abs) and ``abs`` defaults to
    1e-12 even when ``rel`` is given. This library's jitter is in seconds,
    1e-13 to 1e-12, so ``x == approx(500e-15, rel=0.05)`` held for any two
    sub-picosecond numbers: 59 assertions leaned on that floor, a synthesis
    scaled by 1.5 passed 45 of the 46 clock tests, and one assertion was 9.2 %
    off its stated 8 % (ninth health check). Here the tolerance is what the
    call says (pytest's relative 1e-6 when it says nothing); a comparison
    with zero has to say what zero means (``abs=``)."""
    if rel is None and abs is None:
        rel = 1e-6              # given ``abs`` alone pytest drops the relative tolerance altogether
    return _approx(expected, rel=rel, abs=0.0 if abs is None else abs, nan_ok=nan_ok)


pytest.approx = _approx_without_the_floor

PROFILE = "data/clock_profiles/bench_markulic16_sspll_40m_10p24g.yaml"
