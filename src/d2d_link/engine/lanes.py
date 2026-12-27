"""Lanes, skew, repair and the link-level verdict (invariant #4).

A module is ``lanes.count`` data lanes plus ``lanes.spare_count`` spares on
one forwarded clock. :func:`lane_map` decides which physical lane carries
each logical one after the failures in ``lanes.failed`` are repaired the
way the config says (spares, width degradation, or not at all);
:func:`run_link` runs every active lane through the statistical engine --
and the time engine when asked -- with that lane's residual skew, and judges
the link by its worst lane. A single lane is the same code with count = 1.
"""

from __future__ import annotations

import dataclasses
import os
import math
from dataclasses import dataclass, field

import numpy as np

from ..channel.model import LinkResponse, lane_response, link_response
from ..clock.forwarded import ForwardedClock
from ..config.schema import LinkConfig
from ..spec import survey
from .statistical import StatResult, StatisticalEngine, resolved_targets
from .timedomain import TimeResult, run_time


@dataclass(frozen=True)
class LaneMap:
    logical_to_physical: tuple[int, ...]   # active logical lanes -> physical lane
    active_width: int
    requested_width: int
    failed: tuple[int, ...]
    unrepaired: tuple[int, ...]            # failed physical lanes still carrying a logical lane
    mode: str

    @property
    def link_up(self) -> bool:
        return not self.unrepaired and self.active_width > 0

    @property
    def degraded(self) -> bool:
        return self.active_width < self.requested_width


def lane_map(cfg: LinkConfig) -> LaneMap:
    lanes = cfg.lanes
    n, spare = lanes.count, lanes.spare_count
    failed = set(lanes.failed)
    if lanes.repair == "spare":
        working = [p for p in range(n + spare) if p not in failed]
        phys = tuple(working[:n])
        unrep = () if len(working) >= n else tuple(sorted(failed))[: n - len(working)]
        if len(working) < n:
            # not enough working lanes: fill with failed ones so the shortfall is visible
            phys = tuple(working + sorted(failed)[: n - len(working)])
        return LaneMap(phys, n, n, tuple(sorted(failed)), unrep, "spare")
    if lanes.repair == "width_degrade":
        w = n
        while w >= 1:
            for start in range(0, n - w + 1, w):
                block = range(start, start + w)
                if not any(p in failed for p in block):
                    return LaneMap(tuple(block), w, n, tuple(sorted(failed)), (), "width_degrade")
            w //= 2
        return LaneMap(tuple(range(n)), 0, n, tuple(sorted(failed)), tuple(sorted(failed)), "width_degrade")
    phys = tuple(range(n))
    unrep = tuple(sorted(p for p in failed if p < n))
    return LaneMap(phys, n, n, tuple(sorted(failed)), unrep, "none")


def physical_skews_ps(cfg: LinkConfig) -> np.ndarray:
    """Static skew of every physical lane against the forwarded clock [ps]."""
    lanes = cfg.lanes
    n_phys = lanes.physical_count
    out = np.zeros(n_phys)
    given = np.asarray(lanes.skew_ps, dtype=np.float64)
    out[: given.size] = given
    if given.size == 0 and lanes.skew_sigma_ps > 0.0:
        out = np.random.default_rng([lanes.skew_seed, 0x5C3]).normal(0.0, lanes.skew_sigma_ps, n_phys)
    return out


def residual_skew_ui(cfg: LinkConfig, skew_ps: float, tracked: bool | None = None) -> float:
    """What the lane's static skew leaves at the sampler.

    With a per-lane tracker (``clocking.track_bw_hz > 0``) the answer is 0:
    a static offset is DC to the tracking loop, which follows it exactly, and
    all that remains of the deskew is the phase interpolator's quantisation,
    which the engines already carry as a uniform jitter term. Without a
    tracker the one-time deskew leaves the skew modulo its step, centred.
    Earlier versions counted both at once. ``tracked`` overrides the config's
    own answer (tests)."""
    if tracked is None:
        tracked = (cfg.clocking.track_bw_hz or 0.0) > 0.0
    if tracked:
        return 0.0
    step = cfg.lanes.deskew_step_ps
    if step <= 0.0:
        return 0.0
    r = skew_ps - step * np.round(skew_ps / step)
    return float(r * 1e-12 / cfg.ui)


@dataclass
class LinkResult:
    cfg: LinkConfig
    lanes: LaneMap
    stat: list[StatResult]
    time: list[TimeResult] = field(default_factory=list)
    skew_ps: np.ndarray = field(default_factory=lambda: np.zeros(0))
    targets: dict = field(default_factory=dict)
    spec_rows: dict = field(default_factory=dict)

    @property
    def worst(self) -> StatResult:
        """The lane with the smallest eye margin relative to its target (eye
        height or width, whichever is tighter). Not the largest BER: at a
        1e-27 target every lane's BER at its own eye centre is far below
        float resolution, and ranking by it picked lane 0 every time. Margins
        equal to 1e-9 are a tie (identical lanes differ in the last bits from
        machine to machine: a stripline module's "worst lane" flipped between
        runners); the tie goes to the lowest lane."""
        if not self.stat:
            raise ValueError("no live lane: every lane failed and none was repaired (see lanes.failed / lanes.repair)")
        return min(self.stat, key=lambda r: (round(r.margin, 9), r.lane))

    @property
    def log10_ber_worst(self) -> float:
        return max(r.log10_ber for r in self.stat)

    @property
    def ber_worst(self) -> float:
        return float(10.0 ** self.log10_ber_worst)

    @property
    def eye_height_min_v(self) -> float:
        return min(r.eye_height_v for r in self.stat)

    @property
    def eye_width_min_ui(self) -> float:
        return min(r.eye_width_ui for r in self.stat)

    @property
    def passes(self) -> bool:
        return self.lanes.link_up and all(r.passes for r in self.stat)

    def consistency_ratios(self) -> list[float]:
        """Time BER / statistical BER per lane run through both (invariant #3)."""
        by_lane = {r.lane: r for r in self.stat}
        out = []
        for t in self.time:
            if t.ber <= 0.0:
                out.append(0.0)
                continue
            try:
                out.append(float(10.0 ** (math.log10(t.ber) - by_lane[t.lane].log10_ber)))
            except OverflowError:
                out.append(float("inf"))
        return out

    def summary(self) -> str:
        lm = self.lanes
        lines = [f"link: {lm.active_width}/{lm.requested_width} lanes active (repair {lm.mode}"
                 f"{', failed ' + str(list(lm.failed)) if lm.failed else ''}"
                 f"{', UNREPAIRED ' + str(list(lm.unrepaired)) if lm.unrepaired else ''}) -> "
                 f"{'PASS' if self.passes else 'FAIL'}"]
        for r in self.stat:
            lines.append("  " + r.summary())
        for t in self.time:
            lines.append("  time " + t.summary())
        return "\n".join(lines)


def aggressors_of(cfg: LinkConfig, lm: LaneMap, phys: int, skews_ps: np.ndarray) -> tuple:
    """``(neighbour distance, relative skew [UI], aggressor physical lane)`` for
    every *active* physical lane within two places of ``phys``, plus
    ``("next", reverse_phase_ui, seed)`` when ``phys`` has a reverse-direction
    neighbour (``lanes.reverse_adjacent``) and near-end crosstalk is on.
    Failed lanes and unused spares are silent. The relative skew is the
    aggressor's static skew minus the victim's: its symbols arrive that much
    later."""
    out = []
    if cfg.channel.xtalk != "none":
        active = {p for p in lm.logical_to_physical if p not in lm.unrepaired}
        for q in sorted(active):
            d = abs(q - phys)
            if 1 <= d <= 2:
                out.append((d, float((skews_ps[q] - skews_ps[phys]) * 1e-12 / cfg.ui), q))
    if cfg.channel.xtalk_next != "none" and phys in cfg.lanes.reverse_adjacent:
        # the reverse-direction neighbour: its own symbols (seeded apart from
        # every forward lane), launched at this receiver's die, at the
        # configured phase against this module's sampling instant -- or None:
        # run_link takes the worst of REVERSE_PHASES
        ph = cfg.lanes.reverse_phase_ui
        out.append(("next", None if ph is None else float(ph), 10_000 + phys))
    return tuple(out)


#: the reverse lane's symbol phases a lane is run at when ``lanes.reverse_phase_ui``
#: is None (the return module's clock has no fixed phase to this one): the
#: worst by margin is kept. On example 08's x5 edge lanes the eye width moves
#: <= 0.0011 UI over these (the near-end pulse is ~8.5 UI long and smooth)
REVERSE_PHASES = tuple(i / 8 for i in range(8))


def _with_next_phase(aggr: tuple, phase: float) -> tuple:
    return tuple(("next", phase, a[2]) if a[0] == "next" and a[1] is None else a for a in aggr)


def coupled_lines(cfg: LinkConfig, phys: int) -> tuple[int, int]:
    """Physical lines one and two places from ``phys`` (the module's
    ``count + spare_count`` lines, driven or not, plus the return module's
    lane next to a ``lanes.reverse_adjacent`` edge since 0.14.7): what splits
    the victim's own modes (``channel.model.through_factor``). The return
    module's further lanes are not modelled, as for its near-end crosstalk.
    (0, 0) without behavioural crosstalk."""
    if cfg.channel.xtalk in ("none", "touchstone"):
        return (0, 0)
    n = cfg.lanes.count + cfg.lanes.spare_count
    one, two = (sum(0 <= phys + s * d < n for s in (-1, 1)) for d in (1, 2))
    return (one + (phys in cfg.lanes.reverse_adjacent), two)


def file_per_lane(cfg: LinkConfig) -> bool:
    """A single-ended Touchstone file that holds exactly the module's
    physical lines: then each physical lane reads its own through and its
    own neighbours from it (0.14.4). Any other file (fewer or more lanes) is
    a representative group: every lane reads ``channel.lane``'s, as before."""
    ch = cfg.channel
    if ch.kind != "touchstone" or ch.touchstone_mode != "single_ended":
        return False
    from ..channel.touchstone_se import file_lanes

    return file_lanes(ch.file, ch.touchstone_lanes) == cfg.lanes.count + cfg.lanes.spare_count



def _run_lane(cfg: LinkConfig, clock: ForwardedClock, job: tuple) -> StatResult:
    """One distinct lane's statistical run. A reverse-direction neighbour
    whose phase is free is run at every candidate phase and the worst kept."""
    lane, lresp, aggr, resid = job
    if any(a[0] == "next" and a[1] is None for a in aggr):
        best = None
        for ph in REVERSE_PHASES:
            cand = StatisticalEngine(cfg, lresp, clock, tuple((d, sk) for d, sk, _ in _with_next_phase(aggr, ph))).run(lane, resid)
            if best is None or cand.margin < best[1].margin:
                best = (ph, cand)
        ph, r = best
        r.extras["reverse_phase_ui"] = ph
        return r
    return StatisticalEngine(cfg, lresp, clock, tuple((d, sk) for d, sk, _ in aggr)).run(lane, resid)


def _run_lane_star(args):
    return _run_lane(*args)


def _run_lanes(cfg: LinkConfig, clock: ForwardedClock, jobs: list[tuple]) -> list[StatResult]:
    """The distinct lanes, in order; with ``sim.workers`` > 1 in that many
    processes (0: one per core). Each lane's run is self-contained and
    deterministic, so the results are bit for bit the sequential ones
    (0.18.6; ``tests/test_lanes.py``) -- only the wall clock changes."""
    workers = cfg.sim.workers or (os.cpu_count() or 1)
    workers = min(workers, len(jobs))
    if workers <= 1:
        return [_run_lane(cfg, clock, job) for job in jobs]
    import multiprocessing as mp
    from concurrent.futures import ProcessPoolExecutor

    # fork where it exists, chosen explicitly (Python 3.14 makes forkserver the
    # default): forkserver and spawn re-import the caller's __main__ in every
    # worker, so an example script without an `if __name__ == "__main__"` guard
    # would run itself again per worker, and code fed on stdin cannot start at
    # all (tried in 0.18.6). Forking a multi-threaded process draws a Python
    # DeprecationWarning (a lock held by another thread at fork time could
    # deadlock the child); the lane workers take no such lock. Spawn elsewhere
    # (Windows): there the caller needs the __main__ guard.
    ctx = mp.get_context("fork" if "fork" in mp.get_all_start_methods() else "spawn")
    with ProcessPoolExecutor(max_workers=workers, mp_context=ctx) as pool:
        return list(pool.map(_run_lane_star, [(cfg, clock, job) for job in jobs]))

def run_link(cfg: LinkConfig, resp: LinkResponse | None = None) -> LinkResult:
    # resolved here, before any lane runs: an off-table rate warns once per
    # process, and forked lane workers each start with the parent's record of
    # what was warned (0.19.1 resolved them last: 3 workers, 4 warnings)
    targets = resolved_targets(cfg)
    resp = resp if resp is not None else link_response(cfg)
    per_lane = file_per_lane(cfg)
    file_resp = {cfg.channel.lane: resp} if per_lane else {}
    clock = ForwardedClock(cfg)
    lm = lane_map(cfg)
    skews = physical_skews_ps(cfg)
    active = [(lane, phys) for lane, phys in enumerate(lm.logical_to_physical) if phys not in lm.unrepaired]
    aggr = {phys: aggressors_of(cfg, lm, phys, skews) for _, phys in active}
    through: dict[tuple, LinkResponse] = {}
    lane_resp = {}
    keys, jobs = [], {}
    for lane, phys in active:
        lines = coupled_lines(cfg, phys)
        if per_lane:
            # the file's own lane: its through and its neighbours; with behavioural
            # crosstalk on top (xtalk fext / coupled) the through takes the same cos
            # factor the representative path gives it (0.15.5: it did not, sixth
            # health check); with xtalk touchstone lines is (0, 0) and nothing changes
            if phys not in file_resp:
                file_resp[phys] = link_response(dataclasses.replace(cfg, channel=dataclasses.replace(cfg.channel, lane=phys)))
            lane_resp[phys] = lane_response(cfg, file_resp[phys], lines)
        else:
            if lines not in through:
                through[lines] = lane_response(cfg, resp, lines)
            lane_resp[phys] = through[lines]
        resid = residual_skew_ui(cfg, skews[phys], clock.alpha > 0.0)
        key = (tuple((d, sk) for d, sk, _ in aggr[phys]), resid, lines, phys if per_lane else None)
        keys.append(key)
        if key not in jobs:
            # the same neighbours at the same relative skews and the same
            # residual: the statistical result is the same lane for lane
            # (the engine is deterministic), so it is computed once
            jobs[key] = (lane, lane_resp[phys], aggr[phys], resid)
    seen = dict(zip(jobs, _run_lanes(cfg, clock, list(jobs.values()))))
    stat = []
    for (lane, phys), key in zip(active, keys):
        r = seen[key]
        stat.append(r if r.lane == lane else dataclasses.replace(r, lane=lane))
        if "reverse_phase_ui" in r.extras:
            aggr[phys] = _with_next_phase(aggr[phys], r.extras["reverse_phase_ui"])
    time: list[TimeResult] = []
    if cfg.sim.engine in ("time", "both"):
        n_active = len(stat)
        jit = clock.synthesize(cfg.sim.n_symbols, np.random.default_rng([cfg.sim.seed, 0xC10C]), n_active)
        for i, (r, (_, phys)) in enumerate(zip(stat, active)):
            time.append(run_time(cfg, lane_resp[phys], r.lane, r.phase_ui - r.skew_residual_ui, r.skew_residual_ui,
                                 jit[i], clock, aggr[phys]))
    rows = {k: survey(k, cfg.package.kind) for k in ("reach_mm", "module_width_lanes", "bump_pitch_um")}
    return LinkResult(cfg, lm, stat, time, skews, targets, rows)


__all__ = ["LaneMap", "lane_map", "physical_skews_ps", "residual_skew_ui", "aggressors_of", "coupled_lines", "file_per_lane", "REVERSE_PHASES", "LinkResult",
           "run_link"]
