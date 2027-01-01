"""The verdicts the docs rest on, pinned in the suite (seventh health check,
0.18.4). Until then only examples/expected (examples-full, path-filtered and
not required to merge) held the module verdicts; in the suite only x1 was
pinned, and x5's eye -- 0.007 UI short of 0.65 -- sat inside a tolerance
that straddled the target."""

import dataclasses
import json

import pytest

from conftest import REPO
from d2d_link.config import load_config
from d2d_link.engine import run_link, run_statistical

R = dataclasses.replace

# worst-lane eye width [UI], margin and verdict on the bundled configs at the
# table's targets (32 GT/s: 1e-15, 0.65 UI); README / ROADMAP P1 #1 / example 13.
# The 16-point grid finds the same edges (regula falsi) within 2e-4 UI.
# Since 0.20.0 the configs carry a 32 GHz front-end pole (2 f_N, a model
# estimate); with the flat front end of every earlier version these were
# 0.7835 / 0.7637 / 0.7437 / 0.7766 / 0.6432 UI with the same five verdicts.
VERDICTS = {
    "standard_32g_x1": (True, 0.7534, 0.1591),
    "standard_32g_x16_module": (True, 0.7391, 0.1371),
    "standard_32g_x16_repair": (True, 0.7206, 0.1086),
    "advanced_32g_x64_spare": (True, 0.7681, 0.1817),
    "standard_32g_x5_coupled": (False, 0.5933, -0.0872),
}


@pytest.mark.parametrize("name", sorted(VERDICTS))
def test_bundled_verdicts(name):
    passes, eye, margin = VERDICTS[name]
    cfg = load_config(REPO / "configs" / f"{name}.yaml")
    res = run_link(R(cfg, sim=R(cfg.sim, stat_phase_points=16)))
    assert res.passes is passes
    assert res.eye_width_min_ui == pytest.approx(eye, abs=0.001)
    assert res.worst.margin == pytest.approx(margin, abs=0.002)
    # the tolerances above never straddle a verdict: a pinned eye within 0.001 UI of its
    # target, or a margin within 0.002 of zero, would pass on either side of the line
    # (until 0.19.3 this line compared the eye with the target again, which
    # res.passes had already done; eighth health check)
    target = res.worst.targets["eye_width_ui"][0]
    assert abs(eye - target) > 0.001 and abs(margin) > 0.002


def test_x1_front_end_flip_bandwidth():
    """A first-order receive front end flips x1 between 13.61 and 13.84 GHz
    at 1e-15 (0.17.0 rescan; cairn/receiver.md): the bundled 32 GHz pole
    (0.20.0) sits at more than twice that. Nothing computed it before."""
    x1 = load_config(REPO / "configs" / "standard_32g_x1.yaml")
    lo = run_statistical(R(x1, rx=R(x1.rx, bw_hz=13.5e9)))
    hi = run_statistical(R(x1, rx=R(x1.rx, bw_hz=14.0e9)))
    assert not lo.passes and hi.passes, (lo.eye_width_ui, hi.eye_width_ui)


def _small_report(**clocking):
    from d2d_link.clock.forwarded import ForwardedClock
    from d2d_link.report import report

    x1 = load_config(REPO / "configs" / "standard_32g_x1.yaml")
    cfg = R(x1, clocking=R(x1.clocking, **clocking), sim=R(x1.sim, stat_phase_points=16))
    return cfg, report(cfg, run_link(cfg), ForwardedClock(cfg))


def test_report_carries_the_clock_scheme_and_the_mask_criterion():
    """0.17.0's report fields reach JSON and Markdown: the clock's rate and
    scheme (QDR at rate/4) and the note that the jittered eye is compared
    with a channel-compliance mask."""
    from d2d_link.report import MASK_CRITERION, to_markdown

    _, rep = _small_report(scheme="forwarded_qdr")
    assert rep["link"]["clock_scheme"] == "QDR" and rep["link"]["forwarded_clock_ghz"] == pytest.approx(8.0)
    assert rep["mask_criterion"] == MASK_CRITERION
    md = to_markdown(rep)
    assert "forwarded clock 8 GHz QDR" in md and MASK_CRITERION in md
    _, ddr = _small_report()
    assert ddr["link"]["clock_scheme"] == "DDR" and "16 GHz DDR" in to_markdown(ddr)


def test_gui_shows_the_clock_scheme_and_the_mask_criterion():
    """The same two fields on the page: the lede's clock line and the
    verdict card's note."""
    pytest.importorskip("dash")
    from d2d_link.config.loader import config_to_dict
    from d2d_link.gui.jobs import execute
    from d2d_link.gui.sections.header import lede
    from d2d_link.gui.sections.verdict import verdict
    from d2d_link.report import MASK_CRITERION

    cfg, _ = _small_report(scheme="forwarded_qdr")
    result = execute("run", config_to_dict(cfg))
    assert "8 GHz QDR" in json.dumps(lede(cfg, result).to_plotly_json(), default=str)
    assert MASK_CRITERION in json.dumps(verdict(result).to_plotly_json(), default=str)


def test_report_flags_an_off_table_eye_width():
    """The off-table note on the eye-width row (20 GT/s: in no rate tier and
    not a UCIe data rate), beside the raw-BER row's (0.17.1-2)."""
    import warnings

    from d2d_link.clock.forwarded import ForwardedClock
    from d2d_link.config import with_data_rate
    from d2d_link.report import report, to_markdown

    x1 = load_config(REPO / "configs" / "standard_32g_x1.yaml")
    cfg = with_data_rate(R(x1, sim=R(x1.sim, stat_phase_points=16)), 20)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        rep = report(cfg, run_link(cfg), ForwardedClock(cfg))
    assert rep["targets"]["eye_width_ui"]["off_table"] and rep["targets"]["ber"]["off_table"]
    md = to_markdown(rep)
    assert "| eye_width_ui | 0.75 | spec | rx_eye_width_ui (not one of UCIe's data rates" in md


def test_gui_source_of_reads_the_entry_tag(monkeypatch):
    """The drawer's source chip for an empty target is the table entry's own
    tag (0.16.1): spec today for all three; a survey entry shows survey."""
    pytest.importorskip("dash")
    from d2d_link.gui import state
    from d2d_link.config import LinkConfig

    cfg = LinkConfig()
    assert {p: state.source_of(cfg, p) for p in ("target.ber", "target.eye_height_mv", "target.eye_width_ui")} == \
        dict.fromkeys(("target.ber", "target.eye_height_mv", "target.eye_width_ui"), "spec")

    class Survey:
        source = "survey"

    monkeypatch.setattr(state, "survey_tiered", lambda *a, **k: Survey())
    assert state.source_of(cfg, "target.eye_width_ui") == "survey"


def test_a_zero_eye_target_is_refused():
    """Eighth health check: ``target.eye_height_mv: 0`` passed the config
    and ``StatResult.margin`` then divided by it (run_link returned, and
    ``.worst``, the report and the GUI raised ZeroDivisionError)."""
    from d2d_link.config import TargetConfig

    for name in ("eye_height_mv", "eye_width_ui"):
        with pytest.raises(ValueError, match=f"target.{name} must be > 0"):
            TargetConfig(**{name: 0.0})
    assert TargetConfig(eye_height_mv=40.0, eye_width_ui=0.65).eye_width_ui == 0.65


def test_off_table_rate_warns_once_with_lane_workers():
    """Eighth health check: the lane workers resolved the targets before the
    parent did, so each forked worker warned on its own -- 28 GT/s on 3
    lanes with 3 workers printed the off-table warning 4 times. The parent
    resolves them first now."""
    import os
    import subprocess
    import sys

    from conftest import REPO

    code = ("import dataclasses\n"
            "from d2d_link.config import ClockingConfig, LaneConfig, LinkConfig, SimConfig, with_data_rate\n"
            "from d2d_link.engine import run_link\n"
            "cfg = with_data_rate(LinkConfig(lanes=LaneConfig(count=3, skew_ps=(0.0, 6.0, 3.0), deskew_step_ps=20.0),\n"
            "                                sim=SimConfig(stat_phase_points=16, workers=3)), 28)\n"
            "r = run_link(cfg)\n"
            "print(len({s.skew_residual_ui for s in r.stat}))\n")
    # the child imports this checkout's source: without PYTHONPATH it read the installed package, and with
    # another checkout installed the test passed whatever this one did (ninth health check)
    env = dict(os.environ, PYTHONPATH=os.pathsep.join(filter(None, [str(REPO / "src"), os.environ.get("PYTHONPATH")])))
    code = "import d2d_link, sys\nprint(d2d_link.__file__, file=sys.stderr)\n" + code
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=600, env=env)
    assert out.returncode == 0, out.stderr
    assert out.stderr.splitlines()[0].startswith(str(REPO / "src")), out.stderr
    assert int(out.stdout) > 1                                   # distinct lanes: the workers really ran
    assert out.stderr.count("UserWarning") == 1, out.stderr


def test_quarter_rate_clock_warns_at_rates_the_source_does_not_list():
    """Eighth health check: ``forwarded_qdr`` was accepted silently at any
    rate, while the tutorial's clock-frequency table gives a second, quarter
    rate frequency at 24 and 32 GT/s only. The two rates are read by key
    from ``ucie.forwarded_clock_by_rate`` (0.19.5, spec_sources#83; until
    then written in the engine and held to the text entry's quote), and the
    clock frequency the config derives from the scheme equals the table's
    at every rate it lists."""
    import warnings

    from d2d_link import spec
    from d2d_link.config import ClockingConfig, LinkConfig, with_data_rate
    from d2d_link.engine import statistical as st

    quote = spec.all_entries()["forwarded_clock"].quote
    assert "32 | 16, 8; 24 | 12, 6; 16 | 8; 12 | 6; 8 | 4; 4 | 2" in quote     # two frequencies at 24 / 32 only
    table = spec.forwarded_clock_table()
    assert table["half"] == {4.0: 2.0, 8.0: 4.0, 12.0: 6.0, 16.0: 8.0, 24.0: 12.0, 32.0: 16.0}
    assert table["quarter"] == {24.0: 6.0, 32.0: 8.0} and spec.quarter_rate_gtps() == (24.0, 32.0)
    qdr = R(LinkConfig(), clocking=ClockingConfig(scheme="forwarded_qdr"))
    # LinkConfig.forwarded_clock_hz is rate / 2 or rate / 4 by scheme: the table's own frequencies
    for name, base in (("half", LinkConfig()), ("quarter", qdr)):
        for rate, ghz in table[name].items():
            assert with_data_rate(base, rate).forwarded_clock_hz == pytest.approx(ghz * 1e9), (name, rate)
    # both clocks put their two wires 1 UI apart (the shared derived entry): an edge
    # every UI, which is why the model's QDR without skew is its DDR
    from d2d_link.vendor.spec_sources import reader as ss

    assert ss.ref("ucie.forwarded_clock_phase_ui#phase_2_minus_phase_1_ui", ss.load_table(spec.SURVEY_FILE)) == [1.0, 1.0]
    for rate, off in ((32, False), (24, False), (16, True), (8, True)):
        cfg = with_data_rate(qdr, rate)
        assert st.off_table_qdr(cfg) is off
        st._OFF_TABLE_WARNED.clear()
        with warnings.catch_warnings(record=True) as w:
            warnings.simplefilter("always")
            st.resolved_targets(cfg)
            st.resolved_targets(cfg)                                   # once per process
        assert sum("forwarded_qdr" in str(x.message) for x in w) == (1 if off else 0), rate
    assert not st.off_table_qdr(with_data_rate(LinkConfig(), 16))     # DDR is listed at every rate
    st._OFF_TABLE_WARNED.clear()
