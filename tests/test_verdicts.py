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
VERDICTS = {
    "standard_32g_x1": (True, 0.7835, 0.2053),
    "standard_32g_x16_module": (True, 0.7637, 0.1749),
    "standard_32g_x16_repair": (True, 0.7437, 0.1442),
    "advanced_32g_x64_spare": (True, 0.7766, 0.1948),
    "standard_32g_x5_coupled": (False, 0.6432, -0.0105),
}


@pytest.mark.parametrize("name", sorted(VERDICTS))
def test_bundled_verdicts(name):
    passes, eye, margin = VERDICTS[name]
    cfg = load_config(REPO / "configs" / f"{name}.yaml")
    res = run_link(R(cfg, sim=R(cfg.sim, stat_phase_points=16)))
    assert res.passes is passes
    assert res.eye_width_min_ui == pytest.approx(eye, abs=0.001)
    assert res.worst.margin == pytest.approx(margin, abs=0.002)
    target = res.worst.targets["eye_width_ui"][0]
    assert (res.eye_width_min_ui >= target) is passes                  # the tolerance never straddles the target


def test_x1_front_end_flip_bandwidth():
    """ROADMAP P2 #2: a first-order receive front end flips x1 between 13.61
    and 13.84 GHz at 1e-15 (0.17.0 rescan); nothing computed it before."""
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
