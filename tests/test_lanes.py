"""Invariant #4: lanes, skew, the shared clock and repair are configuration."""

import dataclasses

import numpy as np
import pytest

from conftest import PROFILE, REPO
from d2d_link.config import ClockingConfig, LaneConfig, LinkConfig, SimConfig, load_config
from d2d_link.engine import lane_map, run_link
from d2d_link.engine.lanes import physical_skews_ps, residual_skew_ui


def test_no_repair_reports_the_dead_lane():
    lm = lane_map(LinkConfig(lanes=LaneConfig(count=4, failed=(2,))))
    assert lm.logical_to_physical == (0, 1, 2, 3) and lm.unrepaired == (2,) and not lm.link_up


def test_spare_repair_remaps_around_the_failure():
    lm = lane_map(LinkConfig(lanes=LaneConfig(count=4, spare_count=2, failed=(1, 4), repair="spare")))
    assert lm.logical_to_physical == (0, 2, 3, 5) and lm.link_up and not lm.degraded


def test_spare_repair_runs_out():
    lm = lane_map(LinkConfig(lanes=LaneConfig(count=2, spare_count=1, failed=(0, 1), repair="spare")))
    assert not lm.link_up and lm.unrepaired


def test_width_degrade_keeps_the_intact_half():
    lm = lane_map(LinkConfig(lanes=LaneConfig(count=16, failed=(5,), repair="width_degrade")))
    assert lm.active_width == 8 and lm.logical_to_physical == tuple(range(8, 16)) and lm.degraded
    lm2 = lane_map(LinkConfig(lanes=LaneConfig(count=16, failed=(3, 12), repair="width_degrade")))
    assert lm2.active_width == 4 and lm2.logical_to_physical == tuple(range(4, 8))
    lm3 = lane_map(LinkConfig(lanes=LaneConfig(count=16, repair="width_degrade")))
    assert lm3.active_width == 16 and not lm3.degraded


def test_skews_explicit_random_and_residual():
    cfg = LinkConfig(lanes=LaneConfig(count=3, skew_ps=(1.0, -2.0), deskew_step_ps=1.5))
    assert physical_skews_ps(cfg).tolist() == [1.0, -2.0, 0.0]
    assert residual_skew_ui(cfg, 1.0) == pytest.approx(-0.5e-12 / cfg.ui)
    assert residual_skew_ui(dataclasses.replace(cfg, lanes=LaneConfig(count=3)), 7.0) == 0.0
    # a per-lane tracker follows a static offset exactly: nothing is left but the PI step
    tracked = dataclasses.replace(cfg, clocking=ClockingConfig(track_bw_hz=2e6, pi_step_ui=1 / 32))
    assert residual_skew_ui(tracked, 1.0) == 0.0 and residual_skew_ui(cfg, 1.0, tracked=True) == 0.0
    assert residual_skew_ui(tracked, 1.0, tracked=False) == pytest.approx(-0.5e-12 / cfg.ui)
    r = LinkConfig(lanes=LaneConfig(count=8, skew_sigma_ps=2.0, skew_seed=3))
    a, b = physical_skews_ps(r), physical_skews_ps(r)
    assert np.array_equal(a, b) and a.std() > 0.5


def test_single_lane_is_lane_zero_of_a_module():
    sim = SimConfig(stat_phase_points=16)
    ck = ClockingConfig(pll_profile=PROFILE, data_path_rj_s=200e-15, clock_path_rj_s=200e-15)
    one = run_link(LinkConfig(lanes=LaneConfig(count=1), clocking=ck, sim=sim))
    four = run_link(LinkConfig(lanes=LaneConfig(count=4), clocking=ck, sim=sim))
    assert len(one.stat) == 1 and len(four.stat) == 4
    a, b = four.stat[0], one.stat[0]                      # the BER is 0.0 on both: it cannot tell them apart
    assert a.eye_height_v == b.eye_height_v and a.eye_width_ui == b.eye_width_ui and a.log10_ber == b.log10_ber
    assert np.array_equal(a.bathtub_ber, b.bathtub_ber)


def test_residual_skew_moves_the_lane_off_centre():
    sim = SimConfig(stat_phase_points=16)
    ck = ClockingConfig(pll_profile=PROFILE, data_path_rj_s=200e-15, clock_path_rj_s=200e-15)
    res = run_link(LinkConfig(lanes=LaneConfig(count=2, skew_ps=(0.0, 6.0), deskew_step_ps=20.0),
                              clocking=ck, sim=sim))
    assert res.stat[1].skew_residual_ui == pytest.approx(6e-12 / res.cfg.ui)
    # off centre, the lane has only the symmetric opening around its sampling
    # instant (the eye height need not drop: a driver pole skews the pulse so
    # the height peaks later than the width's centre)
    assert res.stat[1].eye_width_ui < res.stat[0].eye_width_ui - 0.1 and res.stat[1].margin < res.stat[0].margin


def test_worst_lane_is_the_one_with_the_smallest_margin():
    """Every lane's BER at its own eye centre is below float resolution (the
    target is 1e-15 at 32 GT/s, 1e-27 below); ranking by it picked lane 0
    every time (phase-0 finding)."""
    sim = SimConfig(stat_phase_points=16)
    ck = ClockingConfig(pll_profile=PROFILE, data_path_rj_s=200e-15, clock_path_rj_s=200e-15)
    res = run_link(LinkConfig(lanes=LaneConfig(count=2, skew_ps=(0.0, 6.0), deskew_step_ps=20.0),
                              clocking=ck, sim=sim))
    assert res.worst.lane == 1 and res.worst.margin < res.stat[0].margin
    assert res.stat[0].ber == 0.0 == res.stat[1].ber                 # the number that could not rank them
    assert res.log10_ber_worst == max(r.log10_ber for r in res.stat) and res.ber_worst == 0.0
    assert res.eye_width_min_ui == res.stat[1].eye_width_ui


def test_tracked_lanes_keep_no_static_skew():
    """With a per-lane tracker the deskew residual is DC to the loop and is
    followed exactly; the two lanes are then identical but for the PI step,
    which both carry (earlier versions counted the residual and the step)."""
    sim = SimConfig(stat_phase_points=16)
    ck = ClockingConfig(pll_profile=PROFILE, data_path_rj_s=200e-15, clock_path_rj_s=200e-15,
                        track_bw_hz=2e6, pi_step_ui=1 / 64)
    res = run_link(LinkConfig(lanes=LaneConfig(count=2, skew_ps=(0.0, 6.0), deskew_step_ps=20.0),
                              clocking=ck, sim=sim))
    assert res.stat[1].skew_residual_ui == 0.0 and res.stat[1].phase_ui == res.stat[0].phase_ui
    assert res.stat[1].eye_height_v == res.stat[0].eye_height_v and res.stat[1].extras["quantisation_ui"] == 1 / 64


def test_bundled_repair_configs():
    cfg = load_config(REPO / "configs" / "standard_32g_x16_repair.yaml")
    cfg = dataclasses.replace(cfg, sim=dataclasses.replace(cfg.sim, stat_phase_points=16))
    res = run_link(cfg)
    assert res.lanes.active_width == 8 and len(res.stat) == 8 and res.lanes.link_up
    assert "repair width_degrade" in res.summary()
    adv = load_config(REPO / "configs" / "advanced_32g_x64_spare.yaml")
    lm = lane_map(adv)
    assert lm.active_width == 64 and 12 not in lm.logical_to_physical and 40 not in lm.logical_to_physical


def test_identical_lanes_share_one_statistical_run():
    """Lanes with the same neighbours at the same relative skews and the same
    residual are the same computation: run_link reuses the result (the x16
    inner lanes collapse to one run) and the numbers are those of a direct run."""
    from d2d_link.config import ChannelConfig
    from d2d_link.engine import run_statistical

    sim = SimConfig(stat_phase_points=16)
    ck = ClockingConfig(pll_profile=PROFILE, data_path_rj_s=200e-15, clock_path_rj_s=200e-15)
    res = run_link(LinkConfig(lanes=LaneConfig(count=6), channel=ChannelConfig(xtalk="fext"), clocking=ck, sim=sim))
    inner = [r for r in res.stat if r.extras["n_aggressors"] == 4]
    assert len(inner) == 2 and inner[0].eye_height_v == inner[1].eye_height_v and inner[0].lane != inner[1].lane
    assert res.stat[0].eye_height_v == res.stat[5].eye_height_v            # the two edge lanes
    assert res.stat[0].eye_height_v != inner[0].eye_height_v
    from d2d_link.channel.model import lane_response, link_response

    one = LinkConfig(lanes=LaneConfig(count=6), channel=ChannelConfig(xtalk="fext"), clocking=ck, sim=sim)
    direct = run_statistical(one, lane_response(one, link_response(one), (2, 2)),      # its own through: 2 + 2 coupled lines (0.14.1)
                             lane=2, aggressors=((1, 0.0), (2, 0.0), (1, 0.0), (2, 0.0)))
    assert direct.eye_height_v == inner[0].eye_height_v



def test_deskew_step_is_the_pi_step_under_a_tracker():
    """Phase 15: with a tracker the skew is followed exactly and only the
    phase interpolator's step remains -- and the step the deskew is made
    with is that interpolator's. 0.12 read clocking.pi_step_ui = 0 as an
    ideal PI while x16 repair / x64 spare declare a 1/16 UI deskew."""
    import dataclasses

    from d2d_link.config import ClockingConfig, LaneConfig, LinkConfig

    cfg = LinkConfig(lanes=LaneConfig(deskew_step_ps=1.95), clocking=ClockingConfig(track_bw_hz=2e6))
    assert cfg.pi_step_ui == pytest.approx(1.95e-12 / cfg.ui)
    assert dataclasses.replace(cfg, clocking=dataclasses.replace(cfg.clocking, pi_step_ui=1 / 64)).pi_step_ui == 1 / 64
    assert dataclasses.replace(cfg, lanes=dataclasses.replace(cfg.lanes, deskew_with_tracker="ideal")).pi_step_ui == 0.0
    assert dataclasses.replace(cfg, clocking=ClockingConfig()).pi_step_ui == 0.0          # no tracker: the modulo rule


def test_dedup_key_separates_lanes_with_the_same_aggressors_but_other_lines():
    """The through's cos factor counts physical lines, driven or not, so two
    lanes can see the same aggressors and still differ: on a 4-lane
    width_degrade module with lane 0 dead, physical lanes 2 and 3 both have
    one driven neighbour, but lane 2 sits between two lines. The dedup key
    carries the line count; without it lane 3 would reuse lane 2's result
    (fifth health check: no test could see this)."""
    from d2d_link.channel.model import lane_response, link_response
    from d2d_link.config import ChannelConfig
    from d2d_link.engine import run_statistical
    from d2d_link.engine.lanes import aggressors_of, coupled_lines, lane_map, physical_skews_ps

    cfg = LinkConfig(lanes=LaneConfig(count=4, failed=(0,), repair="width_degrade"),
                     channel=ChannelConfig(xtalk="fext", xtalk_adjacent_db=-18.0), sim=SimConfig(stat_phase_points=16))
    lm, sk = lane_map(cfg), physical_skews_ps(cfg)
    a2 = tuple((d, s) for d, s, _ in aggressors_of(cfg, lm, 2, sk))
    a3 = tuple((d, s) for d, s, _ in aggressors_of(cfg, lm, 3, sk))
    assert lm.logical_to_physical == (2, 3) and a2 == a3 and coupled_lines(cfg, 2) != coupled_lines(cfg, 3)
    res = run_link(cfg)
    assert res.stat[0].eye_width_ui != res.stat[1].eye_width_ui
    resp = link_response(cfg)
    for r, phys in zip(res.stat, (2, 3)):
        direct = run_statistical(cfg, lane_response(cfg, resp, coupled_lines(cfg, phys)), r.lane, r.skew_residual_ui,
                                 aggressors=a2)
        assert direct.eye_width_ui == r.eye_width_ui


def test_reverse_neighbour_only_on_an_edge_lane():
    """The return module sits beside the module's edge: a middle lane in
    lanes.reverse_adjacent would count three lines one place away (0.15.6)."""
    with pytest.raises(ValueError, match="only an edge lane"):
        LaneConfig(count=5, reverse_adjacent=(2,))
    assert LaneConfig(count=5, reverse_adjacent=(0, 4)).reverse_adjacent == (0, 4)
    assert LaneConfig(count=4, spare_count=1, repair="spare", reverse_adjacent=(4,)).reverse_adjacent == (4,)


def test_parallel_lanes_are_bit_identical(monkeypatch):
    """sim.workers runs a module's distinct lanes in processes (0.18.6): the
    x16 module 11.9 -> 3.6 s on 4 cores. Every lane's run is self-contained,
    so the results must equal the sequential ones bit for bit."""
    cfg = LinkConfig(lanes=LaneConfig(count=3, skew_ps=(0.0, 6.0, 3.0), deskew_step_ps=20.0),
                     clocking=ClockingConfig(pll_profile=PROFILE, data_path_rj_s=200e-15, clock_path_rj_s=200e-15),
                     sim=SimConfig(stat_phase_points=16))
    one = run_link(cfg)
    two = run_link(dataclasses.replace(cfg, sim=dataclasses.replace(cfg.sim, workers=2)))
    assert len({r.skew_residual_ui for r in one.stat}) > 1                       # distinct lanes, not one reused result
    for a, b in zip(one.stat, two.stat):
        assert (a.lane, a.eye_width_ui, a.eye_height_v, a.log10_ber, a.phase_ui) == (b.lane, b.eye_width_ui, b.eye_height_v, b.log10_ber, b.phase_ui)
        assert np.array_equal(a.bathtub_ber, b.bathtub_ber) and np.array_equal(a.cursors_v, b.cursors_v)
    with pytest.raises(ValueError, match="sim.workers"):
        SimConfig(workers=-1)
    # a module with neighbours, a dead lane and a spare: each lane has its own
    # aggressors and the reverse-lane phase is carried from lane to lane. Both
    # sides of the CI fingerprint are recorded with workers=0 since 0.18.6, so
    # it no longer checks this promise; these two cases do (eighth health check)
    from d2d_link.config import ChannelConfig

    mod = LinkConfig(channel=ChannelConfig(xtalk="fext", xtalk_next="fixed", next_db=-16.0),
                     lanes=LaneConfig(count=4, spare_count=1, failed=(1,), repair="spare", skew_ps=(1.0, 2.0, -3.0, 4.0, 0.5),
                                      deskew_step_ps=1.0, reverse_adjacent=(0,)),
                     clocking=ClockingConfig(pll_profile=PROFILE, data_path_rj_s=300e-15), sim=SimConfig(stat_phase_points=16))
    one = run_link(mod)
    # workers=0 is one per core: on a one-core machine that is the sequential path again and this compared it
    # with itself (ninth health check), so the core count is pinned and the pool is seen to start
    import concurrent.futures as cf
    import os

    started = []
    real_pool = cf.ProcessPoolExecutor

    def pool(*args, **kwargs):
        started.append(kwargs.get("max_workers", args[0] if args else None))
        return real_pool(*args, **kwargs)

    monkeypatch.setattr(os, "cpu_count", lambda: 3)
    monkeypatch.setattr(cf, "ProcessPoolExecutor", pool)
    par = run_link(dataclasses.replace(mod, sim=dataclasses.replace(mod.sim, workers=0)))
    assert started == [3], started
    assert len(one.stat) == 4 and len({r.eye_width_ui for r in one.stat}) > 1
    for a, b in zip(one.stat, par.stat):
        assert (a.lane, a.eye_width_ui, a.eye_height_v, a.log10_ber, a.phase_ui, a.margin) == (b.lane, b.eye_width_ui, b.eye_height_v, b.log10_ber, b.phase_ui, b.margin)
        assert np.array_equal(a.bathtub_ber, b.bathtub_ber) and np.array_equal(a.cursors_v, b.cursors_v)
        assert a.extras.get("reverse_phase_ui") == b.extras.get("reverse_phase_ui")
