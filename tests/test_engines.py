"""Invariant #3: the statistical engine leads; the time engine agrees within 2x
under LTI + Gaussian noise wherever it can count errors."""

import dataclasses
import math

import pytest

from conftest import PROFILE, REPO
from d2d_link.config import ChannelConfig, ClockingConfig, LinkConfig, RxConfig, SimConfig, load_config
from d2d_link.engine import run_link, run_statistical, run_time

BASE = LinkConfig(channel=ChannelConfig(length_mm=25.0),
                  clocking=ClockingConfig(pll_profile=PROFILE, data_path_rj_s=200e-15, clock_path_rj_s=200e-15,
                                          track_bw_hz=2e6),
                  sim=SimConfig(n_symbols=400_000, stat_phase_points=32))


def _ratio(cfg):
    s = run_statistical(cfg)
    t = run_time(cfg, phase_ui=s.phase_ui)
    assert t.n_errors >= 25, f"too few errors to compare: {t.n_errors}"
    # the "~1e-4" points: hold them there (4.7e-4 / 1.3e-4 / 3.6e-4 at the seventh health check)
    assert 3e-5 < s.ber < 3e-3, s.ber
    return t.ber / s.ber, s, t


def test_noise_dominated_within_2x():
    r, s, t = _ratio(dataclasses.replace(BASE, rx=RxConfig(noise_rms_v=0.05)))
    assert 0.5 < r < 2.0, (r, s.ber, t.ber)


def test_jitter_dominated_within_2x():
    cfg = dataclasses.replace(BASE, clocking=dataclasses.replace(BASE.clocking, data_path_rj_s=3e-12,
                                                                 clock_path_rj_s=3e-12, track_bw_hz=None),
                              rx=RxConfig(noise_rms_v=3e-3), sim=dataclasses.replace(BASE.sim, n_symbols=1_000_000))
    r, s, t = _ratio(cfg)
    assert 0.5 < r < 2.0, (r, s.ber, t.ber)


def test_mixed_noise_and_jitter_within_2x():
    cfg = dataclasses.replace(BASE, clocking=dataclasses.replace(BASE.clocking, data_path_rj_s=2e-12,
                                                                 clock_path_rj_s=2e-12, track_bw_hz=None),
                              rx=RxConfig(noise_rms_v=0.045), sim=dataclasses.replace(BASE.sim, n_symbols=600_000))
    r, s, t = _ratio(cfg)
    assert 0.5 < r < 2.0, (r, s.ber, t.ber)


def test_statistical_is_the_default_engine():
    cfg = load_config(REPO / "configs" / "standard_32g_x1.yaml")
    assert cfg.sim.engine == "statistical"
    res = run_link(dataclasses.replace(cfg, sim=dataclasses.replace(cfg.sim, stat_phase_points=16)))
    assert res.time == [] and len(res.stat) == 1
    s = res.stat[0]                                       # its BER is 0.0 in float: compare in the log domain
    assert s.log10_ber < math.log10(s.target_ber) - 100   # far below the 1e-15 target no time run could check


def test_both_engines_through_run_link():
    cfg = dataclasses.replace(BASE, rx=RxConfig(noise_rms_v=0.05),
                              sim=dataclasses.replace(BASE.sim, engine="both", n_symbols=200_000))
    res = run_link(cfg)
    (ratio,) = res.consistency_ratios()
    assert 0.5 < ratio < 2.0
    assert "time lane 0" in res.summary()


def test_reach_is_within_2x_of_the_survey():
    """The brief's acceptance: the reach of the milestone-1 link is within 2x
    of the package's table reach (25 mm). With the bundled tree, at the 32
    GT/s raw BER 1e-15 and the 0.65 UI tier (0.17.0) the last passing length
    is 44 mm -- 1.76x (example 02): 0.6517 UI there, 0.6447 at 45 mm, since
    0.20.0 gave the bundled configs a 32 GHz front-end pole. With the flat
    front end it was 51 mm (0.6533 UI; 52 mm 0.6458), 2.04x: just outside
    the band, and the idealisation was worth 7 mm of reach.

    Until the tenth health check this test and example 02 read the reach off
    a 5 mm grid -- 40 mm and 1.60x, flat 50 mm and "exactly 2.00x, on the
    criterion's edge" -- and asserted ``40.0 / reach == 1.6``, a constant
    that no engine could fail. Until the seventh it ran an ideal tree on a
    10..60 mm grid that skipped 50 mm; 0.13's docstring (0.75 UI, no length
    passes) had outlived two target changes."""
    from d2d_link.spec import survey

    cfg = load_config(REPO / "configs" / "standard_32g_x1.yaml")
    cfg = dataclasses.replace(cfg, sim=dataclasses.replace(cfg.sim, stat_phase_points=16))
    reach = survey("reach_mm", cfg.package.kind).value

    def last_passing(base, lengths):
        width = {length: run_statistical(dataclasses.replace(base, channel=dataclasses.replace(base.channel, length_mm=length)))
                 for length in lengths}
        ok = [length for length in lengths if width[length].passes]
        assert ok and ok == list(lengths[:len(ok)]), {k: v.passes for k, v in width.items()}      # passes up to a length, then fails
        return ok[-1], width

    model, width = last_passing(cfg, (40.0, 43.0, 44.0, 45.0, 46.0))
    assert model == 44.0 and 0.5 <= model / reach <= 2.0 and model / reach == pytest.approx(1.76)
    assert width[44.0].eye_width_ui == pytest.approx(0.6517, abs=5e-4) and width[45.0].eye_width_ui == pytest.approx(0.6447, abs=5e-4)
    flat = dataclasses.replace(cfg, rx=dataclasses.replace(cfg.rx, bw_hz=None))
    ideal, _ = last_passing(flat, (50.0, 51.0, 52.0))
    assert ideal == 51.0 and ideal / reach == pytest.approx(2.04)          # what the flat front end claimed: just past 2x


def test_one_in_a_million_point_within_2x():
    """Invariant #3 at a BER the suite can afford: the sampler noise tuned so
    the statistics predict 1e-6 at the eye centre, 2.5e7 symbols (~25 errors
    expected). The 1e-8 point runs weekly (tests/test_engines_deep.py)."""
    from d2d_link.engine.statistical import StatisticalEngine

    cfg = dataclasses.replace(BASE, sim=dataclasses.replace(BASE.sim, n_symbols=25_000_000))
    eng = StatisticalEngine(cfg)
    phase = eng.run().phase_ui
    lo, hi = 1e-3, 0.3
    for _ in range(36):
        mid = (lo * hi) ** 0.5
        eng.sigma_n = mid
        if eng.error_probability(phase) > 1e-6:
            hi = mid
        else:
            lo = mid
    # both engines sample where the noise was tuned: left to re-centre, the
    # closed eye's best phase moves to where the pulse is tallest (+0.22 UI
    # on the causal line) and the BER there is 1.9e-7
    tuned = dataclasses.replace(cfg, rx=RxConfig(noise_rms_v=(lo * hi) ** 0.5, sampling_phase_ui=phase))
    s = run_statistical(tuned)
    assert 5e-7 < s.ber < 2e-6
    t = run_time(tuned, phase_ui=s.phase_ui)
    # independent events, not errors: the pitfall is clustered errors (35 in 35
    # bursts at the seventh health check; ~25 expected)
    assert t.n_errors >= 10 and t.error_bursts >= 20, (t.n_errors, t.error_bursts)
    assert 0.5 < t.ber / s.ber < 2.0, (t.ber, s.ber, t.n_errors)


def test_isi_support_agrees_at_low_noise():
    """The 2x points above carry 45-50 mV of noise and cannot see a 10 mV
    ISI error. With 10 uV of noise and no jitter the eye at 1e-6 is the ISI
    distribution's own tail: the statistical engine's exact PDF against the
    time engine's sampled eye over 1e6 symbols (samples mode), within 3 %.
    Both engines read the same pulse, so a model error they share (the
    non-causal line lived through every consistency test) is not what this
    sees; what it sees is the cursors one engine keeps and the other drops."""
    from d2d_link.config import TargetConfig, TxConfig

    cfg = LinkConfig(channel=ChannelConfig(length_mm=25.0), tx=TxConfig(bw_hz=60e9), rx=RxConfig(noise_rms_v=1e-5),
                     sim=SimConfig(stat_phase_points=32, n_symbols=1_000_000, time_mode="samples"),
                     target=TargetConfig(ber=1e-6))
    s = run_statistical(cfg)
    t = run_time(cfg, phase_ui=s.phase_ui)
    assert t.n_errors == 0
    assert abs(t.eye_height_sampled_v - s.eye_height_v) / s.eye_height_v < 0.03, (s.eye_height_v, t.eye_height_sampled_v)
