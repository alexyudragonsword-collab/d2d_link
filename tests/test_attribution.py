"""Eye-width attribution (report.attribution, example 12, 0.13.8)."""

import dataclasses

import pytest

from conftest import PROFILE, REPO
from d2d_link.config import ChannelConfig, ClockingConfig, LaneConfig, LinkConfig, SimConfig
from d2d_link.report import attribution, attribution_causes, attribution_markdown, shapley, switched_off


def test_shapley_shares_sum_to_the_gap_and_split_interactions_evenly():
    # a + b alone gain 1 and 2, together 5: the interaction 2 is split evenly
    v = {frozenset(): 0.0, frozenset("a"): 1.0, frozenset("b"): 2.0, frozenset("ab"): 5.0}
    s = shapley(("a", "b"), lambda S: v[frozenset(S)])
    assert s == pytest.approx({"a": 2.0, "b": 3.0}) and sum(s.values()) == pytest.approx(5.0)


def test_attribution_switches_each_cause_off_and_its_shares_close_the_gap():
    cfg = LinkConfig(channel=ChannelConfig(length_mm=10.0, xtalk="fext"), lanes=LaneConfig(count=3),
                     clocking=ClockingConfig(pll_profile=PROFILE, data_path_rj_s=200e-15, track_bw_hz=2e6,
                                             pi_step_ui=1 / 32),
                     sim=SimConfig(stat_phase_points=16))
    assert attribution_causes(cfg) == ("crosstalk", "jitter", "PI step")
    assert attribution_causes(LinkConfig()) == ("jitter",)
    off = switched_off(cfg, {"crosstalk", "jitter", "PI step"})
    assert off.channel.xtalk == "none" and off.clocking.pll_profile is None and off.pi_step_ui == 0.0
    a = attribution(cfg)
    assert len(a["subsets"]) == 8
    assert sum(a["share_ui"].values()) == pytest.approx(a["ideal_ui"] - a["full_ui"], abs=1e-12)
    assert a["ideal_ui"] > a["full_ui"] and all(a["alone_off_ui"][i] >= a["full_ui"] - 1e-9 for i in a["causes"])
    md = attribution_markdown(a)
    assert "| jitter |" in md and "| crosstalk |" in md
    assert "crosstalk" not in attribution_causes(dataclasses.replace(cfg, lanes=LaneConfig(count=1)))


def test_x1_sensitivity_numbers_the_docs_quote():
    """ROADMAP P1 #1, README and cairn/spec-sources.md quote the x1
    sensitivity: +0.205 nominal at the 32 GT/s raw BER 1e-15 (0.17.0; +0.091
    at 1e-27), nothing flips; example 13 prints its nearest sides, the 0.70 UI
    target (+0.119; +0.013 at 1e-27) and the PLL profile 3 dB up (+0.161;
    +0.029). Example 13 prints the
    same for every bundled config (the module ones take minutes); x1 is the
    one cheap enough for the suite (~15 s). Before 0.14.2 no test or
    expected output produced these numbers (fourth health check)."""
    from d2d_link.config import load_config
    from d2d_link.report import sensitivity

    x1 = load_config(REPO / "configs" / "standard_32g_x1.yaml")
    s = sensitivity(x1)
    assert s["nominal"]["passes"] and s["nominal"]["margin"] == pytest.approx(0.1591, abs=5e-4)
    assert not any(r["flips"] for r in s["rows"])
    rows = {r["label"]: r for r in s["rows"]}
    assert rows["target.eye_width_ui"]["high"]["margin"] == pytest.approx(0.076, abs=1e-3)
    assert rows["pll_shift_db"]["high"]["margin"] == pytest.approx(0.117, abs=1e-3)
    # the front end is an estimate the bundled configs now state (0.20.0: 2 f_N = 32 GHz, +-20 %)
    fe = rows["rx_bw_hz"]
    assert fe["source"] == "model" and fe["low"]["value"] == pytest.approx(25.6e9) and fe["high"]["value"] == pytest.approx(38.4e9)
    assert fe["low"]["margin"] == pytest.approx(0.138, abs=1e-3) and fe["high"]["margin"] == pytest.approx(0.171, abs=1e-3)
    sides = sorted(r[k]["margin"] for r in s["rows"] for k in ("low", "high"))
    assert sides[0] == rows["target.eye_width_ui"]["high"]["margin"]          # the nearest side is the target's
    # a config that states another bandwidth is making its own claim, and one that states none gets the
    # flat idealisation's row (0.15.2): one design side, the 2 f_N pole -- which is the bundled nominal
    from d2d_link.report import sensitivity_knobs

    own = {k["label"]: k for k in sensitivity_knobs(dataclasses.replace(x1, rx=dataclasses.replace(x1.rx, bw_hz=24e9)))}
    assert own["rx_bw_hz"]["source"] == "config"
    flat = {k["label"]: k for k in sensitivity_knobs(dataclasses.replace(x1, rx=dataclasses.replace(x1.rx, bw_hz=None)))}
    assert flat["rx_bw_hz (flat)"]["source"] == "model" and flat["rx_bw_hz (flat)"]["sides"]["low"] == 32e9


def test_jitter_off_clears_the_quarter_rate_skew():
    """The QDR I/Q skew is a clock-phase error: switching jitter off removes
    it with the duty-cycle error (0.15.5; sixth health check)."""
    from d2d_link.report import switched_off

    cfg = LinkConfig(clocking=ClockingConfig(scheme="forwarded_qdr", pll_profile=PROFILE, dcd_ui=0.02, qdr_quadrature_ui=0.06))
    ck = switched_off(cfg, {"jitter"}).clocking
    assert ck.qdr_quadrature_ui == 0.0 and ck.dcd_ui == 0.0 and ck.scheme == "forwarded_qdr"
