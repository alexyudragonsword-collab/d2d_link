"""Invariant #3 on the milestone-2 mechanisms: local PLL, tracker quantisation and
latency, the advanced package, a CTLE, a duty-cycle error."""

import dataclasses

import pytest

from conftest import PROFILE
from d2d_link.config import (ChannelConfig, ClockingConfig, CtleConfig, LinkConfig, PackageConfig, RxConfig,
                             SimConfig)
from d2d_link.engine import run_statistical, run_time
from d2d_link.engine.statistical import StatisticalEngine

LOCAL = "data/clock_profiles/bench_wu19_spll_frac_52m_6p253g.yaml"
SIM = SimConfig(n_symbols=600_000, stat_phase_points=32)


def _tuned(cfg, target=1e-4):
    """``cfg`` with its sampler noise set so the statistics predict ``target``
    at the eye centre (one engine, the ISI models do not depend on the noise)."""
    eng = StatisticalEngine(cfg)
    phase = eng.run().phase_ui
    lo, hi = 1e-4, 0.5
    for _ in range(36):
        mid = (lo * hi) ** 0.5
        eng.sigma_n = mid
        if eng.error_probability(phase) > target:
            hi = mid
        else:
            lo = mid
    noise = (lo * hi) ** 0.5
    # an end of the bracket: jitter alone already gives more than ``target`` (or nothing reaches it), and the
    # point compared would not be the one asked for. ``test_local_pll_jitter_dominated`` ran at 2.2e-2 that way
    # until 0.19.7, and 0.19.6's first draft of the wander test at 2.81e-4 (ninth health check)
    assert 1.01e-4 < noise < 0.49, f"cannot tune the noise to BER {target:g}: the bracket ended at {noise:.3g} V"
    return dataclasses.replace(cfg, rx=dataclasses.replace(cfg.rx, noise_rms_v=noise))


def _ratio(cfg, min_errors=25):
    cfg = _tuned(cfg)
    s = run_statistical(cfg)
    t = run_time(cfg, phase_ui=s.phase_ui)
    assert t.n_errors >= min_errors, f"too few errors to compare: {t.n_errors}"
    return t.ber / s.ber, s, t


def test_local_pll_jitter_dominated():
    """Both clocks 24 dB noisier: jitter alone gives 3.4e-5 and the noise
    tops it up to 1e-4. At the +30 dB this test used until 0.19.7 jitter
    alone gave 2.2e-2, the tuning stopped at its lower bracket and the two
    engines were compared there. The 200 kHz loop makes the jitter slow (one
    correlation time is 25,000 UI), so the count needs symbols: 600,000 read
    0.53-1.20 over seeds, three million 0.83-1.21."""
    cfg = LinkConfig(channel=ChannelConfig(length_mm=25.0),
                     clocking=ClockingConfig(pll_profile=PROFILE, local_pll_profile=LOCAL, local_pll_fn_hz=2e5,
                                             local_pll_shift_db=24.0, pll_shift_db=24.0),
                     rx=RxConfig(noise_rms_v=0.02), sim=dataclasses.replace(SIM, n_symbols=3_000_000))
    r, s, t = _ratio(cfg)
    assert s.ber == pytest.approx(1e-4, rel=0.05)
    assert s.jitter.local_pll_s > 1e-12 and s.jitter.common_leak_s > 1e-12
    assert s.sigma_jitter_s / cfg.ui > 0.05           # the clock, not only the noise, sets the margin
    assert 0.5 < r < 2.0, (r, s.ber, t.ber)


def test_quantised_delayed_tracker():
    cfg = LinkConfig(channel=ChannelConfig(length_mm=25.0),
                     clocking=ClockingConfig(pll_profile=PROFILE, data_path_rj_s=2e-12, clock_path_rj_s=2e-12,
                                             track_bw_hz=5e8, track_delay_ui=4, pi_step_ui=0.03),
                     rx=RxConfig(noise_rms_v=0.03), sim=SIM)
    r, s, t = _ratio(cfg)
    assert s.extras["quantisation_ui"] == 0.03
    assert 0.5 < r < 2.0, (r, s.ber, t.ber)


def test_advanced_package_with_ctle_and_dcd():
    cfg = LinkConfig(package=PackageConfig(kind="advanced"), channel=ChannelConfig(length_mm=2.0),
                     clocking=ClockingConfig(pll_profile=PROFILE, data_path_rj_s=1e-12, clock_path_rj_s=1e-12,
                                             dcd_ui=0.06),
                     rx=RxConfig(noise_rms_v=0.045, ctle=CtleConfig(enable=True, peak_db=3.0)), sim=SIM)
    r, s, t = _ratio(cfg)
    assert 0.5 < r < 2.0, (r, s.ber, t.ber)


def test_wander_dominated_with_tracker():
    """Wander through a tracker, over 976 synthesis blocks (2^12 edges each)
    and enough error clusters to tell 1x from 2x.

    Until 0.19.6 the tracker carried each block's wander into the next and
    this link counted 2.09-2.96 times the statistics (12 seeds, all above
    2); it now counts 0.91-1.09 times (about 400 errors in 290 clusters).
    The test that stood here before had a 2 MHz corner under a 5 MHz tracker
    and a million symbols: on the default 2^18 block that is three seams and
    about 60 clusters, so it passed on main and, over seeds, scattered
    between 0.76 and 2.0 even with the fix. With slow wander the errors come
    in clusters, and a ratio is only as good as its number of clusters.

    The wander band's floor defaults to fs / block, so the block size is
    part of the link: the corner and the tracker are set for this block."""
    cfg = LinkConfig(channel=ChannelConfig(length_mm=25.0),
                     clocking=ClockingConfig(pll_profile=PROFILE, data_path_wander_s=6e-12, track_bw_hz=5e7,
                                             wander_corner_hz=2e7),
                     rx=RxConfig(noise_rms_v=0.01), sim=dataclasses.replace(SIM, n_symbols=4_000_000, jitter_block=1 << 12))
    r, s, t = _ratio(cfg)
    assert s.ber == pytest.approx(1e-4, rel=0.05)      # the point asked for: the tuning did not run out of noise
    assert t.error_bursts > 200, t.error_bursts
    assert 0.75 < r < 1.5, (r, s.ber, t.ber)


def test_quarter_rate_clock_with_quadrature_skew():
    """0.15.0: ``forwarded_qdr`` samples on four phases; a quadrature skew
    splits them -+q/2 on top of the duty-cycle split. Both engines read
    ``ForwardedClock.sampling_offsets_ui`` and must agree within 2x with the
    offsets on (the offsets themselves: ``test_quarter_rate_clock_pieces``)."""
    cfg = LinkConfig(channel=ChannelConfig(length_mm=2.0),
                     clocking=ClockingConfig(scheme="forwarded_qdr", pll_profile=PROFILE, data_path_rj_s=1e-12,
                                             clock_path_rj_s=1e-12, dcd_ui=0.04, qdr_quadrature_ui=0.06),
                     rx=RxConfig(noise_rms_v=0.045), sim=SIM)
    r, s, t = _ratio(cfg)
    assert 0.5 < r < 2.0, (r, s.ber, t.ber)


def test_quarter_rate_clock_pieces():
    import numpy as np
    import pytest

    from d2d_link.clock.forwarded import ForwardedClock

    ddr = ForwardedClock(LinkConfig(clocking=ClockingConfig(pll_profile=PROFILE, dcd_ui=0.04)))
    assert ddr.sampling_offsets_ui() == (-0.02, 0.02)
    q = ForwardedClock(LinkConfig(clocking=ClockingConfig(scheme="forwarded_qdr", pll_profile=PROFILE, dcd_ui=0.04,
                                                          qdr_quadrature_ui=0.06)))
    assert q.sampling_offsets_ui() == pytest.approx((-0.05, 0.01, -0.01, 0.05))
    f = np.array([1e6, q.fs / 4, q.fs / 2])
    assert np.array_equal(q.g_clock(f), ddr.g_clock(f))       # seen once per UI either way (0.19.0)
    plain = ForwardedClock(LinkConfig(clocking=ClockingConfig(scheme="forwarded_qdr", pll_profile=PROFILE)))
    assert plain.sampling_offsets_ui() == (0.0,)
    with pytest.raises(ValueError, match="forwarded_qdr"):
        ClockingConfig(qdr_quadrature_ui=0.01)



def test_quarter_rate_clock_is_seen_once_per_ui_like_ddr():
    """0.19.0: at rate/4 the two forwarded-clock wires are a quadrature pair
    (Phase-1 / Phase-2 at 45 / 135 degrees, Hot Chips 2023 UCIe tutorial
    slide 57; at rate/2 they are 90 / 270, complements), so their rising
    and falling edges land in turn at the centre of every UI and the
    clock's phase is seen once per UI, as with DDR. Without a skew or a
    phase generator's own jitter the scheme moves no jitter number: budget,
    spurs and synthesis equal DDR's. 0.15.0 to 0.18.8 read one clock with an
    edge every 2 UI (cos^2 and an image at fs/2 - f) and put x1's residual
    at 334.2 fs against DDR's 365.5."""
    import dataclasses

    import numpy as np

    from d2d_link.clock.forwarded import ForwardedClock

    wu = "data/clock_profiles/bench_wu19_spll_frac_52m_6p253g.yaml"
    for prof in (PROFILE, wu):
        ddr = LinkConfig(channel=ChannelConfig(length_mm=25.0),
                         clocking=ClockingConfig(pll_profile=prof, data_path_rj_s=200e-15, clock_path_rj_s=200e-15,
                                                 tree_delay_ps=30.0, tree_bw_hz=20e9, correlation=0.9),
                         sim=SimConfig(jitter_block=1 << 14))
        qdr = dataclasses.replace(ddr, clocking=dataclasses.replace(ddr.clocking, scheme="forwarded_qdr"))
        a, b = ForwardedClock(ddr), ForwardedClock(qdr)
        assert a.budget() == b.budget() and a.spur_terms() == b.spur_terms()
        assert len(a.spur_terms()) == (8 if prof == wu else 0)    # wu19's 4 spurs, common and own copy (rho 0.9)
        ja = a.synthesize(1 << 15, np.random.default_rng(7), 1)[0]
        jb = b.synthesize(1 << 15, np.random.default_rng(7), 1)[0]
        assert np.array_equal(ja, jb)


def test_quarter_rate_offsets_follow_the_edges_in_turn():
    """0.15.6: a QDR clock samples on four phases whenever there is an offset
    at all: with q = 0 the order is still the wires' edges in turn (Phase-1
    rising, Phase-2 rising, Phase-1 falling, Phase-2 falling), not DDR's
    alternation. (0.15.6 to 0.18.8 also gave each Tx spur an image at
    fs/2 - f from the 2-UI edge sampling; 0.19.0 has no such sampling.)"""
    import pytest

    from d2d_link.clock.forwarded import ForwardedClock

    q0 = ForwardedClock(LinkConfig(clocking=ClockingConfig(scheme="forwarded_qdr", pll_profile=PROFILE, dcd_ui=0.04)))
    assert q0.sampling_offsets_ui() == pytest.approx((-0.02, -0.02, 0.02, 0.02))


def test_quarter_rate_phase_generator_jitter():
    """0.15.8: the receiver phase generator's own white jitter enters per
    sampling edge, through the tracker like the tree's; closed form and
    synthesis agree, and it needs the QDR scheme."""
    import numpy as np
    import pytest

    from d2d_link.clock.forwarded import ForwardedClock

    cfg = LinkConfig(channel=ChannelConfig(length_mm=25.0),
                     clocking=ClockingConfig(scheme="forwarded_qdr", pll_profile=PROFILE, tree_delay_ps=30.0, tree_bw_hz=20e9,
                                             qdr_phase_rj_s=150e-15, track_bw_hz=5e6),
                     sim=SimConfig(jitter_block=1 << 16))
    fc = ForwardedClock(cfg)
    b = fc.budget()
    assert b.phase_gen_s == pytest.approx(150e-15, rel=0.01)                 # white, barely touched by a 5 MHz tracker
    assert float(np.std(fc.synthesize(1 << 19, np.random.default_rng(2), 1)[0])) == pytest.approx(b.gaussian_s, rel=0.02)
    with pytest.raises(ValueError, match="forwarded_qdr"):
        ClockingConfig(qdr_phase_rj_s=1e-13)
