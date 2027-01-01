"""Statistical engine: closed forms and its reach to 1e-27 and below."""

import dataclasses

import numpy as np
import pytest
from scipy.special import erfcinv

from conftest import PROFILE
from d2d_link.channel.model import LinkResponse
from d2d_link.config import ChannelConfig, ClockingConfig, LinkConfig, RxConfig, SimConfig, TargetConfig, load_config
from d2d_link.engine.statistical import (StatisticalEngine, isi_model, jitter_quadrature, log10_tail, qfunc,
                                         run_statistical, tail_probability)
from d2d_link.vendor.halo.waveform import Waveform


def _flat_response(cfg: LinkConfig, amp: float, width_ui: float = 1.0) -> LinkResponse:
    """An ideal rectangular pulse of height ``amp`` and width ``width_ui``
    (1 UI: no ISI at all)."""
    osr = cfg.sim.osr
    p = np.zeros(8 * osr)
    p[2 * osr:int(round((2.0 + width_ui) * osr))] = amp
    from d2d_link.channel import ChannelModel
    f = ChannelModel.grid(cfg)
    return LinkResponse(Waveform(p, cfg.dt), Waveform(p / amp / osr, cfg.dt),
                        ChannelModel(np.ones_like(f, dtype=complex), f), np.ones_like(f, dtype=complex), osr)


def _quiet():
    return LinkConfig(clocking=ClockingConfig(), rx=RxConfig(noise_rms_v=0.05), sim=SimConfig(stat_phase_points=32))


def test_no_isi_ber_is_q_of_snr():
    cfg = _quiet()
    r = run_statistical(cfg, _flat_response(cfg, 0.2))
    assert r.ber == pytest.approx(float(qfunc(0.2 / 0.05)), rel=1e-6)
    assert r.extras["n_cursors"] == 0


def test_no_isi_eye_height_at_target():
    cfg = dataclasses.replace(_quiet(), rx=RxConfig(noise_rms_v=0.01))
    r = run_statistical(cfg, _flat_response(cfg, 0.2))
    q_inv = np.sqrt(2.0) * erfcinv(2.0 * r.target_ber)      # Q^-1(target)
    assert r.eye_height_v == pytest.approx(2.0 * (0.2 - q_inv * 0.01), rel=1e-4)
    assert r.eye_width_ui == pytest.approx(1.0, abs=0.04)


def test_jitter_only_closed_form():
    """A rectangular eye with a jittered sampler: an error needs the sample to
    land in the neighbour (|delta| > 0.5 UI) and the neighbour to differ."""
    cfg = LinkConfig(clocking=ClockingConfig(data_path_rj_s=0.2 * 31.25e-12),   # 0.2 UI RMS
                     rx=RxConfig(noise_rms_v=1e-9, sampling_phase_ui=0.0),
                     sim=SimConfig(stat_phase_points=32, stat_jitter_sigmas=12.0))
    r = run_statistical(cfg, _flat_response(cfg, 0.2))
    expect = 0.5 * 2.0 * float(qfunc(0.5 / 0.2))
    assert r.ber == pytest.approx(expect, rel=0.03)


def test_single_postcursor_closed_form():
    m, c, s = 0.2, 0.05, 0.03
    model = isi_model(np.array([m, c]), 0, bin_v=0.0125)        # the cursor is a whole number of bins
    assert model.n_cursors == 1 and model.sigma_isi_v == pytest.approx(c)
    p = tail_probability(model, s, 0.0)
    assert p == pytest.approx(0.5 * (qfunc((m - c) / s) + qfunc((m + c) / s)), rel=1e-9)
    # a fractional shift keeps the mean and the total probability exactly
    frac = isi_model(np.array([m, 0.0123, -0.0045]), 0, bin_v=1e-3)
    assert frac.pmf.sum() == pytest.approx(1.0, abs=1e-12) and float(frac.pmf @ frac.grid_v) == pytest.approx(0.0, abs=1e-15)


def test_isi_grid_converges_with_hundreds_of_crosstalk_cursors():
    """The case that broke the old 'enumerate the largest M' model: the middle
    lane of the x5 coupled module sees 349 cursors and its eye width moved
    0.613 / 0.671 / 0.683 UI with M = 8 / 12 / 16. On the voltage grid the
    only knob is the bin, and halving it must not move the eye."""
    from conftest import REPO
    from d2d_link.channel import link_response
    from d2d_link.clock.forwarded import ForwardedClock
    from d2d_link.engine.lanes import aggressors_of, lane_map, physical_skews_ps

    cfg = load_config(REPO / "configs" / "standard_32g_x5_coupled.yaml")
    cfg = dataclasses.replace(cfg, sim=dataclasses.replace(cfg.sim, stat_phase_points=16))
    resp, clock = link_response(cfg), ForwardedClock(cfg)
    aggr = tuple((d, sk) for d, sk, _ in aggressors_of(cfg, lane_map(cfg), 2, physical_skews_ps(cfg)))
    out = {}
    for b in (1e-4, 5e-5):
        c = dataclasses.replace(cfg, sim=dataclasses.replace(cfg.sim, stat_isi_bin_v=b))
        out[b] = StatisticalEngine(c, resp, clock, aggr).run(2)
    coarse, fine = out[1e-4], out[5e-5]
    assert fine.extras["n_cursors"] > 300 and fine.extras["isi_bins"] > coarse.extras["isi_bins"]
    assert abs(fine.eye_width_ui - coarse.eye_width_ui) < 0.002
    assert abs(fine.eye_height_v - coarse.eye_height_v) < 1e-3
    assert fine.eye_width_ui == pytest.approx(0.597, abs=0.002) and fine.eye_width_ui < 0.65   # x5 FAILS 0.65 UI: a tolerance must not straddle it (seventh health check); with the 32 GHz front end (0.20.0); 0.647 with a flat one at 1e-15, the 32 GT/s raw BER (0.17.0); 0.575 at 1e-27; 0.590 with the sqrt2 u/(1+u) FEXT shape (0.13.5); 0.632 on 0.12 (constant tan d, PLL floor zeroed); 0.699 with the non-causal line (0.11); 0.685 before the geometry-derived L / C (0.5.0); 0.671 with 12 cursors enumerated


def test_tails_live_in_the_log_domain():
    """1e-27 is 10.8 sigma; a lane's BER at its own eye centre is far below
    1e-308 and used to underflow to exactly 0.0 for every lane."""
    m = isi_model(np.array([0.2, 0.01]), 0, bin_v=1e-3)
    lt = log10_tail(m, 0.003, -0.1)                 # 100 sigma away
    assert np.isfinite(lt) and lt < -2000 and tail_probability(m, 0.003, -0.1) == 0.0
    assert log10_tail(m, 0.003, np.array([0.0, 0.1])).shape == (2,)
    cfg = LinkConfig(clocking=ClockingConfig(pll_profile=PROFILE, data_path_rj_s=200e-15, clock_path_rj_s=200e-15),
                     sim=SimConfig(stat_phase_points=16))
    r = run_statistical(cfg)
    assert np.isfinite(r.log10_ber) and r.log10_ber < -300 and r.ber == 0.0
    assert np.all(np.isfinite(r.bathtub_log10_ber)) and r.bathtub_log10_ber.max() > -1.0   # the neighbour, half a UI on
    assert "10^" in r.summary()


def test_eye_width_is_capped_at_one_ui():
    """A symbol's eye cannot be wider than the symbol: an opening wider than
    1 UI is clipped and flagged. The short unfiltered lines that read 1.008 to
    1.026 UI in the health check turn out to have been the log interpolation
    across the cliff beside the eye (0.994 UI with the edges found on the
    real bathtub, phase 3), so the cap is exercised on a forced opening."""
    import math
    from d2d_link.config import TxConfig

    cfg = LinkConfig(channel=ChannelConfig(length_mm=2.0), rx=RxConfig(noise_rms_v=3e-3), tx=TxConfig(bw_hz=math.inf),
                     sim=SimConfig(stat_phase_points=32))
    r = run_statistical(cfg)
    assert 0.98 < r.eye_width_ui < 1.0 and not r.extras["eye_width_clipped"]

    class Wide(StatisticalEngine):
        @staticmethod
        def eye_region(phases, log10_ber, target, refine=None):
            return (-0.62, 0.61)

    w = Wide(cfg).run()
    assert w.eye_width_ui == 1.0 and w.extras["eye_width_clipped"] and w.extras["eye_width_raw_ui"] == pytest.approx(1.23)
    assert "(clipped)" in w.summary() and w.phase_ui == pytest.approx(-0.005)
    ok = run_statistical(dataclasses.replace(cfg, channel=ChannelConfig(length_mm=25.0)))
    assert ok.eye_width_ui < 1.0 and not ok.extras["eye_width_clipped"] and "(clipped)" not in ok.summary()


def test_reaches_1e_minus_27_with_a_finite_eye():
    """32 GT/s asks 1e-15 of the table since 0.17.0; the engine must still
    reach 1e-27 (the table's target up to 8 / 12 GT/s), so the config asks."""
    cfg = LinkConfig(clocking=ClockingConfig(pll_profile=PROFILE, data_path_rj_s=200e-15, clock_path_rj_s=200e-15),
                     sim=SimConfig(stat_phase_points=32), target=TargetConfig(ber=1e-27))
    r = run_statistical(cfg)
    assert r.target_ber == 1e-27 and r.targets["ber"][1] == "config"
    assert r.ber < 1e-27 and 0.0 < r.eye_height_v < 0.4 and 0.5 < r.eye_width_ui < 1.0
    assert r.passes


def test_eye_closes_with_noise_and_bathtub_is_symmetric_when_isi_free():
    cfg = _quiet()
    eng = StatisticalEngine(dataclasses.replace(cfg, rx=RxConfig(noise_rms_v=0.1)), _flat_response(cfg, 0.2))
    r = eng.run()
    assert r.eye_height_v == 0.0 and r.eye_width_ui == 0.0
    ber = r.bathtub_ber
    assert np.allclose(ber[1:-1], ber[1:-1][::-1], rtol=1e-6)   # the end points sit on the transition


def test_vref_offset_shrinks_one_side():
    cfg = dataclasses.replace(_quiet(), rx=RxConfig(noise_rms_v=0.01, vref_offset_v=0.03))
    eng = StatisticalEngine(cfg, _flat_response(cfg, 0.2))
    hi, lo = eng.half_eye(0.0, 1e-12, +1), eng.half_eye(0.0, 1e-12, -1)
    assert hi == pytest.approx(lo - 0.06, rel=1e-3)


def test_dcd_splits_the_sampling_phase():
    cfg = dataclasses.replace(_quiet(), clocking=ClockingConfig(dcd_ui=0.1))
    eng = StatisticalEngine(cfg, _flat_response(cfg, 0.2))
    ph = eng.sampling_phases(0.1)
    assert sorted(p for p, _ in ph) == pytest.approx([0.05, 0.15])
    assert sum(w for _, w in ph) == pytest.approx(1.0)


def test_jitter_quadrature_is_normalised_and_wide_enough():
    x, w = jitter_quadrature(0.009, 64, 12.0)
    assert w.sum() == pytest.approx(1.0) and x.max() >= 12 * 0.009
    assert x[1] - x[0] <= 0.009 / 4
    x0, w0 = jitter_quadrature(0.0, 64, 12.0)
    assert x0.tolist() == [0.0] and w0.tolist() == [1.0]


def test_bathtub_window_follows_the_eye_wherever_the_reference_sits():
    """An opening that reaches the +-0.5 UI window's edge extends the window
    by half a UI on that side (M3; it read half an eye before). A reference
    sample pushed 0.45 UI off the eye's centre -- what a flat-topped pulse
    did to the peak-sample reference three times -- must give the same eye,
    found 0.45 UI away. The BER is not periodic in the phase (one UI away the
    neighbour is sampled), so the search is a plain widest-opening search on
    the extended window."""
    from conftest import REPO
    from d2d_link.channel import link_response

    cfg = load_config(REPO / "configs" / "standard_32g_x1.yaml")
    cfg = dataclasses.replace(cfg, sim=dataclasses.replace(cfg.sim, stat_phase_points=32))
    resp = link_response(cfg)

    class Shifted(LinkResponse):
        @property
        def main_index(self) -> int:
            return LinkResponse.main_index.fget(self) + int(round(0.45 * self.osr))

    shifted = Shifted(resp.pulse, resp.impulse, resp.channel, resp.H_total, resp.osr, resp.xtalk_pulses)
    r0, r = StatisticalEngine(cfg, resp).run(), StatisticalEngine(cfg, shifted).run()
    assert r0.bathtub_phase_ui[0] == -0.5 and r0.bathtub_phase_ui[-1] == 0.5
    assert r.bathtub_phase_ui[0] <= -1.0 + 1e-12 and r.bathtub_phase_ui[-1] == 0.5    # grown on the side the eye went
    assert r.eye_width_ui == pytest.approx(r0.eye_width_ui, abs=0.002)
    assert r.eye_height_v == pytest.approx(r0.eye_height_v, rel=0.01)
    assert r.phase_ui == pytest.approx(r0.phase_ui - 0.45, abs=0.02)
    # the milestone-1 link keeps its +-0.5 UI window and its numbers
    r1 = run_statistical(load_config(REPO / "configs" / "standard_32g_x1.yaml"))
    assert r1.bathtub_phase_ui[0] == -0.5 and r1.bathtub_phase_ui[-1] == 0.5 and r1.bathtub_ber.size == 65
    assert r1.eye_width_ui == pytest.approx(0.7534, abs=0.0005)     # with the 32 GHz front end (0.20.0); 0.7835 with a flat one at 1e-15 (0.17.0); 0.7094 at 1e-27; 0.7614 on 0.12; 0.7741 with the non-causal line (0.11)


def test_eye_width_does_not_depend_on_the_phase_grid():
    """The eye's edges are found on the real bathtub (regula falsi), not
    interpolated between grid points: 16 and 128 phases per UI must agree.
    Log interpolation across the cliff beside the eye moved the width by
    2e-3 UI on a 16-point grid with the jitter kernel's reach (phase 3)."""
    from conftest import REPO

    cfg = load_config(REPO / "configs" / "standard_32g_x1.yaml")
    ew = {}
    for pts in (16, 128):
        r = run_statistical(dataclasses.replace(cfg, sim=dataclasses.replace(cfg.sim, stat_phase_points=pts)))
        ew[pts] = (r.eye_width_ui, r.phase_ui, r.eye_height_v)
    assert ew[16][0] == pytest.approx(ew[128][0], abs=2e-4)
    assert ew[16][1] == pytest.approx(ew[128][1], abs=2e-4) and ew[16][2] == pytest.approx(ew[128][2], rel=1e-3)
    eng = StatisticalEngine(cfg)
    edge = eng.eye_edge(0.0, 0.5, 1e-27)
    assert eng.log10_error_probability(edge - 1e-4) <= -27.0 <= eng.log10_error_probability(edge + 1e-4)


def test_sampler_jitter_includes_the_pi_step():
    """``sigma_jitter_s`` is the Gaussian budget; the phase interpolator's
    step adds a uniform the quadrature already carries but the summary
    did not (x5: 296.5 fs quoted, ~330 fs at the sampler). ``sigma_sampling_s``
    is the power sum of the two."""
    cfg = LinkConfig(clocking=ClockingConfig(data_path_rj_s=200e-15, track_bw_hz=2e6, pi_step_ui=1 / 32),
                     sim=SimConfig(stat_phase_points=16))
    r = run_statistical(cfg)
    step = cfg.clocking.pi_step_ui * cfg.ui / np.sqrt(12.0)
    assert r.sigma_sampling_s == pytest.approx(np.sqrt(r.sigma_jitter_s ** 2 + step ** 2), rel=1e-12)
    assert r.sigma_sampling_s > r.sigma_jitter_s and "PI step" in r.summary()
    plain = run_statistical(dataclasses.replace(cfg, clocking=ClockingConfig(data_path_rj_s=200e-15)))
    assert plain.sigma_sampling_s == plain.sigma_jitter_s and "PI step" not in plain.summary()


def test_small_kernel_is_the_chain_of_three_tap_kernels():
    """Perf round II: the sub-bin cursors' kernel is built in chunks on a 2-D
    array and the chunks convolved, instead of one np.convolve per cursor;
    the same product in another association, within a few ulps of the plain
    chain for any length, and the chain's exact shape."""
    from d2d_link.engine.statistical import small_kernel

    rng = np.random.default_rng(7)
    for n in (0, 1, 2, 15, 16, 17, 33, 480):
        sm = rng.random(n) * 0.999
        k = small_kernel(sm)
        ref = np.ones(1)
        for f in sm:
            ref = np.convolve(ref, np.array([0.5 * f, 1.0 - f, 0.5 * f]))
        assert k.shape == ref.shape == (2 * n + 1,)
        assert np.allclose(k, ref, rtol=1e-12, atol=1e-300)
        assert k.sum() == pytest.approx(1.0, abs=1e-12)
    # the model built kernel-first equals the old chain-first one to the bin
    cfg = LinkConfig(channel=ChannelConfig(length_mm=25.0), sim=SimConfig(stat_phase_points=16))
    from d2d_link.channel import link_response
    r = link_response(cfg)
    c, i_main = r.cursors(0.0)
    m = isi_model(c, i_main, cfg.sim.stat_isi_bin_v)
    assert m.pmf.sum() == pytest.approx(1.0, abs=1e-12) and m.n_cursors == c.size - 1
    assert float(np.sqrt(np.sum((m.grid_v ** 2) * m.pmf))) == pytest.approx(m.sigma_isi_v, rel=0.02)   # the grid's variance over by < f(1-f) bin^2 per cursor


def test_batched_models_equal_the_single_path_bit_for_bit():
    """Perf round III: a bathtub's models are built in one batch (the sub-bin
    kernels of all its phases on one 2-D array) -- the same arithmetic per
    row, so each model equals the one model_at builds alone, bit for bit;
    and reading cursors by direct indexing equals np.interp bit for bit."""
    from conftest import REPO
    from d2d_link.channel import link_response
    from d2d_link.channel.model import read_cursors
    from d2d_link.engine.statistical import isi_models

    cfg = load_config(REPO / "configs" / "standard_32g_x16_module.yaml")
    cfg = dataclasses.replace(cfg, sim=dataclasses.replace(cfg.sim, stat_phase_points=16))
    resp = link_response(cfg)
    phases = np.linspace(-0.4, 0.4, 9)
    items = [(*resp.cursors(p), np.concatenate([resp.xtalk_cursors(1, p, 0.01), resp.xtalk_cursors(2, p, -0.02)])) for p in phases]
    batch = isi_models(items, cfg.sim.stat_isi_bin_v)
    for (c, i_main, extra), m in zip(items, batch):
        single = isi_model(c, i_main, cfg.sim.stat_isi_bin_v, extra)
        assert np.array_equal(m.pmf, single.pmf) and np.array_equal(m.grid_v, single.grid_v) and m.main == single.main
    eng = StatisticalEngine(cfg)
    n = eng.prefetch(phases)
    assert n > 0 and eng.prefetch(phases) == 0                                   # all cached now
    rng = np.random.default_rng(5)
    pulse = resp.pulse.y
    for _ in range(50):
        pos = resp.main_index + (rng.random() - 0.5) * 3.0 * resp.osr
        c, i = read_cursors(pulse, pos, resp.osr, 256, peak=float(np.max(np.abs(pulse))))
        ks = np.arange(-256, 257)
        ref = np.interp(pos + ks * resp.osr, np.arange(pulse.size), pulse, left=0.0, right=0.0)
        keep = np.abs(ref) > 1e-6 * np.max(np.abs(pulse))
        keep[256] = True
        lo, hi = int(np.argmax(keep)), int(keep.size - np.argmax(keep[::-1]))
        assert np.array_equal(c, ref[lo:hi]) and i == 256 - lo
