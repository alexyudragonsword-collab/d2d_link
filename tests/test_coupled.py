"""Milestone 3: the coupled-line crosstalk estimate and the budget report."""

import dataclasses
import importlib.util
import math
import json

import numpy as np
import pytest

from conftest import PROFILE, REPO
from d2d_link.channel.coupled import (coupling_fraction, describe, eps_eff_microstrip, fext_db, fext_ratio_at,
                                      trace_pitch_um)
from d2d_link.config import ChannelConfig, ClockingConfig, LaneConfig, LinkConfig, PackageConfig, SimConfig
from d2d_link.config.schema import PACKAGE_STACKUP
from d2d_link.engine import run_link

COUPLED = ChannelConfig(length_mm=25.0, xtalk="coupled")


def test_pitch_comes_from_the_survey_table_unless_configured():
    pitch, src = trace_pitch_um(LinkConfig(channel=COUPLED))
    assert pitch == pytest.approx(115.0) and src == "spec"        # midpoint of 100..130 um
    pitch, src = trace_pitch_um(LinkConfig(package=PackageConfig(kind="advanced"), channel=COUPLED))
    assert pitch == pytest.approx(40.0) and src == "spec"
    pitch, src = trace_pitch_um(LinkConfig(channel=dataclasses.replace(COUPLED, trace_pitch_um=80.0)))
    assert pitch == 80.0 and src == "config"


def test_effective_permittivity_bounds():
    e = eps_eff_microstrip(3.5, 20.0, 30.0)
    assert 1.0 < e < 3.5
    assert eps_eff_microstrip(3.5, 2000.0, 1.0) == pytest.approx(3.5, rel=0.01)   # a very wide trace: all in the dielectric
    assert eps_eff_microstrip(1.0, 20.0, 30.0) == pytest.approx(1.0)


def test_coupling_falls_with_spacing_and_grows_with_length():
    cfg = LinkConfig(channel=COUPLED)
    assert coupling_fraction(115.0, 30.0) > coupling_fraction(230.0, 30.0) > 0.0
    adj, sec = fext_db(cfg)
    assert sec < adj < 0.0
    short = fext_db(LinkConfig(channel=dataclasses.replace(COUPLED, length_mm=5.0)))[0]
    assert short < adj                                                  # a shorter coupled run: less FEXT
    r25, r5 = fext_ratio_at(cfg, 115.0), fext_ratio_at(dataclasses.replace(cfg, channel=dataclasses.replace(COUPLED, length_mm=5.0)), 115.0)
    assert math.asin(r25) == pytest.approx(5.0 * math.asin(r5), rel=1e-9)   # j sin(2 pi f tau): tau linear in length


def test_coupled_length_is_explicit_with_a_touchstone_channel():
    """A Touchstone file carries no routed length; the estimate needs one."""
    with pytest.raises(ValueError, match="coupled_length_mm"):
        ChannelConfig(kind="touchstone", file="x.s4p", xtalk="coupled")
    ok = ChannelConfig(kind="touchstone", file="x.s4p", xtalk="coupled", coupled_length_mm=12.0)
    assert LinkConfig(channel=ok).coupled_length_mm() == 12.0
    # on an analytic line the coupled length defaults to the line's length and may be shortened
    cfg = LinkConfig(channel=COUPLED)
    assert cfg.coupled_length_mm() == 25.0
    half = LinkConfig(channel=dataclasses.replace(COUPLED, coupled_length_mm=12.5))
    assert math.asin(fext_ratio_at(half, 115.0)) == pytest.approx(0.5 * math.asin(fext_ratio_at(cfg, 115.0)), rel=1e-9)
    d = describe(half)
    assert d["coupled_length_mm"] == 12.5 and d["stackup_source"] == "model" and d["eps_eff"] == pytest.approx(cfg.rlgc()["eps_eff"])
    assert describe(LinkConfig(channel=dataclasses.replace(COUPLED, eps_r=3.0)))["stackup_source"] == "config"


def test_homogeneous_dielectric_couples_no_fext():
    # eps_eff == eps_r (a stripline at this order): the odd and even modes travel together
    cfg = LinkConfig(channel=dataclasses.replace(COUPLED, trace_width_um=1e6, dielectric_height_um=1.0))
    assert fext_db(cfg)[0] < -100.0


def test_cap_and_explicit_stackup():
    cfg = LinkConfig(channel=dataclasses.replace(COUPLED, length_mm=500.0, dielectric_height_um=200.0))
    assert fext_ratio_at(cfg, 115.0) == pytest.approx(1.0)        # sin(2 pi f_N tau) saturates at 0 dB (0.13.6; -3 dB cap before)
    st = LinkConfig(channel=dataclasses.replace(COUPLED, eps_r=4.0)).stackup()
    assert st["eps_r"] == 4.0 and st["trace_width_um"] == PACKAGE_STACKUP["standard"]["trace_width_um"]
    with pytest.raises(ValueError):
        ChannelConfig(eps_r=0.5)


def test_coupled_mode_feeds_the_lane_model():
    cfg = LinkConfig(channel=COUPLED, lanes=LaneConfig(count=3), clocking=ClockingConfig(pll_profile=PROFILE),
                     sim=SimConfig(stat_phase_points=16))
    assert cfg.xtalk_db() == fext_db(cfg)
    res = run_link(cfg)
    assert res.stat[1].extras["xtalk_rms_v"] > 0.0
    d = describe(cfg)
    assert d["pitch_source"] == "spec" and d["fext_adjacent_db"] == pytest.approx(cfg.xtalk_db()[0])
    # the standard package at its survey reach: the estimate is stronger than the behavioural preset
    assert fext_db(cfg)[0] > -30.0


@pytest.fixture(scope="module")
def budget_tool():
    spec = importlib.util.spec_from_file_location("budget_report", REPO / "tools" / "budget_report.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_budget_report_markdown_and_json(budget_tool, tmp_path):
    cfg = LinkConfig(channel=COUPLED, lanes=LaneConfig(count=2, skew_ps=(0.0, 2.0), deskew_step_ps=1.0),
                     clocking=ClockingConfig(pll_profile=PROFILE, data_path_rj_s=200e-15, track_bw_hz=2e6,
                                             pi_step_ui=1 / 64),
                     sim=SimConfig(stat_phase_points=16))
    rep = budget_tool.build(cfg)
    md = budget_tool.to_markdown(rep)
    for needle in ("# Timing budget", "## Clock-path jitter", "## Targets", "source: spec", "stricter than the spec's criterion",
                   "## Lanes", "| 1 | 1 |"):
        assert needle in md, needle
    terms = {r["term"]: r for r in rep["jitter_budget"]}
    total = terms["total (power sum)"]["fs"]
    assert total == pytest.approx(np.sqrt(sum(r["fs"] ** 2 for n, r in terms.items() if not n.startswith("total"))))
    assert terms["phase-interpolator quantisation (uniform)"]["fs"] > 0.0
    assert rep["crosstalk"]["mode"] == "coupled" and rep["crosstalk"]["pitch_source"] == "spec"
    json.loads(json.dumps(rep))                                         # serialisable
    out = tmp_path / "b.md"
    assert budget_tool.main([str(REPO / "configs" / "standard_32g_x1.yaml"), "-o", str(out),
                             "--json", str(tmp_path / "b.json")]) == 0
    assert out.exists() and (tmp_path / "b.json").exists()


def test_sensitivity_report_names_the_deciding_guesses(budget_tool):
    """Every model preset and survey number the verdict leans on is perturbed;
    a target set just inside the nominal eye is flipped by the loss knobs."""
    from d2d_link.config import TargetConfig

    cfg = LinkConfig(channel=ChannelConfig(length_mm=25.0), clocking=ClockingConfig(pll_profile=PROFILE),
                     sim=SimConfig(stat_phase_points=16),
                     target=TargetConfig(eye_height_mv=215.0, ber=1e-27))   # 222 mV nominal: 20 % more skin loss (203) closes it (BER pinned: 0.17.0)
    sens = budget_tool.sensitivity(cfg)
    labels = {r["label"]: r for r in sens["rows"]}
    assert {"rdc_ohm_m", "r_skin", "loss_tangent", "z0_ohm", "target.eye_height_mv", "target.eye_width_ui"} <= set(labels)
    assert "trace_pitch_um" not in labels                                   # one lane: no crosstalk knobs
    assert labels["r_skin"]["source"] == "model" and labels["target.eye_width_ui"]["source"] == "spec"
    assert labels["target.eye_height_mv"]["source"] == "config"
    assert sens["nominal"]["passes"] and labels["r_skin"]["flips"] and labels["target.eye_height_mv"]["flips"]
    assert labels["r_skin"]["high"]["passes"] is False and labels["r_skin"]["low"]["passes"] is True
    assert labels["z0_ohm"]["low"]["passes"] is False                      # 40 ohm into 50 ohm terminations: reflections
    assert not labels["rdc_ohm_m"]["flips"]                                # DC resistance does not decide anything
    md = budget_tool.sensitivity_markdown(sens)
    assert "Verdict-deciding:" in md and "r_skin" in md
    coupled = LinkConfig(channel=COUPLED, lanes=LaneConfig(count=3), sim=SimConfig(stat_phase_points=16))
    knobs = {k["label"]: k for k in budget_tool.sensitivity_knobs(coupled)}
    assert {"trace_pitch_um", "eps_r", "dielectric_height_um", "trace_width_um"} <= set(knobs)
    assert knobs["trace_pitch_um"]["source"] == "spec" and knobs["eps_r"]["source"] == "model"



def test_stripline_has_no_first_order_fext_and_a_slower_line():
    """A homogeneous dielectric lets the odd and even modes travel together:
    eps_eff = eps_r, the first-order far-end term vanishes (the floor -300 dB),
    and the same geometry's line is slower (L, C from eps_r, not Hammerstad)."""
    micro = LinkConfig(channel=COUPLED)
    strip = LinkConfig(channel=dataclasses.replace(COUPLED, routing="stripline"))
    assert strip.stackup()["eps_eff"] == strip.stackup()["eps_r"] == 3.5 and strip.stackup()["routing"] == "stripline"
    assert micro.stackup()["eps_eff"] < 3.5
    assert fext_db(strip) == (-300.0, -300.0) and fext_db(micro)[0] > -30.0
    assert strip.rlgc()["l_h_m"] > micro.rlgc()["l_h_m"] and strip.coupled_delay_s() > micro.coupled_delay_s()
    assert describe(strip)["mismatch"] == 0.0
    # the near-end coefficient adds the two couplings the far end subtracts:
    # kappa (1 + eps_eff/eps_r) / 4 -- kappa / 2 in the stripline, where they are equal
    nx = dataclasses.replace(COUPLED, xtalk_next="coupled")
    m_kb, s_kb = LinkConfig(channel=nx).next_ratio(), LinkConfig(channel=dataclasses.replace(nx, routing="stripline")).next_ratio()
    k = coupling_fraction(trace_pitch_um(LinkConfig(channel=nx))[0], micro.stackup()["dielectric_height_um"])
    assert s_kb == pytest.approx(k / 2) and m_kb == pytest.approx(k * (1 + micro.stackup()["eps_eff"] / 3.5) / 4) and m_kb < s_kb


def test_sensitivity_knobs_cover_the_clock_claims_and_step_db_levels(budget_tool):
    """Example 11 found the x16 module's remaining jitter budget in three
    config values no table sources (data path 200 fs, wander 200 fs, tree
    100 fs), and the x1 eye in the borrowed PLL profile's level: all are
    knobs now (none flips a verdict alone, 0.13.6). dB
    levels move by +-3 dB, not +-20 % (of -30 dB, a factor 2 in amplitude)."""
    from d2d_link.config import load_config

    x1 = {k["label"]: k for k in budget_tool.sensitivity_knobs(load_config(REPO / "configs" / "standard_32g_x1.yaml"))}
    assert {"data_path_rj_s", "clock_path_rj_s", "tree_rj_s", "pll_shift_db"} <= set(x1)
    assert x1["pll_shift_db"]["step"] == 3.0 and x1["pll_shift_db"]["source"] == "model" and x1["tree_rj_s"]["rel"] == 0.2
    m = {k["label"]: k for k in budget_tool.sensitivity_knobs(load_config(REPO / "configs" / "standard_32g_x16_module.yaml"))}
    assert {"data_path_wander_s", "clock_path_wander_s", "local_pll_shift_db", "xtalk_second_db"} <= set(m)
    assert m["xtalk_adjacent_db"]["step"] == 3.0 and "rel" not in m["xtalk_adjacent_db"]
    assert m["xtalk_second_db"]["nominal"] == m["xtalk_adjacent_db"]["nominal"] - 12.0 and m["xtalk_second_db"]["source"] == "model"


def test_sensitivity_knob_defects_from_the_fourth_health_check(budget_tool):
    """The nearest-neighbour knob pins the second neighbour; a side the config
    refuses is reported, not fatal; a profile shift the config sets is its
    own claim; a jitter the clocking filters away is not run."""
    import dataclasses

    from d2d_link.config import load_config

    m = load_config(REPO / "configs" / "standard_32g_x16_module.yaml")
    knobs = {k["label"]: k for k in budget_tool.sensitivity_knobs(m)}
    assert knobs["xtalk_adjacent_db"]["pin"] == {"channel.xtalk_second_db": knobs["xtalk_second_db"]["nominal"]}
    assert "clock_path_rj_s" not in knobs                     # behind the 1 MHz local PLL: 331.62 fs either way
    assert "data_path_rj_s" in knobs
    shifted = dataclasses.replace(m, clocking=dataclasses.replace(m.clocking, pll_shift_db=6.0))
    assert {k["label"]: k for k in budget_tool.sensitivity_knobs(shifted)}["pll_shift_db"]["source"] == "config"
    small = LinkConfig(channel=dataclasses.replace(ChannelConfig(length_mm=2.0), xtalk="fext", xtalk_adjacent_db=-2.0),
                       lanes=LaneConfig(count=2), sim=SimConfig(stat_phase_points=16))
    sens = budget_tool.sensitivity(small)                     # +3 dB would make the level positive: refused
    adj = next(r for r in sens["rows"] if r["label"] == "xtalk_adjacent_db")
    assert adj["high"]["passes"] is None and "skipped" in adj["high"] and adj["low"]["passes"] is not None
    assert "n/a (refused by the config)" in budget_tool.sensitivity_markdown(sens)


def test_report_and_sensitivity_show_the_deterministic_clock_offsets(budget_tool):
    """Eighth health check: a QDR I/Q skew of 0.06 UI cost 0.058 UI of eye
    width and neither the report nor ``--sensitivity`` showed it -- the
    jitter table is RMS terms only, and the knob filter drops what moves no
    RMS. The report now prints the phases' offsets and their box beside the
    table (not in its power sum), and a non-zero offset setting is a knob."""
    from d2d_link.clock.forwarded import ForwardedClock
    from d2d_link.config import ClockingConfig
    from d2d_link.engine import run_link

    ck = ClockingConfig(scheme="forwarded_qdr", pll_profile="data/clock_profiles/bench_markulic16_sspll_40m_10p24g.yaml",
                        tree_delay_ps=30.0, tree_bw_hz=20e9, dcd_ui=0.02, tx_dcd_ui=0.02, qdr_quadrature_ui=0.06,
                        tx_qdr_quadrature_ui=0.01)
    cfg = LinkConfig(channel=ChannelConfig(length_mm=2.0), clocking=ck, sim=SimConfig(stat_phase_points=16))
    clock = ForwardedClock(cfg)
    rep = budget_tool.report(cfg, run_link(cfg), clock)
    so = rep["sampling_offsets"]
    assert so["offsets_ui"] == list(clock.sampling_offsets_ui()) and len(so["offsets_ui"]) == 4 and so["box_ui"] > 0.06
    total = next(r for r in rep["jitter_budget"] if r["term"].startswith("total"))
    assert total["fs"] == pytest.approx(1e15 * math.hypot(clock.budget().total_s, clock.quantisation_sigma_s()))   # the box is not in it
    md = budget_tool.to_markdown(rep)
    assert "Deterministic sampling-phase offsets" in md and f"a box {so['box_ui']:.4f} UI wide" in md
    knobs = {k["label"]: k for k in budget_tool.sensitivity_knobs(cfg)}
    for name in ("dcd_ui", "tx_dcd_ui", "qdr_quadrature_ui", "tx_qdr_quadrature_ui"):
        assert knobs[name]["rel"] == 0.2 and knobs[name]["source"] == "config", name
    plain = LinkConfig(channel=ChannelConfig(length_mm=2.0), sim=SimConfig(stat_phase_points=16))
    rep0 = budget_tool.report(plain, run_link(plain), ForwardedClock(plain))
    assert rep0["sampling_offsets"]["box_ui"] == 0.0 and "Deterministic sampling-phase offsets" not in budget_tool.to_markdown(rep0)
    assert not {"dcd_ui", "tx_dcd_ui", "qdr_quadrature_ui"} & {k["label"] for k in budget_tool.sensitivity_knobs(plain)}
