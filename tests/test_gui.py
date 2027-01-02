"""Phase 8: the browser GUI holds no simulation logic (invariant #1), renders
the report's numbers verbatim, queues runs and caches them. No browser is
started: the sections are pure functions of a job result and the Dash app
is built and exercised through its ``App`` core."""

import ast
import json
from pathlib import Path

import pytest

pytest.importorskip("dash")

from d2d_link.config import load_config  # noqa: E402
from d2d_link.gui import export  # noqa: E402
from d2d_link.gui.app import create_app  # noqa: E402
from d2d_link.config.loader import config_to_dict  # noqa: E402
from d2d_link.gui.jobs import JobManager, config_hash, execute  # noqa: E402
from d2d_link.gui.state import PageState, source_of  # noqa: E402

REPO = Path(__file__).resolve().parents[1]
GUI = REPO / "src" / "d2d_link" / "gui"
ALLOWED = {"d2d_link.config", "d2d_link.config.form", "d2d_link.config.loader", "d2d_link.config.schema",
           "d2d_link.engine", "d2d_link.engine.lanes", "d2d_link.report", "d2d_link.spec", "d2d_link.clock.forwarded",
           "d2d_link.channel.coupled"}


def _imports(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    out = set()
    pkg = "d2d_link.gui" + ("." + path.parent.name if path.parent.name != "gui" else "")
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            if node.level:
                base = pkg.split(".")
                base = base[: len(base) - node.level + 1]
                out.add(".".join(base + [node.module]))
            else:
                out.add(node.module)
        elif isinstance(node, ast.Import):
            out |= {a.name for a in node.names}
    return out


def test_gui_imports_only_the_public_surface():
    """Invariant #1: the GUI edits a LinkConfig, calls run_link and renders
    results. It never reaches into the engines, the channel or the clock
    beyond the closed-form budget and the crosstalk description."""
    for py in GUI.rglob("*.py"):
        for mod in _imports(py):
            if mod.startswith("d2d_link") and not mod.startswith("d2d_link.gui"):
                assert mod in ALLOWED, f"{py.relative_to(REPO)} imports {mod}"


@pytest.fixture(scope="module")
def x1_result():
    cfg = load_config(REPO / "configs" / "standard_32g_x1.yaml")
    from d2d_link.config.loader import config_to_dict

    return execute("run", config_to_dict(cfg))


def test_run_result_is_json_and_matches_the_example(x1_result):
    json.dumps(x1_result)                     # plain data across the process boundary
    lane = x1_result["lanes"][0]
    assert x1_result["passes"] and abs(1e3 * lane["eye_height_v"] - 209.1) < 0.1          # 224.3 with a flat front end (before 0.20.0); 204.1 at 1e-27 (before 0.17.0); FAIL 0.13.0-0.13.11 against 0.75 UI;
    assert x1_result["report"]["targets"]["eye_width_ui"]["key"] == "rx_eye_width_ui@24-32"   # PASS against the 0.65 UI tier (0.14.0; a range since 0.14.5)
    assert abs(lane["eye_width_ui"] - 0.753) < 0.001            # 0.783 with a flat front end (before 0.20.0), at 1e-15, the 32 GT/s raw BER (0.17.0); 0.709 at 1e-27
    assert x1_result["report"]["targets"]["ber"]["key"] == "standard.raw_ber_target@32"
    assert x1_result["report"]["jitter_budget"][-1]["term"].startswith("total")


def test_sections_render_the_report_numbers(x1_result):
    from d2d_link.gui.sections.header import headline
    from d2d_link.gui.sections.jitter import jitter
    from d2d_link.gui.sections.lanes import lanes
    from d2d_link.gui.sections.verdict import verdict

    cfg = load_config(REPO / "configs" / "standard_32g_x1.yaml")
    text = json.dumps([headline(cfg, x1_result).to_plotly_json(), verdict(x1_result).to_plotly_json(),
                       jitter(x1_result).to_plotly_json(), lanes(x1_result).to_plotly_json()], default=str)
    for needle in ("209.1", "0.753", "365.5", "(spec)", "PASS" if x1_result["passes"] else "FAIL"):
        assert needle in text


def test_export_markdown_is_the_cli_report(x1_result):
    from d2d_link.report import to_markdown

    assert export.markdown(x1_result) == to_markdown(x1_result["report"])
    assert json.loads(export.report_json(x1_result))["link"]["verdict"] == ("PASS" if x1_result["passes"] else "FAIL")
    assert "channel.length_mm: 30.0" in export.overrides_yaml("x.yaml", {"channel.length_mm": 30.0})


def test_state_overrides_and_sources():
    st = PageState()
    st.open(REPO / "configs" / "standard_32g_x1.yaml")
    assert source_of(st.cfg, "channel.length_mm", st.file_cfg) == "yaml"
    assert source_of(st.cfg, "channel.z0_ohm", st.file_cfg) == "model"
    assert source_of(st.cfg, "target.eye_width_ui", st.file_cfg) == "spec"
    st.set("channel.length_mm", 30.0)
    assert st.overrides == {"channel.length_mm": 30.0} and st.cfg.channel.length_mm == 30.0
    assert source_of(st.cfg, "channel.length_mm", st.file_cfg) == "override"
    st.set("channel.length_mm", 25.0)             # back to the file's value: the override goes
    assert st.overrides == {}
    rows = {r["path"]: r for r in st.rows()}
    assert rows["rx.noise_rms_v"]["value"] == 3.0 and rows["rx.noise_rms_v"]["source"] == "yaml"


def test_job_manager_inline_caches_by_config(x1_result):
    cfg = load_config(REPO / "configs" / "standard_32g_x1.yaml")
    m = JobManager(workers=0)
    a = m.submit("run", cfg, label="x1", scope="1 lanes")
    assert a.status == "done" and a.result["report"]["link"]["length_mm"] == 25.0
    b = m.submit("run", cfg, label="x1 again", scope="1 lanes")
    assert b.status == "done" and b.result is a.result          # the cache, not a second run
    assert m.latest_done(config_hash(cfg)) is b
    with pytest.raises(ValueError):
        m.submit("nonsense", cfg)


def test_app_builds_and_edits_queue_runs(tmp_path):
    app = create_app(REPO / "configs", REPO / "configs" / "standard_32g_x1.yaml", workers=0)
    core = app.d2d
    result, stale = core.current_result()
    assert result is not None and not stale
    page = json.dumps(core.page().to_plotly_json(), default=str)
    assert "209.1" in page and "PASS" in page              # x1 passes the 0.65 UI tier at 32 GT/s (0.14.0)
    assert core.apply_edit("channel.length_mm", 30.0) and core.state.overrides == {"channel.length_mm": 30.0}
    assert not core.apply_edit("channel.length_mm", 30.0)          # unchanged: no new run
    assert not core.apply_edit("lanes.count", -4)                   # invalid: dropped, config intact
    assert "lanes.count" not in core.state.overrides
    core.run()
    r2, _ = core.current_result()
    assert r2["report"]["link"]["length_mm"] == 30.0
    core.open_groups = {"channel", "rx"}
    drawer_text = json.dumps(core.drawer().to_plotly_json(), default=str)
    assert "channel.length_mm" in drawer_text and "override" in drawer_text and "rx.noise_rms_v" in drawer_text
    for part in (core.left(), core.right(), core.drawer()):
        json.dumps([p.to_plotly_json() for p in (part if isinstance(part, list) else [part])], default=str)
    app.layout                                                      # the Dash layout builds


def test_every_bundled_config_opens_without_running():
    for p in sorted((REPO / "configs").glob("*.yaml")):
        app = create_app(REPO / "configs", p, workers=0, autorun=False)
        assert app.d2d.state.config_path == p
        json.dumps(app.d2d.page().to_plotly_json(), default=str)


# ----------------------------------------------------------------- G2
def _small():
    """A link the whole sensitivity sweep runs on in seconds."""
    from d2d_link.config import ChannelConfig, ClockingConfig, LinkConfig, RxConfig, SimConfig, TargetConfig

    # BER pinned at 1e-27 (0.17.0 made the 32 GT/s table target 1e-15): at 1e-15 nothing flips on this link
    return LinkConfig(channel=ChannelConfig(length_mm=2.0), clocking=ClockingConfig(), rx=RxConfig(noise_rms_v=0.02),
                      sim=SimConfig(stat_phase_points=16), target=TargetConfig(ber=1e-27))


def test_sensitivity_and_rate_sweep_jobs_inline():
    from d2d_link.report import sensitivity_knobs

    cfg = _small()
    m = JobManager(workers=0)
    s = m.submit("sensitivity", cfg, label="small", scope="1 lanes")
    assert s.status == "done", s.error
    rows = s.result["sensitivity"]["rows"]
    assert len(rows) == len(sensitivity_knobs(cfg)) + 2 and s.progress == (1 + 2 * len(sensitivity_knobs(cfg)),) * 2
    json.dumps(s.result)
    r = m.submit("rate_sweep", cfg, label="small", scope="1 lanes")
    assert r.status == "done", r.error
    assert [row["rate_gtps"] for row in r.result["rows"]] == [4.0, 8.0, 12.0, 16.0, 24.0, 32.0]
    assert r.progress == (6, 6)


def test_g2_sections_and_figures(x1_result):
    from d2d_link.gui.figures import bathtub_figure, tornado_figure
    from d2d_link.gui.sections.eyes import eyes
    from d2d_link.gui.sections.flips import flips
    from d2d_link.gui.sections.lanes import floor_plan, lanes
    from d2d_link.gui.sections.rails import inspector, rates

    fig = bathtub_figure(x1_result["lanes"], x1_result["report"]["targets"]["ber"]["value"], 0)
    assert len(fig.data) == 2            # the lane and its sampling marker
    text = json.dumps([eyes(x1_result, 0).to_plotly_json(), lanes(x1_result, 0).to_plotly_json(),
                       floor_plan(x1_result, 0).to_plotly_json(), inspector(x1_result, 0).to_plotly_json()], default=str)
    assert "fp-eye" in text and "0.753" in text and "Inspector" in text
    cfg = _small()
    m = JobManager(workers=0)
    s = m.submit("sensitivity", cfg)
    small = execute("run", __import__("d2d_link.config.loader", fromlist=["config_to_dict"]).config_to_dict(cfg))
    sec = json.dumps(flips(small, s, 9, None).to_plotly_json(), default=str)
    assert "flips this" in sec
    assert len(tornado_figure(s.result["sensitivity"]).data) == 2
    assert "Run sensitivity" in json.dumps(flips(small, None, 9, 3.0).to_plotly_json(), default=str)
    r = m.submit("rate_sweep", cfg)
    card = json.dumps(rates(small, cfg, r, m).to_plotly_json(), default=str)
    assert "rt-cell" in card and ("every rate passes" in card or "first failing rate" in card)


def test_lane_selection_and_extra_jobs():
    app = create_app(REPO / "configs", REPO / "configs" / "standard_32g_x1.yaml", workers=0, autorun=False)
    core = app.d2d
    core.state.file_cfg = _small()
    core.run()
    core.run("rate_sweep")
    assert core.job_for("rate_sweep").status == "done" and core.job_for("sensitivity") is None
    core.state.selected_lane = 0
    page = json.dumps(core.page().to_plotly_json(), default=str)
    assert "fp-sel" in page and "lane 0 in front" in page
    right = json.dumps([c.to_plotly_json() for c in core.right()], default=str)
    assert "rt-grid" in right and "Inspector" in right
    core.run("sensitivity")
    assert core.job_for("sensitivity").status == "done"
    # every rail renders with sensitivity and sweep results beside the run (the scenario list once
    # picked the latest done job of any kind and read its lanes)
    json.dumps([c.to_plotly_json() for c in core.left()], default=str)
    page = json.dumps(core.page().to_plotly_json(), default=str)
    assert "flips this" in page
    assert "sensitivity" in export.markdown(core.current_result()[0]).lower()


def _text(component) -> str:
    """Every string in a component tree (``to_plotly_json`` reprs abbreviate deep children)."""
    out = []

    def walk(node):
        if isinstance(node, str):
            out.append(node)
        elif isinstance(node, (list, tuple)):
            for n in node:
                walk(n)
        elif hasattr(node, "to_plotly_json"):
            props = node.to_plotly_json().get("props", {})
            for k, v in props.items():
                if k in ("children", "options", "title", "placeholder", "value", "id", "className"):
                    walk(v)
        elif isinstance(node, dict):
            for v in node.values():
                walk(v)
    walk(component)
    return "\n".join(str(x) for x in out)


# ----------------------------------------------------------------- G3
def test_sweep_job_disk_cache_and_sections(tmp_path):
    from d2d_link.config.loader import config_to_dict
    from d2d_link.gui.figures import sweep_figure
    from d2d_link.gui.sections.compare import compare
    from d2d_link.gui.sections.sweeps import sweeps

    cfg = _small()
    m = JobManager(workers=0, cache_dir=tmp_path)
    j = m.submit("sweep", cfg, params={"axis": "reach", "points": [1.0, 2.0, 4.0]}, label="small", scope="1 lanes")
    assert j.status == "done", j.error
    rows = j.result["rows"]
    assert [r["value"] for r in rows] == [1.0, 2.0, 4.0] and all("residual_fs" in r for r in rows)
    assert j.progress == (3, 3)
    files = sorted(p.name for p in tmp_path.iterdir())
    assert len(files) == 1 and files[0].startswith("sweep-")
    # a fresh manager on the same directory answers from disk, no run
    m2 = JobManager(workers=0, cache_dir=tmp_path)
    j2 = m2.submit("sweep", cfg, params={"axis": "reach", "points": [1.0, 2.0, 4.0]})
    assert j2.status == "done" and j2.result["rows"] == rows and j2.started == j2.finished
    small = execute("run", config_to_dict(cfg))
    assert len(sweep_figure(rows, "line length [mm]", small["report"]["targets"], log_x=False).data) == 2
    sec = _text(sweeps(small, {"reach": j}, cfg))
    assert ("last passing length" in sec or "no length passes" in sec) and "Run sweep A" in sec and "no local PLL" in sec
    cmp_sec = _text(compare(small, small, "a", "b", None))
    assert "worst-lane eye width" in cmp_sec and "cmp-row" in cmp_sec
    pending = _text(compare(small, None, "a", "b", None))
    assert "not run" in pending


def test_app_sweeps_and_compare(tmp_path):
    app = create_app(REPO / "configs", REPO / "configs" / "standard_32g_x1.yaml", workers=0, autorun=False, cache_dir=tmp_path)
    core = app.d2d
    core.state.file_cfg = _small()
    core.run()
    core.run("sweep:reach")
    assert core.sweep_jobs()["reach"].status == "done" and core.sweep_jobs()["reach"].params == {"axis": "reach"}
    core.state.compare_path = REPO / "configs" / "standard_32g_x1.yaml"
    other, job = core.compare_result()                  # queued and, inline, done at once
    assert other is not None and job.status == "done" and job.label == "standard_32g_x1"
    page = _text(core.page())
    assert "Compare with" in page and "worst-lane eye width" in page
    assert "last passing length" in page or "no length passes" in page
    left = _text(core.left())
    assert "compare" in left and "standard_32g_x16_repair" in left
    assert any(p.name.startswith("run-") for p in tmp_path.iterdir())


# ----------------------------------------------------------------- phase 10
def _inputs(trig=None, value=1):
    """A ``ctx.inputs_list`` shaped list (13 Input positions) with ``trig`` set to ``value``."""
    lst = [[] for _ in range(13)]
    if isinstance(trig, dict):
        pos = {"scenario": 1, "headline": 2, "field": 3, "group": 4, "cancel": 5, "lane-cell": 9, "lane-row": 10,
               "action": 11, "compare": 12}[trig["type"]]
        lst[pos] = [{"id": trig, "property": "n_clicks", "value": value}]
    return lst


def test_ticks_without_change_render_nothing():
    """Phase 10: the page was rebuilt every second (figures and all, 70 ms and
    55 KB per client per tick). A tick that changes none of the render keys
    returns no_update on every output; an edit or a click renders."""
    from dash import no_update

    app = create_app(REPO / "configs", REPO / "configs" / "standard_32g_x1.yaml", workers=0)
    core = app.d2d
    first = core.handle(None, _inputs(), force=True)
    assert all(o is not no_update for o in first)
    again = core.handle("tick", _inputs())
    assert all(o is no_update for o in again)
    trig = {"type": "lane-cell", "lane": 0}
    page, left, right, drawer, label = core.handle(trig, _inputs(trig))
    assert core.state.selected_lane == 0 and page is not no_update and right is not no_update
    assert core.handle("tick", _inputs()) == (no_update,) * 5
    # a re-created component (n_clicks 0) is not a click
    core.handle(trig, _inputs(trig, value=0))
    assert core.state.selected_lane == 0
    # an edit re-renders the drawer and the label too
    trig = {"type": "field", "path": "channel.length_mm"}
    page, left, right, drawer, label = core.handle(trig, _inputs(trig, value=30.0))
    assert drawer is not no_update and "1 override" in label and core.state.overrides == {"channel.length_mm": 30.0}
    assert core.handle("btn-discard", _inputs())[4].endswith("standard_32g_x1.yaml") and not core.state.overrides


def test_a_failed_run_is_said_on_the_page():
    """The run of the current config failing used to leave the previous
    result on screen with the error buried in the Queue card."""
    from d2d_link.config import ChannelConfig, LinkConfig

    app = create_app(REPO / "configs", REPO / "configs" / "standard_32g_x1.yaml", workers=0, autorun=False)
    core = app.d2d
    core.state.file_cfg = LinkConfig(channel=ChannelConfig(kind="touchstone", file="/nonexistent/line.s4p"))
    core.run()
    job = core.current_failure()
    assert job is not None and job.status == "failed" and job.error
    result, stale = core.current_result()
    assert result is None and not stale
    page = _text(core.page())
    assert "run failed" in page and job.error.split(":")[0] in page and "Pick a scenario" not in page
    assert "run failed" in _text(core.right())
    # a good run afterwards clears it
    core.state.file_cfg = _small()
    core.run()
    assert core.current_failure() is None and "run failed" not in _text(core.page())


def test_rejected_edits_say_why():
    app = create_app(REPO / "configs", REPO / "configs" / "standard_32g_x1.yaml", workers=0, autorun=False)
    core = app.d2d
    assert not core.apply_edit("lanes.count", 4.5) and "whole number" in core.edit_error
    assert "lanes.count" not in core.state.overrides
    assert not core.apply_edit("channel.length_mm", "abc") and "length" in core.edit_error.lower()
    assert not core.apply_edit("lanes.count", -4) and "lanes.count" in core.edit_error
    assert "rejected" in _text(core.drawer()) and "rejected" in _text(core.right())
    assert core.apply_edit("channel.length_mm", 30.0) and core.edit_error is None
    # an invalid value on an already overridden field keeps the earlier override
    assert not core.apply_edit("channel.length_mm", -1.0) and core.state.overrides["channel.length_mm"] == 30.0


def test_scenario_list_matches_the_files_own_run():
    """A run with overrides carries the scenario's label; the list used to
    show it as the file's result (and never showed a run whose label had a
    '+1' suffix). Matching is by config hash now."""
    app = create_app(REPO / "configs", REPO / "configs" / "standard_32g_x1.yaml", workers=0)
    core = app.d2d
    assert "209.1 mV" in _text(core.left())
    core.apply_edit("channel.length_mm", 30.0)
    core.run()
    r30, _ = core.current_result()
    assert r30["report"]["link"]["length_mm"] == 30.0
    left = _text(core.left())
    assert "209.1 mV" in left and f"{1e3 * r30['lanes'][0]['eye_height_v']:.1f} mV" not in left
    assert set(core.scenario_hashes()) == {str(p) for p in sorted((REPO / "configs").glob("*.yaml"))}


def test_exports_go_through_pattern_ids():
    app = create_app(REPO / "configs", REPO / "configs" / "standard_32g_x1.yaml", workers=0)
    core = app.d2d
    result, _ = core.current_result()
    content, name = core.download("md")
    assert name == "standard_32g_x1.budget.md" and content == export.markdown(result)
    assert core.download("json")[1].endswith(".budget.json") and core.download("yaml")[1].endswith(".overrides.yaml")
    assert "export" in _text(core.right()) and "btn-export-md" not in _text(core.right())
    core.state.file_cfg = _small()                       # no result for this config yet: the page shows the
    shown, stale = core.current_result()                 # last one dimmed, and that is what an export carries
    assert shown is result and stale
    assert core.download("md")[0] == content and core.download("yaml") is not None
    core.shown = None
    assert core.download("md") is None


def test_disk_cache_is_keyed_by_version(tmp_path):
    """0.12.0 moved every eye; a cache written by 0.11 would have served the
    old numbers. The file carries the package version and is ignored when
    it differs (a pre-key file too)."""
    import d2d_link
    from d2d_link.gui.jobs import JobManager as JM

    cfg = _small()
    j = JM(workers=0, cache_dir=tmp_path).submit("run", cfg)
    f = next(tmp_path.glob("run-*.json"))
    data = json.loads(f.read_text())
    assert data["version"] == d2d_link.__version__ and data["result"]["kind"] == "run"
    same = JM(workers=0, cache_dir=tmp_path).submit("run", cfg)
    assert same.started == same.finished and same.result == j.result            # served from disk
    f.write_text(json.dumps({"version": "0.0.0", "result": dict(data["result"], elapsed_s=-1.0)}))
    other = JM(workers=0, cache_dir=tmp_path).submit("run", cfg)
    assert other.result["elapsed_s"] >= 0.0 and other.started != other.finished   # re-run, not the foreign file
    f.write_text(json.dumps(dict(data["result"], elapsed_s=-1.0)))               # a file from before the key
    assert JM(workers=0, cache_dir=tmp_path).submit("run", cfg).result["elapsed_s"] >= 0.0


def test_process_pool_runs_and_takes_queued_jobs_back():
    """workers > 0 was never under test: a run through the pool, progress
    through the manager dict, a queued job cancelled, a running one not."""
    import time

    cfg = _small()
    m = JobManager(workers=1)
    try:
        a = m.submit("run", cfg, label="a", scope="1 lanes")
        b = m.submit("sensitivity", cfg, label="b", scope="1 lanes")
        c = m.submit("rate_sweep", cfg, label="c", scope="1 lanes")
        assert a.status == "queued" and m.cancellable(c) and m.cancel(c.id) and c.status == "cancelled"
        deadline = time.time() + 120
        while a.status not in ("done", "failed") and time.time() < deadline:
            m.poll()
            time.sleep(0.2)
        assert a.status == "done", a.error
        assert a.result["report"]["link"]["length_mm"] == 2.0 and a.elapsed_s is not None
        assert a.result["passes"] == execute("run", config_to_dict(cfg))["passes"]          # the pool ran what inline runs
        jobs = m.poll()                    # b may already be done (CI's runner finished it inside a's loop)
        while b.status not in ("done", "failed") and time.time() < deadline:
            jobs = m.poll()
            if b.status == "running":
                assert not m.cancellable(b) and not m.cancel(b.id)
            time.sleep(0.2)
        assert b.status == "done", b.error
        assert b.progress is not None and b.progress[0] == b.progress[1] > 1
        assert [j.id for j in jobs] == [a.id, b.id, c.id]
    finally:
        m.shutdown()


def test_main_parses_binds_and_shuts_down(monkeypatch, capsys):
    from dash import Dash

    from d2d_link.gui.app import main

    seen = {}
    monkeypatch.setattr(Dash, "run", lambda self, **kw: seen.update(kw))
    shut = []
    monkeypatch.setattr(JobManager, "shutdown", lambda self: shut.append(self))
    rc = main([str(REPO / "configs" / "standard_32g_x1.yaml"), "--no-autorun", "--workers", "0", "--no-cache",
               "--port", "8123", "--host", "0.0.0.0"])
    assert rc == 0 and seen["port"] == 8123 and seen["host"] == "0.0.0.0"
    assert "http://0.0.0.0:8123" in capsys.readouterr().out
    assert shut                                         # the worker pool went down with the server
    with pytest.raises(SystemExit):
        main(["--also", "bogus"])


def test_rate_edit_keeps_the_grid_top():
    app = create_app(REPO / "configs", REPO / "configs" / "standard_32g_x1.yaml", workers=0, autorun=False)
    core = app.d2d
    assert core.apply_edit("data_rate_gtps", 8.0)
    assert core.state.overrides == {"data_rate_gtps": 8.0, "sim.osr": 128}
    assert core.apply_edit("data_rate_gtps", 32.0) and core.state.overrides == {}      # back to the file: both go



# ----------------------------------------------------------------- phase 14
def test_dead_worker_does_not_strand_a_job():
    """A worker killed while the tab is hidden (no poll yet): the next submit
    met a broken pool, raised, and left its job queued with no future for
    good; dedup then returned that ghost for the same config forever. Now
    the submit revives the pool once and runs."""
    import os
    import signal
    import time

    m = JobManager(workers=1)
    try:
        a = m.submit("sensitivity", _small(), label="a")
        deadline = time.time() + 60
        while a.status != "running" and time.time() < deadline:
            m.poll()
            time.sleep(0.05)
        for pid in list(m._pool._processes):
            os.kill(pid, signal.SIGKILL)
        time.sleep(0.5)
        from d2d_link.config import ChannelConfig, LinkConfig, RxConfig, SimConfig
        c = m.submit("run", LinkConfig(channel=ChannelConfig(length_mm=4.0), rx=RxConfig(noise_rms_v=0.02),
                                       sim=SimConfig(stat_phase_points=16)), label="c")
        assert c.future is not None
        while c.status not in ("done", "failed") and time.time() < deadline:
            m.poll()
            time.sleep(0.1)
        assert c.status == "done", c.error
        assert a.status == "failed" and "worker process died" in a.error
        assert m.pool_restarts == 1                     # once for the dead pool, not once per job in it
    finally:
        m.shutdown()


def test_broken_scenario_files_are_said_not_raised(tmp_path):
    import shutil

    shutil.copy(REPO / "configs" / "standard_32g_x1.yaml", tmp_path / "good.yaml")
    (tmp_path / "broken.yaml").write_text(
        (REPO / "configs" / "standard_32g_x1.yaml").read_text(encoding="utf-8").replace("length_mm: 25.0", "length_mm: -3.0"),
        encoding="utf-8")
    app = create_app(tmp_path, tmp_path / "good.yaml", workers=0, autorun=False)
    core = app.d2d
    trig = {"type": "compare", "name": "with"}
    lst = _inputs()
    lst[12] = [{"id": trig, "property": "value", "value": str(tmp_path / "broken.yaml")}]
    core.handle(trig, lst)
    assert core.state.compare_path is None and "broken.yaml does not load" in core.edit_error
    core.handle("tick", _inputs())                      # later renders do not raise
    trig = {"type": "scenario", "path": str(tmp_path / "broken.yaml")}
    core.handle(trig, _inputs(trig))
    assert core.state.config_path == tmp_path / "good.yaml" and "does not load" in core.edit_error


def test_rate_edit_is_validated_first_and_history_free():
    app = create_app(REPO / "configs", REPO / "configs" / "standard_32g_x1.yaml", workers=0, autorun=False)
    core = app.d2d
    assert not core.apply_edit("data_rate_gtps", -8.0)
    assert core.state.overrides == {}                   # no stray sim.osr left by a rejected rate
    for r in (12.0, 24.0):
        core.apply_edit("data_rate_gtps", r)
    from d2d_link.config import with_data_rate
    direct = with_data_rate(core.state.file_cfg, 24.0).sim.osr
    assert core.state.overrides == {"data_rate_gtps": 24.0, "sim.osr": direct}


def test_this_page_follows_the_running_job():
    app = create_app(REPO / "configs", REPO / "configs" / "standard_32g_x1.yaml", workers=0, autorun=False)
    core = app.d2d
    core.state.file_cfg = _small()
    core.run()
    assert core.state.job_id is not None and core.manager.get(core.state.job_id).kind == "run"


def test_no_live_lane_says_why():
    from d2d_link.config import LaneConfig, LinkConfig
    from d2d_link.engine import run_link

    res = run_link(LinkConfig(lanes=LaneConfig(count=1, failed=(0,), repair="none")))
    with pytest.raises(ValueError, match="no live lane"):
        res.worst


def test_receiver_line_says_which_front_end_the_verdict_rests_on():
    """The results page's Receiver line reads the report's words: the
    bundled 32 GHz is an estimate, another bandwidth the config's own claim,
    none the flat idealisation (tenth health check: a line that called every
    receiver flat passed the suite)."""
    import dataclasses

    from d2d_link.gui.app import _receiver_text
    from d2d_link.report import build

    x1 = load_config(REPO / "configs" / "standard_32g_x1.yaml")
    small = dataclasses.replace(x1, sim=dataclasses.replace(x1.sim, stat_phase_points=16))
    for bw, text in ((32e9, "Front end 32 GHz first-order (a model estimate, not a specification value);"),
                     (24e9, "Front end 24 GHz first-order;"), (None, "Front end flat (an idealisation: no front-end pole);")):
        line = _receiver_text(build(dataclasses.replace(small, rx=dataclasses.replace(small.rx, bw_hz=bw))))
        assert line.startswith(text), (bw, line)


def test_every_gui_asset_ships_in_the_wheel():
    """keys.js (phase 10) was missing from package-data: a non-editable install
    lost keyboard activation."""
    import re

    text = (REPO / "pyproject.toml").read_text(encoding="utf-8")
    globs = re.search(r'^d2d_link = \[(.*)\]', text, re.M).group(1)
    for f in (GUI / "assets").iterdir():
        assert f'"gui/assets/*{f.suffix}"' in globs, f.name
