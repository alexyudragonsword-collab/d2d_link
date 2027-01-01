"""Phase 3 of the plan: spurs, the tracker's feedback latency, the local PLL's
bandwidth convention, the wander band, the synthesis seam and the Tx PLL's
duty-cycle error."""

import dataclasses
import math
import warnings

import numpy as np
import pytest

from conftest import PROFILE
from d2d_link.clock.forwarded import ForwardedClock
from d2d_link.clock.profile import ClockProfile
from d2d_link.config import ClockingConfig, LinkConfig, SimConfig
from d2d_link.engine.statistical import StatisticalEngine, jitter_quadrature, run_statistical

LOCAL = "data/clock_profiles/bench_wu19_spll_frac_52m_6p253g.yaml"


def _spur_profile(tmp_path, f_hz=10e6, dbc=-40.0, floor_dbc=-190.0):
    """A clean 10 GHz clock (phase noise at the floor) with one spur."""
    f = np.logspace(2, 9.6, 40)
    return ClockProfile(10e9, f, np.full(f.size, floor_dbc), spurs=((f_hz, dbc),), source="test").save(tmp_path / "spur.yaml")


def _rms(fc, n=1 << 18, seed=0):
    return float(np.std(fc.synthesize(n, np.random.default_rng(seed))[0]))


# --------------------------------------------------------------------- spurs
def test_spur_leaks_like_the_common_noise_and_synthesis_agrees(tmp_path):
    """A -40 dBc spur at 10 MHz on the Tx PLL: common to data and clock, so it
    cancels at rho = 1 with an ideal tree, and leaks through |1 - G| when the
    tree delays the clock. Closed form (sinusoid RMS A/sqrt2 through the leak)
    and synthesis agree within 5 %."""
    prof = _spur_profile(tmp_path)
    clean = ForwardedClock(LinkConfig(clocking=ClockingConfig(pll_profile=str(prof))))
    assert clean.spur_terms() == [] and clean.budget().spur_s == 0.0 and clean.residual_sigma_s() == 0.0
    fc = ForwardedClock(LinkConfig(clocking=ClockingConfig(pll_profile=str(prof), tree_delay_ps=800.0)))
    (f0, a), = fc.spur_terms()
    amp = 2.0 * 10 ** (-40 / 20) / (2 * math.pi * 10e9)
    assert f0 == 10e6 and a == pytest.approx(amp * abs(1 - np.exp(-2j * math.pi * 10e6 * 800e-12)), rel=1e-9)
    b = fc.budget()
    assert b.spur_s == pytest.approx(a / math.sqrt(2.0), rel=1e-9) and b.spur_s > 0.95 * b.total_s
    assert b.total_s == pytest.approx(math.hypot(b.gaussian_s, b.spur_s))
    assert _rms(fc, n=1 << 20) == pytest.approx(b.total_s, rel=0.05)
    # the engine sees it as an arcsine term, not as Gaussian sigma
    eng = StatisticalEngine(LinkConfig(clocking=ClockingConfig(pll_profile=str(prof), tree_delay_ps=800.0),
                                       sim=SimConfig(stat_phase_points=16)))
    assert eng.spurs_ui == pytest.approx((a / eng.cfg.ui,)) and eng.sigma_j_ui == pytest.approx(b.gaussian_s / eng.cfg.ui)
    x, w = eng.nodes, eng.weights
    assert float(np.sum(w * x ** 2)) == pytest.approx((a / eng.cfg.ui) ** 2 / 2 + eng.sigma_j_ui ** 2, rel=0.02)


def test_local_pll_spur_leaks_through_one_minus_h(tmp_path):
    prof = _spur_profile(tmp_path, f_hz=50e6, dbc=-50.0)
    fc = ForwardedClock(LinkConfig(clocking=ClockingConfig(pll_profile=PROFILE, local_pll_profile=str(prof),
                                                           local_pll_fn_hz=1e6)))
    (f0, a), = fc.spur_terms()
    amp = 2.0 * 10 ** (-50 / 20) / (2 * math.pi * 10e9)
    h = fc.h_pll(np.array([50e6]))[0]
    assert a == pytest.approx(amp * abs(1 - h), rel=1e-9) and abs(1 - h) > 0.9   # far above the loop: all of it


def test_arcsine_kernel_is_normalised_with_the_right_variance():
    x, w = jitter_quadrature(0.0, 64, 12.0, 0.0, (0.05,))
    assert w.sum() == pytest.approx(1.0) and float(np.sum(w * x ** 2)) == pytest.approx(0.05 ** 2 / 2, rel=0.01)
    assert np.all(np.abs(x[w > 0]) <= 0.05 + (x[1] - x[0]))                # support [-A, A], to the bin that straddles the edge
    xs, ws = jitter_quadrature(0.01, 64, 12.0, 0.0, (0.05, 0.02))
    assert ws.sum() == pytest.approx(1.0)
    assert float(np.sum(ws * xs ** 2)) == pytest.approx(0.01 ** 2 + 0.05 ** 2 / 2 + 0.02 ** 2 / 2, rel=0.01)


def test_spur_dominated_link_both_engines_agree(tmp_path):
    """Invariant #3 on a deterministic sinusoidal jitter: a large spur through
    a delaying tree, sampler noise tuned to 1e-4 at the eye centre."""
    from d2d_link.engine import run_time

    prof = _spur_profile(tmp_path, f_hz=20e6, dbc=-16.0)
    cfg = LinkConfig(channel=dataclasses.replace(LinkConfig().channel, length_mm=25.0),
                     clocking=ClockingConfig(pll_profile=str(prof), tree_delay_ps=2500.0, data_path_rj_s=100e-15),
                     sim=SimConfig(n_symbols=600_000, stat_phase_points=32))
    eng = StatisticalEngine(cfg)
    assert eng.spurs_ui and eng.spurs_ui[0] > 0.03                   # the spur, not the noise, sets the margin
    phase = eng.run().phase_ui
    lo, hi = 1e-4, 0.5
    for _ in range(36):
        mid = (lo * hi) ** 0.5
        eng.sigma_n = mid
        if eng.error_probability(phase) > 1e-4:
            hi = mid
        else:
            lo = mid
    # the time engine samples where the noise was tuned: a rerun of the
    # statistical engine re-centres the eye for the new noise and lands on a
    # phase with a third of the errors (23 of 600k once), which is a weaker
    # count, not a disagreement
    eng.sigma_n = (lo * hi) ** 0.5
    p_stat = eng.error_probability(phase)
    tuned = dataclasses.replace(cfg, rx=dataclasses.replace(cfg.rx, noise_rms_v=eng.sigma_n))
    t = run_time(tuned, phase_ui=phase)
    assert t.n_errors >= 25 and 0.5 < t.ber / p_stat < 2.0, (t.ber, p_stat, t.n_errors)


# ------------------------------------------------------------------- tracker
def test_tracker_latency_is_in_the_feedback_path():
    """theta[k] = theta[k-1] + alpha (delta[k-d] - theta[k-1-d]): at d = 0 the
    old first-order loop; with latency a fast loop peaks and then diverges,
    which the constructor refuses instead of synthesising."""
    assert ForwardedClock.tracker_stability_margin(0.3, 0) == pytest.approx(0.3)
    assert ForwardedClock.tracker_stability_margin(1.0, 1) == pytest.approx(0.0, abs=1e-12)   # marginal
    assert ForwardedClock.tracker_stability_margin(0.3, 8) < 0.0 < ForwardedClock.tracker_stability_margin(0.1, 8)
    with pytest.raises(ValueError, match="unstable"):
        ForwardedClock(LinkConfig(clocking=ClockingConfig(data_path_rj_s=200e-15, track_bw_hz=math.inf, track_delay_ui=1)))
    with pytest.raises(ValueError, match="unstable"):
        ForwardedClock(LinkConfig(clocking=ClockingConfig(data_path_rj_s=200e-15, track_bw_hz=2e9, track_delay_ui=8)))
    # a stable but latent loop peaks: white path noise comes out above its input
    fc = ForwardedClock(LinkConfig(clocking=ClockingConfig(data_path_rj_s=200e-15, track_bw_hz=5e8, track_delay_ui=8)))
    assert 0.0 < fc.tracker_stability_margin(fc.alpha, 8) < 0.1
    assert fc.residual_sigma_s() > 1.03 * 200e-15
    assert _rms(fc, n=1 << 19) == pytest.approx(fc.residual_sigma_s(), rel=0.05)
    # zero latency is unchanged: the same transfer function as before
    z0 = ForwardedClock(LinkConfig(clocking=ClockingConfig(data_path_rj_s=200e-15, track_bw_hz=2e6)))
    f = z0.fft_grid()
    z_inv = np.exp(-2j * math.pi * f * z0.ui)
    assert np.allclose(z0.e_track(f), 1 - z0.alpha / (1 - (1 - z0.alpha) * z_inv))


# ----------------------------------------------------------------- local PLL
def test_local_pll_natural_frequency_and_minus_3db():
    fc = ForwardedClock(LinkConfig(clocking=ClockingConfig(pll_profile=PROFILE, local_pll_profile=LOCAL,
                                                           local_pll_fn_hz=1e6)))
    f3 = fc.local_pll_bw_3db_hz()
    assert f3 == pytest.approx(1e6 * math.sqrt(3 + math.sqrt(10)), rel=1e-9)    # 2.48 f_n at zeta = 1
    assert abs(fc.h_pll(np.array([f3]))[0]) == pytest.approx(1 / math.sqrt(2.0), rel=1e-6)
    assert ForwardedClock(LinkConfig()).local_pll_bw_3db_hz() is None


def test_old_loop_bandwidth_key_still_loads_with_a_warning(tmp_path):
    from d2d_link.config import load_config

    p = tmp_path / "old.yaml"
    p.write_text("clocking:\n  local_pll_profile: " + LOCAL + "\n  local_pll_bw_hz: 1.0e6\n", encoding="utf-8")
    with pytest.warns(DeprecationWarning, match="local_pll_fn_hz"):
        cfg = load_config(p)
    assert cfg.clocking.local_pll_fn_hz == 1e6
    p.write_text("clocking:\n  local_pll_profile: " + LOCAL + "\n  local_pll_bw_hz: 1.0e6\n  local_pll_fn_hz: 2.0e6\n",
                 encoding="utf-8")
    with pytest.raises(KeyError, match="both"), warnings.catch_warnings():
        warnings.simplefilter("ignore")
        load_config(p)


# -------------------------------------------------------------------- wander
def test_wander_rms_is_defined_on_a_physical_band():
    cfg = LinkConfig(clocking=ClockingConfig(data_path_wander_s=500e-15))
    fc = ForwardedClock(cfg)
    assert fc.wander_floor_hz == pytest.approx(fc.fs / cfg.sim.jitter_block)
    fc_floor = ForwardedClock(dataclasses.replace(cfg, clocking=dataclasses.replace(cfg.clocking, wander_floor_hz=1e5)))
    f = np.linspace(fc_floor.wander_floor_hz, 0.5 * fc.fs, 2_000_001)
    trapezoid = getattr(np, "trapezoid", None) or np.trapz
    assert float(trapezoid(fc_floor.wander_psd(500e-15, f), f)) == pytest.approx((500e-15) ** 2, rel=1e-3)
    # a lower floor puts more of the RMS below the band the grid sees -> less on the grid
    lower = ForwardedClock(dataclasses.replace(cfg, clocking=dataclasses.replace(cfg.clocking, wander_floor_hz=1e3)))
    assert lower.residual_sigma_s() < fc.residual_sigma_s() < 1.1 * 500e-15
    # the block size no longer changes the PSD level once the floor is pinned
    big = ForwardedClock(dataclasses.replace(fc_floor.cfg, sim=dataclasses.replace(cfg.sim, jitter_block=1 << 20)))
    assert big.wander_psd(500e-15, np.array([1e6])) == pytest.approx(fc_floor.wander_psd(500e-15, np.array([1e6])))


# ------------------------------------------------------------- synthesis seam
def test_block_seam_is_measured():
    cfg = LinkConfig(clocking=ClockingConfig(pll_profile=PROFILE, tree_delay_ps=50.0),
                     sim=dataclasses.replace(LinkConfig().sim, jitter_block=4096))
    fc = ForwardedClock(cfg)
    assert math.isnan(fc.block_step_ratio)
    fc.synthesize(4096, np.random.default_rng(0))
    assert math.isnan(fc.block_step_ratio)                            # one block: no seam to measure
    fc.synthesize(16 * 4096, np.random.default_rng(0))
    assert np.isfinite(fc.block_step_ratio) and fc.block_step_ratio > 0.0
    assert ForwardedClock._block_step_ratio(np.arange(20.0), 5) == pytest.approx(1.0)   # a ramp has no seam


def _variance_after_a_seam(fc, n_blocks, seed=5, share=1.0):
    """(variance over the first ``share`` / alpha edges of a block) /
    (variance over its second half), averaged over every block but the
    first."""
    block = fc.cfg.sim.jitter_block
    k = int(round(share / fc.alpha))
    near = far = 0.0
    for i, blk in enumerate(fc.synthesize_blocks((n_blocks + 1) * block, np.random.default_rng(seed), 1)):
        if i:
            near += float(np.mean(blk[0][:k] ** 2))
            far += float(np.mean(blk[0][block // 2:] ** 2))
    return near / far, math.sqrt(far / n_blocks)


def test_the_tracker_enters_each_block_in_its_steady_state():
    """The blocks are independent realisations. A tracker whose state ran on
    across the seam held the previous block's wander for about 1 / alpha
    edges into the next: the residual there was this block's wander plus the
    old one's (variance x2.40 on this link until 0.19.6; on the x16 module
    sigma x1.44, which at 1e-8 more than doubles the time-domain count). The
    tracker is warmed on the block's own periodic tail instead, and the
    residual has the closed form's variance from the first edge."""
    cfg = LinkConfig(clocking=ClockingConfig(data_path_wander_s=2e-12, data_path_rj_s=200e-15, wander_corner_hz=2e7, track_bw_hz=5e7),
                     sim=dataclasses.replace(LinkConfig().sim, jitter_block=1 << 12))
    fc = ForwardedClock(cfg)
    assert 1.0 / fc.alpha < (1 << 12) / 16                       # the transient would fit well inside a block
    ratio, far_rms = _variance_after_a_seam(fc, 1600)
    assert ratio == pytest.approx(1.0, abs=0.1), ratio           # 1.009; one sigma of 1600 seams is 0.035
    # a ratio: approx's default abs=1e-12 would let any two sub-picosecond numbers in seconds compare equal
    assert far_rms / fc.budget().gaussian_s == pytest.approx(1.0, abs=0.02)
    # a delayed tracker with a phase interpolator's step: the same, against the synthesis' own far variance
    q = dataclasses.replace(cfg, clocking=dataclasses.replace(cfg.clocking, track_delay_ui=4, pi_step_ui=0.01))
    ratio, _ = _variance_after_a_seam(ForwardedClock(q), 1600)
    assert ratio == pytest.approx(1.0, abs=0.1), ratio
    # a run shorter than a block (every fingerprint case, and the last block of every run) is the head of a
    # full block's realisation and is warmed on that block's tail, not on its own (its own gave 2.8 here)
    k, near, far = int(round(1.0 / fc.alpha)), 0.0, 0.0
    rng = np.random.default_rng(6)
    for _ in range(1600):
        x = fc.synthesize(2048, rng, 1)[0]
        near += float(np.mean(x[:k] ** 2))
        far += float(np.mean(x[1024:] ** 2))
    assert near / far == pytest.approx(1.0, abs=0.1), near / far
    # a tracker that needs more than one block to settle: the warm-up is the last edges of the block's
    # periodic extension in order, partial tail first (whole blocks first gave 0.74 here; ninth health check)
    for bw, lo, hi in ((4.39e7, 1.0, 1.1), (2.2e7, 2.0, 2.1)):
        s = ForwardedClock(LinkConfig(clocking=ClockingConfig(data_path_wander_s=2e-12, data_path_rj_s=100e-15, wander_corner_hz=5e6,
                                                               track_bw_hz=bw), sim=cfg.sim))
        assert lo < s._tracker_settling_edges(s._tracker_coefficients()[1]) / (1 << 12) < hi
        ratio, _ = _variance_after_a_seam(s, 1500, share=0.25)
        assert ratio == pytest.approx(1.0, abs=0.1), (bw, ratio)
    # the settling length: 36 time constants of the slowest pole, at most four blocks
    assert fc._tracker_settling_edges(np.array([1.0, -(1.0 - fc.alpha)])) == math.ceil(36.0 / fc.alpha)
    slow = ForwardedClock(dataclasses.replace(cfg, clocking=dataclasses.replace(cfg.clocking, track_bw_hz=1e3)))
    assert slow._tracker_settling_edges(slow._tracker_coefficients()[1]) == 4 * (1 << 12)


def test_a_spur_is_carried_through_the_clock_path_exactly(tmp_path):
    """A spur is not periodic over a synthesis block: its phase runs on the
    global edge index. Until 0.19.6 it was added to the noise and went
    through the block's circular clock path, so a tree delay read it from the
    block's far end for the first tau / UI edges after every seam: a -10 dBc
    spur at 2 MHz through 800 ps left 11-18 ps there, where the closed form
    leaves 101 fs (RMS 154.6 against 71.6 fs at the default block). Each
    spur now goes through the clock path and the tracker by their transfer
    functions at its own frequency.

    Everything here is compared as a ratio: ``pytest.approx(x, rel=...)``
    keeps an absolute floor of 1e-12, which in seconds is a picosecond (the
    first draft of this test passed two assertions that way; ninth health
    check)."""
    prof = _spur_profile(tmp_path, f_hz=2e6, dbc=-10.0)
    sim = dataclasses.replace(LinkConfig().sim, jitter_block=1 << 12)
    for track, want_fs in ((None, 101.19), (5e7, 4.025)):
        fc = ForwardedClock(LinkConfig(clocking=ClockingConfig(pll_profile=str(prof), tree_delay_ps=800.0, track_bw_hz=track), sim=sim))
        (f0, amp), = fc.spur_terms()
        assert amp * 1e15 == pytest.approx(want_fs, abs=0.01)
        b = fc.budget()
        x = fc.synthesize(64 * 4096, np.random.default_rng(3), 1)[0]
        assert float(np.std(x)) / b.total_s == pytest.approx(1.0, abs=0.02)      # from the first edge: no start-up either
        assert float(np.max(np.abs(x))) < amp + 8.0 * b.gaussian_s               # at none of the 63 seams
        # the terms the synthesis uses are the closed form's: |d E| is spur_terms' amplitude
        (f1, d, t), = fc._spur_synthesis_terms(fc.profile.spur_amplitudes_s(), [], np.array([0.3]), None, None)
        assert f1 == f0 and abs(d - t) / amp == pytest.approx(1.0, abs=1e-12)
    # rho < 1 and a local PLL's spur: one term per closed-form term, same amplitudes
    (tmp_path / "lo").mkdir()
    lo = _spur_profile(tmp_path / "lo", f_hz=5e7, dbc=-50.0)
    fc = ForwardedClock(LinkConfig(clocking=ClockingConfig(pll_profile=str(prof), local_pll_profile=str(lo), local_pll_fn_hz=2e6,
                                                           correlation=0.9, tree_delay_ps=800.0, track_bw_hz=5e7), sim=sim))
    tx, lo_spurs = fc.profile.spur_amplitudes_s(), fc.local_profile.spur_amplitudes_s()
    terms = fc._spur_synthesis_terms(tx, lo_spurs, np.array([0.1]), np.array([1.7]), np.array([2.9]))
    assert [f for f, _, _ in terms] == [f for f, _ in fc.spur_terms()]
    assert [abs(d - t) / a for (_, d, t), (_, a) in zip(terms, fc.spur_terms())] == pytest.approx([1.0] * 3, abs=1e-12)
    # the Tx spur's two copies (common, and the clock's own at rho < 1) are one frequency: in a run they add
    # as phasors at the phases that run drew, so the run's RMS is not the closed form's power sum (which is
    # the average over those phases, and what the statistics use) but what the drawn phases make of the terms
    seed = 4
    rng = np.random.default_rng(seed)
    drawn = fc._spur_synthesis_terms(tx, lo_spurs, *(rng.uniform(0.0, 2.0 * math.pi, 1) for _ in range(3)))
    per_tone: dict[float, complex] = {}
    for f1, d, t in drawn:
        per_tone[f1] = per_tone.get(f1, 0.0) + (d - t)
    want = math.sqrt(sum(0.5 * abs(v) ** 2 for v in per_tone.values()) + fc.budget().gaussian_s ** 2)
    x = fc.synthesize(64 * 4096, np.random.default_rng(seed), 1)[0]
    assert float(np.std(x)) / want == pytest.approx(1.0, abs=0.02)
    assert abs(want / fc.budget().total_s - 1.0) > 0.05           # and this run's is not the power sum (1.083)


# -------------------------------------------------------------------- Tx DCD
def test_tx_duty_cycle_error_is_common_mode_until_a_local_pll_regenerates_the_clock():
    def dcd(ck):
        return ForwardedClock(LinkConfig(clocking=ck)).sampling_dcd_ui()

    base = ClockingConfig(pll_profile=PROFILE, tx_dcd_ui=0.1)
    assert dcd(base) == 0.0                                   # ideal tree: the forwarded edges carry it exactly
    with_pll = dataclasses.replace(base, local_pll_profile=LOCAL, local_pll_fn_hz=1e6)
    assert dcd(with_pll) == pytest.approx(0.1)
    assert dcd(dataclasses.replace(with_pll, dcd_ui=0.02)) == pytest.approx(0.12)
    # a tree of ~1 UI puts the forwarded clock in anti-phase at fs/2: the Tx
    # DCD reaches the sampler through Re E(1 - G) ~ 1.7, not zero (0.12 took
    # it as nothing; third health check)
    treed = dataclasses.replace(base, tree_delay_ps=30.0, tree_bw_hz=20e9)
    fc = ForwardedClock(LinkConfig(clocking=treed))
    f = np.array([0.5 * fc.fs])
    leak = abs(float((fc.e_track(f) * (1.0 - fc.g_clock(f)))[0].real))
    assert 1.0 < leak < 2.0 and dcd(treed) == pytest.approx(0.1 * leak)
    sim = SimConfig(stat_phase_points=16)
    plain = run_statistical(LinkConfig(clocking=ClockingConfig(pll_profile=PROFILE), sim=sim))
    cm = run_statistical(LinkConfig(clocking=base, sim=sim))
    assert cm.eye_width_ui == plain.eye_width_ui and cm.eye_height_v == plain.eye_height_v
    rx = run_statistical(LinkConfig(clocking=ClockingConfig(pll_profile=PROFILE, dcd_ui=0.1), sim=sim))
    assert rx.eye_width_ui < plain.eye_width_ui - 0.05


def test_tree_delay_wrap_is_a_number():
    fc = ForwardedClock(LinkConfig(clocking=ClockingConfig(pll_profile=PROFILE, tree_delay_ps=30.0)))
    assert fc.tree_wrap_fraction == pytest.approx(30e-12 / (fc.cfg.sim.jitter_block * fc.ui))
    assert fc.tree_wrap_fraction < 1e-5 and ForwardedClock(LinkConfig()).tree_wrap_fraction == 0.0


def test_qdr_tx_duty_cycle_error_is_a_tone_at_a_quarter_of_the_rate():
    """Eighth health check: on a quarter-rate clock a Tx duty-cycle error
    shifts both wires' falling edges, (-, -, +, +) d/2 on the four sampling
    edges -- a tone at fs/4, where the leak E (1 - rho G) is complex. 0.15.0
    to 0.19.1 read it at fs/2 like DDR's and spread +-leak d/2 over all four
    phases: x1 with 0.04 UI read 0.7191 UI of eye width against 0.7011. The
    closed form must equal the pattern run through the model's own clock path
    and tracker."""
    from scipy.signal import lfilter

    d = 0.04
    ck = ClockingConfig(scheme="forwarded_qdr", pll_profile=PROFILE, tx_dcd_ui=d, tree_delay_ps=30.0, tree_bw_hz=20e9,
                        track_bw_hz=5e6, correlation=0.9)
    fc = ForwardedClock(LinkConfig(clocking=ck))
    offs = np.array(fc.sampling_offsets_ui())
    p = np.tile(0.5 * d * np.array([-1.0, -1.0, 1.0, 1.0]), 1 << 12)
    delta = p - fc._through_clock_path(fc.rho * p, None)
    b, a = fc._tracker_coefficients()
    delta = delta - lfilter(b, a, delta)
    assert offs == pytest.approx(delta[-4:], abs=1e-6)
    assert abs(abs(offs[0]) - abs(offs[1])) > 0.01                # unequal: not DDR's +-leak d/2 on every phase
    assert offs[2] == pytest.approx(-offs[0]) and offs[3] == pytest.approx(-offs[1])
    # an ideal tree carries it exactly (nothing left); a local PLL regenerates the clock (all of it)
    ideal = ForwardedClock(LinkConfig(clocking=ClockingConfig(scheme="forwarded_qdr", pll_profile=PROFILE, tx_dcd_ui=d)))
    assert ideal.sampling_offsets_ui() == (0.0,)
    pll = ForwardedClock(LinkConfig(clocking=ClockingConfig(scheme="forwarded_qdr", pll_profile=PROFILE, tx_dcd_ui=d,
                                                            local_pll_profile=LOCAL, local_pll_fn_hz=1e6)))
    assert pll.sampling_offsets_ui() == pytest.approx((-0.02, -0.02, 0.02, 0.02))
    # DDR is as it was: one leak at fs/2, the same on both phases
    ddr = ForwardedClock(LinkConfig(clocking=dataclasses.replace(ck, scheme="forwarded_ddr")))
    lo, hi = ddr.sampling_offsets_ui()
    assert lo == -hi and hi == pytest.approx(0.5 * ddr.sampling_dcd_ui())


def test_qdr_tx_quadrature_error_reaches_the_sampler_through_the_leak():
    """A Tx I/Q error is common to the 4-way interleaved data and the clock:
    (-, +, -, +) q/2, a tone at fs/2, through the same leak as DDR's Tx
    duty-cycle error (~1.7 behind a ~1 UI tree, nothing with an ideal one).
    ``qdr_quadrature_ui`` is the receiver-side skew and lands 1:1. The two are
    independent: the pairing with the wider spread is taken."""
    base = ClockingConfig(scheme="forwarded_qdr", pll_profile=PROFILE, tree_delay_ps=30.0, tree_bw_hz=20e9)
    leak = 2.0 * ForwardedClock(LinkConfig(clocking=dataclasses.replace(base, scheme="forwarded_ddr", tx_dcd_ui=0.5))).sampling_dcd_ui()
    assert 1.5 < leak < 1.8
    tx = np.array(ForwardedClock(LinkConfig(clocking=dataclasses.replace(base, tx_qdr_quadrature_ui=0.06))).sampling_offsets_ui())
    assert np.abs(tx) == pytest.approx(0.03 * leak) and tx[0] == -tx[1] == tx[2] == -tx[3]
    rx = ForwardedClock(LinkConfig(clocking=dataclasses.replace(base, qdr_quadrature_ui=0.06))).sampling_offsets_ui()
    assert rx == pytest.approx((-0.03, 0.03, -0.03, 0.03))
    both = np.array(ForwardedClock(LinkConfig(clocking=dataclasses.replace(base, qdr_quadrature_ui=0.06,
                                                                           tx_qdr_quadrature_ui=0.06))).sampling_offsets_ui())
    assert np.ptp(both) == pytest.approx(0.06 * (1.0 + leak))
    ideal = ClockingConfig(scheme="forwarded_qdr", pll_profile=PROFILE, tx_qdr_quadrature_ui=0.06)
    assert ForwardedClock(LinkConfig(clocking=ideal)).sampling_offsets_ui() == (0.0,)
    with pytest.raises(ValueError, match="forwarded_qdr"):
        ClockingConfig(tx_qdr_quadrature_ui=0.01)
