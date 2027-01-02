"""The receiver front end the bundled configs carry since 0.20.0 (a
first-order pole at 32 GHz, noise at the sampler), through everything that
reads it.

The tenth health check: every engine-consistency test ran a flat front end,
the coupled x5 module never went through the time engine, and five ways of
breaking the front-end path passed the whole suite -- crosstalk that skips
the pole, a CTLE that drops it, a rate change that scales it, a sensitivity
row that never reruns, a report that calls every receiver flat. The numbers
quoted are what the unbroken code gives.
"""

import dataclasses

import numpy as np
import pytest

from conftest import PROFILE, REPO
from d2d_link.channel.model import lane_response, link_response, rx_response
from d2d_link.clock.forwarded import ForwardedClock
from d2d_link.config import (ChannelConfig, ClockingConfig, CtleConfig, LaneConfig, LinkConfig, RxConfig, SimConfig,
                             load_config, with_data_rate)
from d2d_link.engine import run_link, run_time
from d2d_link.engine.lanes import aggressors_of, coupled_lines, lane_map, physical_skews_ps
from d2d_link.report import front_end_estimate_hz, report, sensitivity, sensitivity_knobs, to_markdown

R = dataclasses.replace
X1 = REPO / "configs" / "standard_32g_x1.yaml"
X5 = REPO / "configs" / "standard_32g_x5_coupled.yaml"


def test_engines_agree_on_the_bundled_link_with_its_front_end():
    """Iron law 3 on the front end the bundled configs state: the x1 config
    as bundled, its noise raised until errors can be counted. 54 errors,
    time / statistical 0.78 (flat: 33 errors, 0.85)."""
    x1 = load_config(X1)
    assert x1.rx.bw_hz == 32e9 and x1.rx.noise_at == "sampler"
    cfg = R(x1, rx=R(x1.rx, noise_rms_v=0.045), sim=R(x1.sim, engine="both", n_symbols=400_000, stat_phase_points=32))
    res = run_link(cfg)
    (t,) = res.time
    assert t.n_errors >= 40, t.n_errors
    (ratio,) = res.consistency_ratios()
    assert 0.5 < ratio < 2.0, ratio


def test_engines_agree_on_the_coupled_module_with_its_front_end():
    """The coupled x5 module is where the pole changes a conclusion: it
    stretches the far-end crosstalk's tail onto the sampling point (worst
    lane 3.26 -> 4.82 mV) and the module misses by 0.057 UI instead of
    0.007. Until now only the statistical engine ever ran it -- the
    fingerprint sends any config wider than 4 lanes to that engine alone.
    Every lane through both engines: 131-169 errors each at 200 k symbols,
    ratios 0.86-1.08 (flat: 73-104 errors, 0.89-1.17)."""
    x5 = load_config(X5)
    cfg = R(x5, rx=R(x5.rx, noise_rms_v=0.05), sim=R(x5.sim, engine="both", n_symbols=200_000, stat_phase_points=32))
    res = run_link(cfg)
    assert len(res.time) == 5 and all(t.n_errors >= 80 for t in res.time), [t.n_errors for t in res.time]
    for ratio in res.consistency_ratios():
        assert 0.5 < ratio < 2.0, res.consistency_ratios()


def test_time_engine_sees_the_crosstalk_the_statistical_engine_counts():
    """The crosstalk RMS at the sampling instants, measured in the time
    engine as its samples with the aggressors minus without (same seed, no
    noise), against the statistical engine's ``xtalk_rms_v`` on the x5
    module's worst lane: 4.886 against 4.871 mV with the pole, 3.304 against
    3.278 flat. An engine whose crosstalk skipped the front end would read
    the flat number here."""
    x5 = load_config(X5)
    cfg = R(x5, rx=R(x5.rx, noise_rms_v=0.0), sim=R(x5.sim, n_symbols=100_000, stat_phase_points=32))
    res = run_link(cfg)
    s = res.stat[2]
    assert 1e3 * s.extras["xtalk_rms_v"] == pytest.approx(4.871, abs=0.01)
    lm, sk = lane_map(cfg), physical_skews_ps(cfg)
    phys = lm.logical_to_physical[s.lane]
    lr = lane_response(cfg, link_response(cfg), coupled_lines(cfg, phys))
    kw = dict(phase_ui=s.phase_ui - s.skew_residual_ui, skew_residual_ui=s.skew_residual_ui, clock=ForwardedClock(cfg),
              n_keep_samples=100_000)
    loud = run_time(cfg, lr, s.lane, aggressors=aggressors_of(cfg, lm, phys, sk), **kw)
    quiet = run_time(cfg, lr, s.lane, aggressors=(), **kw)
    assert float(np.std(loud.samples - quiet.samples)) == pytest.approx(s.extras["xtalk_rms_v"], rel=0.01)


def _touchstone_x3(tmp_path) -> ChannelConfig:
    skrf = pytest.importorskip("skrf")
    f = np.linspace(0.0, 80e9, 801)
    h = np.exp(-f / 60e9) * np.exp(-2j * np.pi * f * 150e-12)
    n = 3
    sp = np.zeros((f.size, 2 * n, 2 * n), dtype=complex)
    for i in range(n):
        sp[:, n + i, i] = sp[:, i, n + i] = h
        for j in range(n):
            if abs(i - j) == 1:
                sp[:, n + i, j] = sp[:, j, n + i] = 0.05j * (f / 16e9) * h
    skrf.Network(f=f, s=sp, z0=50.0, f_unit="Hz").write_touchstone(str(tmp_path / "three"), form="ri")
    return ChannelConfig(kind="touchstone", file=str(tmp_path / "three.s6p"), touchstone_mode="single_ended",
                         xtalk="touchstone", coupled_length_mm=20.0)


@pytest.mark.parametrize("case", ["fext", "next", "ctle", "coupled", "touchstone"])
def test_every_pulse_the_receiver_sees_carries_the_pole(case, tmp_path):
    """The front end sits behind everything that arrives at the pads, so the
    pole multiplies the through pulse and every crosstalk pulse alike, with
    or without a CTLE in series: spectrum with the pole = spectrum without
    x 1 / (1 + j f / bw). On the waveform grid the two agree to 5e-4 of the
    spectrum's peak, 5.5e-3 for the near-end pulse (no line delay: the
    window cuts its start). A near-end or Touchstone crosstalk path built
    without the pole is 0.35-0.42 off, and so is a CTLE that replaces the
    pole -- both passed the suite until the tenth health check."""
    lanes = LaneConfig(count=3)
    rx = RxConfig()
    if case == "fext":
        ch = ChannelConfig(length_mm=25.0, xtalk="fext")
    elif case == "next":
        ch, lanes = ChannelConfig(length_mm=25.0, xtalk="none", xtalk_next="fixed", next_db=-16.0), LaneConfig(count=3, reverse_adjacent=(0,))
    elif case == "ctle":
        ch, rx = ChannelConfig(length_mm=35.0, xtalk="fext"), RxConfig(ctle=CtleConfig(enable=True, peak_db=4.0))
    elif case == "coupled":
        base = load_config(X5)
        ch, lanes = R(base.channel, xtalk_next="coupled"), R(base.lanes, reverse_adjacent=(0,))
    else:
        ch = _touchstone_x3(tmp_path)
    flat_cfg = LinkConfig(channel=ch, lanes=lanes, rx=rx)
    pole_cfg = R(flat_cfg, rx=R(rx, bw_hz=24e9))
    flat, pole = link_response(flat_cfg), link_response(pole_cfg)
    expect = {"fext": {1, 2}, "next": {"next"}, "ctle": {1, 2}, "coupled": {1, 2, "next"}, "touchstone": {1}}[case]
    assert expect <= set(pole.xtalk_pulses), set(pole.xtalk_pulses)
    pairs = [("through", flat.pulse.y, pole.pulse.y)] + [(k, flat.xtalk_pulses[k].y, pole.xtalk_pulses[k].y) for k in pole.xtalk_pulses]
    f = np.fft.rfftfreq(flat.pulse.y.size, flat_cfg.dt)
    h = rx_response(pole_cfg, f)
    assert abs(h[np.argmin(np.abs(f - 24e9))]) == pytest.approx(2 ** -0.5, rel=2e-3)
    for key, y_flat, y_pole in pairs:
        if key not in expect and key != "through" and not np.any(y_flat):
            continue                               # a neighbour the file does not couple (its second one)
        a, b = np.fft.rfft(y_flat), np.fft.rfft(y_pole)
        err = np.max(np.abs(b - a * h)) / np.max(np.abs(b))
        assert err < 2e-2, (case, key, err)
        assert np.max(np.abs(y_pole - y_flat)) > 0.05 * np.max(np.abs(y_pole)), (case, key)     # the pole is not a no-op here


def test_changing_the_rate_leaves_the_front_end():
    """The front end is hardware: 32 GHz at every rate the link runs (the
    project owner's decision, 0.20.0). ``with_data_rate`` keeps it, the
    sensitivity row still calls it the preset's estimate, and the flat
    config's design side is that same bandwidth -- until 0.20.1 the preset
    was a multiple of f_Nyquist, so the same 32 GHz read "config" at
    16 GT/s and the flat row's design side was 4 GHz at 4 GT/s."""
    x1 = load_config(X1)
    assert front_end_estimate_hz(x1) == 32e9
    for rate in (4.0, 8.0, 12.0, 16.0, 24.0, 32.0):
        cfg = with_data_rate(x1, rate)
        assert cfg.rx.bw_hz == 32e9, rate
        (row,) = [k for k in sensitivity_knobs(cfg) if k["path"] == "rx.bw_hz"]
        assert (row["label"], row["source"], row["nominal"]) == ("rx_bw_hz", "model", 32e9), rate
        (row,) = [k for k in sensitivity_knobs(R(cfg, rx=R(cfg.rx, bw_hz=None))) if k["path"] == "rx.bw_hz"]
        assert (row["label"], row["source"]) == ("rx_bw_hz (flat)", "model") and row["sides"]["low"] == 32e9, rate
    (row,) = [k for k in sensitivity_knobs(R(x1, rx=R(x1.rx, bw_hz=24e9))) if k["path"] == "rx.bw_hz"]
    assert row["source"] == "config"
    adv = load_config(REPO / "configs" / "advanced_32g_x64_spare.yaml")
    (row,) = [k for k in sensitivity_knobs(adv) if k["path"] == "rx.bw_hz"]
    assert row["source"] == "model" and front_end_estimate_hz(adv) == 32e9


def test_the_flat_row_reruns_its_design_side():
    """A config with no front-end bandwidth gets one row with one design
    side, the preset's pole, and that side is really run: on the x1 link
    without its bandwidth the flat nominal is +0.205 and the design side is
    the bundled x1 itself, +0.159. 0.20.0 dropped the assertion that read
    the run, and a row whose sides both repeated the nominal passed."""
    x1 = load_config(X1)
    flat = R(x1, rx=R(x1.rx, bw_hz=None), sim=R(x1.sim, stat_phase_points=16))
    s = sensitivity(flat)
    assert s["nominal"]["margin"] == pytest.approx(0.2053, abs=1e-3)
    (row,) = [r for r in s["rows"] if r["path"] == "rx.bw_hz"]
    assert row["label"] == "rx_bw_hz (flat)" and not row["flips"]
    assert row["low"]["value"] == 32e9 and row["low"]["margin"] == pytest.approx(0.1591, abs=1e-3)
    assert row["high"]["margin"] == s["nominal"]["margin"]
    bundled = run_link(R(x1, sim=R(x1.sim, stat_phase_points=16)))
    assert row["low"]["margin"] == pytest.approx(bundled.worst.margin, abs=1e-12)


def test_the_report_says_which_front_end_the_verdict_rests_on():
    """The Receiver line of the budget report and of the GUI's results page:
    the bundled bandwidth with the word that it is an estimate, another
    bandwidth as the config's own, none as the idealisation it is."""
    from d2d_link.gui.app import _receiver_text

    x1 = load_config(X1)
    small = R(x1, sim=R(x1.sim, stat_phase_points=16))
    cases = {"bundled": (small, "Front end 32 GHz first-order (a model estimate, not a specification value)"),
             "own": (R(small, rx=R(small.rx, bw_hz=24e9)), "Front end 24 GHz first-order;"),
             "flat": (R(small, rx=R(small.rx, bw_hz=None)), "Front end flat (an idealisation: no front-end pole)")}
    for name, (cfg, text) in cases.items():
        rep = report(cfg, run_link(cfg), ForwardedClock(cfg))
        assert rep["receiver"]["bw_source"] == {"bundled": "model", "own": "config", "flat": None}[name]
        line = next(ln for ln in to_markdown(rep).splitlines() if ln.startswith("Front end"))
        assert line.startswith(text), (name, line)
        assert ("estimate" in line) == (name == "bundled") and ("flat" in line) == (name == "flat"), (name, line)
        gui = _receiver_text(rep)
        assert gui.startswith(text), (name, gui)


def test_engines_agree_with_a_ctle_behind_the_front_end():
    """A CTLE in series with the pole, through both engines at a countable
    BER: 123 errors, time / statistical 0.87. The only CTLE link the engines
    were compared on had a flat front end (the fingerprint's
    ``inf_tracker_ctle``)."""
    cfg = LinkConfig(channel=ChannelConfig(length_mm=35.0),
                     clocking=ClockingConfig(pll_profile=PROFILE, data_path_rj_s=200e-15, clock_path_rj_s=200e-15),
                     rx=RxConfig(bw_hz=24e9, ctle=CtleConfig(enable=True, peak_db=4.0), noise_rms_v=0.045),
                     sim=SimConfig(n_symbols=400_000, engine="both", stat_phase_points=32))
    res = run_link(cfg)
    (t,) = res.time
    assert t.n_errors >= 40, t.n_errors
    (ratio,) = res.consistency_ratios()
    assert 0.5 < ratio < 2.0, ratio
