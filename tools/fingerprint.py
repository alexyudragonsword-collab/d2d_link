"""Numerical fingerprint of the engines: prove a change did not move a number (invariant #6).

Tests assert thresholds and relations; a result that moves a little and still
satisfies them passes. A refactor therefore has to be checked bit for bit
(Halo_Serdes ``tools/fingerprint.py`` method). This records every bundled
config through the clock budget, the statistical engine and the time engine
(at a small size), plus a set of synthetic links for the paths no config
reaches: white PLL, rho < 1, a tree with delay and bandwidth, no tracker,
infinite tracker, a CTLE, a DDR duty-cycle error, spare-lane repair, the
quarter-rate clock (receiver-side offsets, phase-generator jitter, Tx-side
errors) and a free-running NEXT phase.

Scalars are stored by ``repr`` and arrays by SHA-256, so the comparison is
exact. Bit-exact means the same machine and library versions: record both
sides in one environment.

    python tools/fingerprint.py record before.json     # on the base commit
    python tools/fingerprint.py record after.json      # on the change
    python tools/fingerprint.py compare before.json after.json

``compare`` prints every differing value and exits 1 if there is one. A change
meant to move numbers (a fix) should move only the ones it explains; list
them in the PR. Both commands also list the entries that raised instead of
recording values: two sides failing the same way compare equal. So does a case
left out for a missing optional backend. ``record --fail-on-skip`` (CI, and
any recording meant as proof) exits 1 on either: with every PLL-profile link
raising on both sides a recording held 206 values instead of 4830 and the
comparison read "bit-identical" (tenth health check; the way in is a
dependency upgrade, ``pyproject`` pins lower bounds only).
"""

from __future__ import annotations

import argparse
import dataclasses
import hashlib
import json
import sys
import time
import warnings
from pathlib import Path

import numpy as np

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "src"))


def digest(a) -> str:
    return hashlib.sha256(np.ascontiguousarray(np.asarray(a, dtype=np.float64))).hexdigest()[:16]


def stat_values(r) -> dict:
    out = {k: repr(float(getattr(r, k))) for k in
           ("log10_ber", "ber", "phase_ui", "eye_height_v", "eye_width_ui", "sigma_jitter_s", "main_cursor_v")}
    out["bathtub"] = digest(r.bathtub_ber)
    out["cursors"] = digest(r.cursors_v)
    out["cursors.n"] = int(r.cursors_v.size)
    for k in ("common_leak_s", "data_path_s", "clock_path_s", "tree_s"):
        out["jitter." + k] = repr(float(getattr(r.jitter, k)))
    for k, v in sorted(r.extras.items()):
        if isinstance(v, (bool, int, float, str)):
            out["x." + k] = repr(v)
    # the verdict and what it was judged against (0.18.2, seventh health check:
    # a target or the pass rule could change with every value above bit-identical)
    out["passes"] = repr(bool(r.passes))
    out["margin"] = repr(float(r.margin))
    out["target_ber"] = repr(float(r.target_ber))
    for k, (v, src) in sorted(r.targets.items()):
        out["target." + k] = repr((float(v), src))
    return out


def link_values(cfg, res) -> dict:
    """The link's verdict and which table entry answered each target (tier key)."""
    from d2d_link.engine.statistical import target_keys

    # res.worst raises when no lane is live; it is never None (a branch here said otherwise until 0.19.3)
    return {"passes": repr(bool(res.passes)), "worst_lane": repr(res.worst.lane), "margin": repr(float(res.worst.margin)),
            "target_keys": repr(sorted(target_keys(cfg).items()))}


def time_values(t) -> dict:
    return {"ber": repr(t.ber), "n_errors": repr(t.n_errors), "n_symbols": repr(t.n_symbols),
            "bursts": repr(getattr(t, "error_bursts", None)),
            "eye_sampled": repr(float(t.eye_height_sampled_v)), "jitter_rms_s": repr(float(t.jitter_rms_s)),
            "samples": digest(t.samples), "traces": digest(t.eye_traces)}


def _guarded(fn):
    try:
        return fn()
    except Exception as exc:  # noqa: BLE001
        return {"error": f"{type(exc).__name__}: {exc}"}


def _small(cfg, n_symbols: int = 20_000):
    # a coarse bathtub is enough to pin every code path; the full one is minutes on a x64 module
    # workers=0: the module lanes in parallel (0.18.6). The results are bit for bit
    # the sequential ones, so CI's fingerprint job -- base recorded sequentially
    # by an older tool, head in parallel -- checks that claim on every push
    return dataclasses.replace(cfg, sim=dataclasses.replace(cfg.sim, n_symbols=n_symbols, engine="both",
                                                            stat_phase_points=16, workers=0))


def record_configs() -> dict:
    from d2d_link.config import load_config
    from d2d_link.engine import run_link

    out = {}
    for p in sorted((REPO / "configs").glob("*.yaml")):
        cfg = _small(load_config(p))
        if cfg.lanes.count > 4:
            # the time engine on every lane of a wide module is minutes; the
            # statistical side still covers every lane
            cfg = dataclasses.replace(cfg, sim=dataclasses.replace(cfg.sim, engine="statistical"))

        def one(cfg=cfg):
            res = run_link(cfg)
            d = {"lanes": repr(res.lanes.logical_to_physical), "active": res.lanes.active_width,
                 "skew": digest(res.skew_ps), "link": link_values(cfg, res)}
            for r in res.stat:
                d[f"stat/{r.lane}"] = stat_values(r)
            for t in res.time:
                d[f"time/{t.lane}"] = time_values(t)
            return d
        out[p.stem] = _guarded(one)
        print(f"  config {p.stem}", file=sys.stderr, flush=True)
    return out


# cases left out of this recording because an optional backend is missing. Without scikit-rf the Touchstone
# case returned None and nothing said so: 4187 values instead of 4319, "bit-identical" on both sides
# (spec_sources' acceptance of our re-pin, 2027-01-01)
SKIPPED: list[str] = []


def _touchstone_case(sim):
    """A 3-lane single-ended file (written to a temporary directory) whose
    lanes differ in loss and couple at -20 dB, read lane by lane by a
    3-lane module; None without scikit-rf."""

    try:
        import skrf
    except ImportError:
        return None
    from d2d_link.channel.model import ChannelModel
    from d2d_link.config import ChannelConfig, LaneConfig, LinkConfig

    base = LinkConfig(channel=ChannelConfig(length_mm=20.0), sim=sim)
    ana = ChannelModel.from_config(base)
    f, h = ana.f[1:], ana.H[1:]
    kx = 0.1 * np.sqrt(2.0) * (1j * f / base.f_nyquist) / (1.0 + 1j * f / base.f_nyquist)
    n = 3
    sp = np.zeros((f.size, 2 * n, 2 * n), dtype=complex)
    for i, loss in enumerate((1.0, 0.95, 0.9)):
        sp[:, n + i, i] = sp[:, i, n + i] = loss * h
        for j in range(n):
            if abs(i - j) == 1:
                sp[:, n + i, j] = sp[:, j, n + i] = kx * h
    path = _tmp() / "three"
    skrf.Network(f=f, s=sp, z0=50.0, f_unit="Hz").write_touchstone(str(path), form="ri")
    return LinkConfig(channel=ChannelConfig(kind="touchstone", file=str(path) + ".s6p", touchstone_mode="single_ended",
                                            xtalk="touchstone", coupled_length_mm=20.0),
                      lanes=LaneConfig(count=3), sim=dataclasses.replace(sim, engine="statistical"))


def _tmp() -> Path:
    """A scratch directory removed when the process exits (each recording
    left two behind until the tenth health check)."""
    import atexit
    import shutil
    import tempfile

    d = tempfile.mkdtemp(prefix="d2d_fp_")
    atexit.register(shutil.rmtree, d, True)
    return Path(d)


def _spur_profile() -> str:
    """A clean 10 GHz clock with one -20 dBc spur at 3 MHz, written to a
    temporary directory: no bundled Tx profile has a spur large enough to
    reach a digit the fingerprint records."""

    from d2d_link.clock.profile import ClockProfile

    f = np.logspace(2, 9.6, 40)
    path = _tmp() / "spur.yaml"
    return str(ClockProfile(10e9, f, np.full(f.size, -150.0), spurs=((3e6, -20.0),), source="fingerprint").save(path))


def record_synthetic() -> dict:
    from d2d_link.clock.forwarded import ForwardedClock
    from d2d_link.config import (ChannelConfig, ClockingConfig, CtleConfig, LaneConfig, LinkConfig,
                                 RxConfig, SimConfig)
    from d2d_link.engine import run_link

    prof = "data/clock_profiles/bench_markulic16_sspll_40m_10p24g.yaml"
    sim = SimConfig(n_symbols=20_000, engine="both", stat_phase_points=32)
    cases = {
        "white_pll": LinkConfig(clocking=ClockingConfig(pll_rj_s=300e-15, data_path_rj_s=150e-15,
                                                        clock_path_rj_s=150e-15), sim=sim),
        "rho_0.7_tree": LinkConfig(clocking=ClockingConfig(pll_profile=prof, correlation=0.7, tree_delay_ps=60.0,
                                                           tree_bw_hz=8e9, tree_rj_s=80e-15), sim=sim),
        "no_tracker_dcd": LinkConfig(clocking=ClockingConfig(pll_profile=prof, data_path_rj_s=1e-12,
                                                             clock_path_rj_s=1e-12, dcd_ui=0.05), sim=sim),
        "inf_tracker_ctle": LinkConfig(channel=ChannelConfig(length_mm=40.0),
                                       clocking=ClockingConfig(pll_profile=prof, data_path_rj_s=1e-12,
                                                               track_bw_hz=float("inf")),
                                       rx=RxConfig(ctle=CtleConfig(enable=True, peak_db=4.0), noise_rms_v=0.02),
                                       sim=sim),
        "spare_repair_x4": LinkConfig(lanes=LaneConfig(count=4, spare_count=2, failed=(1,), repair="spare",
                                                       skew_ps=(1.0, 2.0, -3.0, 4.0, 0.5, -1.5),
                                                       deskew_step_ps=1.0),
                                      clocking=ClockingConfig(pll_profile=prof, data_path_rj_s=300e-15),
                                      sim=dataclasses.replace(sim, engine="statistical")),
    }
    # 0.15.3: the paths 0.14.4-0.15.1 added, which no bundled config takes (sixth health check)
    cases["qdr_dcd_skew"] = LinkConfig(clocking=ClockingConfig(scheme="forwarded_qdr", pll_profile=prof, data_path_rj_s=200e-15,
                                                               clock_path_rj_s=200e-15, tree_delay_ps=30.0, tree_bw_hz=20e9,
                                                               dcd_ui=0.03, qdr_quadrature_ui=0.04), sim=sim)
    cases["qdr_tx_dcd"] = LinkConfig(clocking=ClockingConfig(scheme="forwarded_qdr", pll_profile=prof, data_path_rj_s=200e-15,
                                                             tree_delay_ps=30.0, tree_bw_hz=20e9, track_bw_hz=5e6,
                                                             dcd_ui=0.01, tx_dcd_ui=0.04, tx_qdr_quadrature_ui=0.02), sim=sim)
    cases["qdr_phase_rj"] = LinkConfig(clocking=ClockingConfig(scheme="forwarded_qdr", pll_profile=prof, data_path_rj_s=200e-15,
                                                               qdr_phase_rj_s=150e-15, track_bw_hz=5e6), sim=sim)
    cases["next_free_phase"] = LinkConfig(channel=ChannelConfig(xtalk="fext", xtalk_next="fixed", next_db=-16.0),
                                          lanes=LaneConfig(count=3, reverse_adjacent=(0,)),
                                          clocking=ClockingConfig(pll_profile=prof, data_path_rj_s=300e-15),
                                          sim=dataclasses.replace(sim, engine="statistical"))
    # 0.19.7: the block-wise synthesis beyond its first block. Every time case above is 20,000 symbols in one
    # 2^18-edge block with no wander, no spur and no local PLL, so 0.19.6's second commit (the order of the
    # tracker's warm-up) changed time-domain results and moved no value here (ninth health check). These run
    # four full blocks and a short one: wander through a tracker; a tracker that needs two blocks to settle,
    # delayed, on a phase interpolator; a spur through a tree with rho < 1 and a local PLL of its own spurs
    seams = dataclasses.replace(sim, jitter_block=1 << 12)
    local = "data/clock_profiles/bench_wu19_spll_frac_52m_6p253g.yaml"
    cases["seam_wander_tracker"] = LinkConfig(clocking=ClockingConfig(pll_profile=prof, data_path_rj_s=200e-15,
                                                                      data_path_wander_s=2e-12, wander_corner_hz=2e7,
                                                                      track_bw_hz=5e7), sim=seams)
    cases["seam_slow_tracker_pi"] = LinkConfig(clocking=ClockingConfig(pll_profile=prof, data_path_rj_s=200e-15,
                                                                       data_path_wander_s=2e-12, wander_corner_hz=5e6,
                                                                       track_bw_hz=2.2e7, track_delay_ui=3,
                                                                       pi_step_ui=1.0 / 64.0), sim=seams)
    cases["seam_spur_local_pll"] = LinkConfig(clocking=ClockingConfig(pll_profile=_spur_profile(), local_pll_profile=local,
                                                                      local_pll_fn_hz=2e6, correlation=0.9,
                                                                      tree_delay_ps=800.0, track_bw_hz=5e7), sim=seams)
    # 0.20.1: the receiver front end away from the one point the bundled configs hold it at (32 GHz, noise at
    # the sampler, no CTLE). No case above sets rx.bw_hz, so a change to the pole behind a CTLE, on the near-end
    # or a file's crosstalk, or to the input-referred noise the time engine filters moved no value (tenth health
    # check: one combined change of all of these recorded 4484 values bit-identical)
    cases["front_end_ctle"] = LinkConfig(channel=ChannelConfig(length_mm=35.0),
                                         clocking=ClockingConfig(pll_profile=prof, data_path_rj_s=300e-15),
                                         rx=RxConfig(bw_hz=24e9, ctle=CtleConfig(enable=True, peak_db=4.0), noise_rms_v=0.02),
                                         sim=sim)
    cases["front_end_input_noise"] = LinkConfig(clocking=ClockingConfig(pll_profile=prof, data_path_rj_s=300e-15),
                                                rx=RxConfig(bw_hz=20e9, noise_at="input", noise_rms_v=0.02,
                                                            ctle=CtleConfig(enable=True, peak_db=2.0)), sim=sim)
    cases["front_end_next"] = LinkConfig(channel=ChannelConfig(xtalk="fext", xtalk_next="fixed", next_db=-16.0),
                                         lanes=LaneConfig(count=2, reverse_adjacent=(0,), reverse_phase_ui=0.3),
                                         clocking=ClockingConfig(pll_profile=prof, data_path_rj_s=300e-15),
                                         rx=RxConfig(bw_hz=24e9, noise_rms_v=0.02), sim=sim)
    ts = _touchstone_case(sim)
    if ts is not None:
        cases["touchstone_per_lane"] = ts
        cases["front_end_touchstone"] = dataclasses.replace(ts, rx=RxConfig(bw_hz=24e9))
    else:
        SKIPPED.append("synthetic / touchstone_per_lane (scikit-rf is not installed)")
        SKIPPED.append("synthetic / front_end_touchstone (scikit-rf is not installed)")
    out = {}
    for name, cfg in cases.items():
        def one(cfg=cfg):
            res = run_link(cfg)
            d = {"lanes": repr(res.lanes.logical_to_physical), "budget": repr(ForwardedClock(cfg).residual_sigma_s()),
                 "link": link_values(cfg, res)}
            for r in res.stat:
                d[f"stat/{r.lane}"] = stat_values(r)
            for t in res.time:
                d[f"time/{t.lane}"] = time_values(t)
            return d
        out[name] = _guarded(one)
    rng = np.random.default_rng(3)
    out["synth/rho_0.7_tree"] = _guarded(lambda: digest(ForwardedClock(cases["rho_0.7_tree"]).synthesize(1 << 14, rng, 2)))
    for name in ("seam_wander_tracker", "seam_slow_tracker_pi", "seam_spur_local_pll"):
        # three full blocks and a short one, two lanes; a generator of its own, so the value above stays put
        out[f"synth/{name}"] = _guarded(lambda name=name: digest(ForwardedClock(cases[name]).synthesize(
            3 * 4096 + 1000, np.random.default_rng(4), 2)))
    print("  synthetic links", file=sys.stderr, flush=True)
    return out


def compare(a: dict, b: dict) -> tuple[int, list[str]]:
    """(leaf values compared, the differing ones as 'path: old -> new')."""
    diffs, n = [], 0

    def walk(path, x, y):
        nonlocal n
        if isinstance(x, dict) or isinstance(y, dict):
            x = x if isinstance(x, dict) else {}
            y = y if isinstance(y, dict) else {}
            for k in sorted(set(x) | set(y)):
                walk(path + [k], x.get(k), y.get(k))
        else:
            n += 1
            if x != y:
                diffs.append(" / ".join(path) + f": {x!r} -> {y!r}")

    walk([], a, b)
    return n, diffs


def raised(fp: dict) -> list[str]:
    out = []

    def walk(path, x):
        if isinstance(x, dict):
            for k in sorted(x):
                if k == "error":
                    out.append(" / ".join(path) + f": {x[k]}")
                else:
                    walk(path + [k], x[k])

    walk([], fp)
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    rec = sub.add_parser("record", help="run the engines and write the fingerprint")
    rec.add_argument("out", type=Path)
    rec.add_argument("--no-synthetic", action="store_true", help="bundled configs only")
    rec.add_argument("--fail-on-skip", action="store_true",
                     help="exit 1 when the recording is smaller than it should be: a case left out for a missing "
                          "optional backend (CI installs them all), or an entry that raised")
    cmp_ = sub.add_parser("compare", help="diff two fingerprints; exit 1 on any difference")
    cmp_.add_argument("a", type=Path)
    cmp_.add_argument("b", type=Path)
    args = ap.parse_args(argv)

    if args.cmd == "record":
        warnings.filterwarnings("ignore")
        t0 = time.time()
        fp = {"configs": record_configs()}
        if not args.no_synthetic:
            fp["synthetic"] = record_synthetic()
        args.out.write_text(json.dumps(fp, indent=1, sort_keys=True))
        n, _ = compare(fp, fp)
        print(f"recorded {n} values to {args.out} in {time.time() - t0:.0f} s")
        bad = raised(fp)
        for line in bad:
            print(f"  raised: {line} -- this recording holds an error where the case's values should be")
        for line in SKIPPED:
            print(f"  skipped: {line} -- this recording holds fewer values than one made where it is installed")
        if args.fail_on_skip and (bad or SKIPPED):
            print(f"error: {len(bad)} entries raised and {len(SKIPPED)} cases were skipped: two such recordings compare "
                  "equal and prove nothing")
            return 1
        return 0

    a = json.loads(args.a.read_text())
    b = json.loads(args.b.read_text())
    n, diffs = compare(a, b)
    for d in diffs:
        print(d)
    bad = raised(b)
    for line in bad:
        print(f"  raised: {line}")
    if bad:
        print(f"{len(bad)} entries raised (compare equal when both sides fail the same way)")
    if diffs:
        print(f"{len(diffs)} of {n} values differ")
        return 1
    print(f"{n} values bit-identical")
    return 0


if __name__ == "__main__":
    sys.exit(main())
