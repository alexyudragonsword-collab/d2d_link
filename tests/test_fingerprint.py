"""Invariant #6: the fingerprint tool catches a moved value; engines are deterministic."""

import importlib.util
import json
from pathlib import Path

import numpy as np
import pytest

from conftest import PROFILE
from d2d_link.config import ClockingConfig, LinkConfig, SimConfig
from d2d_link.engine import run_statistical, run_time

REPO = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def fp():
    spec = importlib.util.spec_from_file_location("fingerprint", REPO / "tools" / "fingerprint.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_compare_finds_every_kind_of_difference(fp):
    a = {"configs": {"c": {"stat/0": {"ber": "0.1", "bathtub": "abc"}}}, "synthetic": {"x": "1"}}
    assert fp.compare(a, json.loads(json.dumps(a))) == (3, [])
    b = {"configs": {"c": {"stat/0": {"ber": "0.1", "bathtub": "abd", "new": "1"}}}, "synthetic": {"x": "2"}}
    n, diffs = fp.compare(a, b)
    assert n == 4 and len(diffs) == 3 and diffs[0].startswith("configs / c / stat/0 / bathtub")


def test_compare_cli_exit_codes(fp, tmp_path, capsys):
    a, b = tmp_path / "a.json", tmp_path / "b.json"
    a.write_text(json.dumps({"k": "1"}))
    b.write_text(json.dumps({"k": "1"}))
    assert fp.main(["compare", str(a), str(b)]) == 0
    b.write_text(json.dumps({"k": "2"}))
    assert fp.main(["compare", str(a), str(b)]) == 1
    assert "k: '1' -> '2'" in capsys.readouterr().out


def test_raised_entries_are_listed(fp):
    side = {"configs": {"c": {"error": "TypeError: bad"}, "d": {"stat/0": {"ber": "0"}}}}
    assert fp.raised(side) == ["configs / c: TypeError: bad"]


def test_engines_are_deterministic(fp):
    cfg = LinkConfig(clocking=ClockingConfig(pll_profile=PROFILE, data_path_rj_s=300e-15),
                     sim=SimConfig(n_symbols=5_000, stat_phase_points=16))
    s1, s2 = run_statistical(cfg), run_statistical(cfg)
    assert fp.stat_values(s1) == fp.stat_values(s2)
    t1, t2 = run_time(cfg, phase_ui=0.0), run_time(cfg, phase_ui=0.0)
    assert fp.time_values(t1) == fp.time_values(t2)
    assert fp.digest(np.arange(3.0)) == fp.digest([0.0, 1.0, 2.0])


def test_fingerprint_walk_names_the_unmarked_commit_that_moved():
    """Fourth health check: one (numbers-move commit in a push waived the
    whole range. The walk settles a moved range commit by commit."""
    import importlib.util

    from conftest import REPO

    spec = importlib.util.spec_from_file_location("fingerprint_walk", REPO / "tools" / "fingerprint_walk.py")
    w = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(w)
    fps = {"base": {"x": 1}, "a": {"x": 1}, "b": {"x": 2}, "c": {"x": 3}}
    rec = lambda sha, out: fps[sha]                                       # noqa: E731
    up = {"a": "base", "b": "a", "c": "b"}.get                            # a linear chain: each commit's parent

    def settle(head, shas, is_marked, labels=(), max_walk=12):
        return w.settle("base", fps["base"], fps[head], list(labels), max_walk, rec, shas, is_marked, up)

    assert settle("base", ["a"], lambda s: False)[0]                      # nothing moved
    assert not settle("c", ["a", "b", "c"], lambda s: False)[0]           # moved, nothing marked
    assert settle("c", ["a", "b", "c"], lambda s: True)[0]                # every commit marked
    ok, msgs = settle("c", ["a", "b", "c"], lambda s: s == "b")
    assert not ok and any("error: c" in m for m in msgs)                  # b says so, c does not
    ok, msgs = settle("c", ["a", "b", "c"], lambda s: s in ("b", "c"))
    assert ok and any(m.startswith("a unmarked: 0") for m in msgs)        # a moved nothing
    assert settle("c", ["a"], lambda s: False, labels=["numbers-move"])[0]
    ok, msgs = settle("c", ["a", "b", "c"], lambda s: s == "b", max_walk=2)
    assert not ok and msgs[0].startswith("error: 3 commits")              # passed with a warning until 0.18.2
    assert w.MARKER.search("x (numbers-move: why)") and not w.MARKER.search("no numbers-move needed")



def _walk_module():
    from conftest import REPO

    spec = importlib.util.spec_from_file_location("fingerprint_walk", REPO / "tools" / "fingerprint_walk.py")
    w = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(w)
    return w


def _git_repo(tmp_path):
    import subprocess

    def git(*a):
        return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *a], cwd=tmp_path, check=True,
                              capture_output=True, text=True).stdout.strip()

    git("init", "-q", "-b", "main")
    return git


def test_fingerprint_walk_judges_every_commit_a_merge_brings_in(tmp_path):
    """0.18.1 counted a merge as marked when any one commit it brought in was:
    a marked commit and an unmarked one that also moved numbers merged
    together passed (seventh health check). Since 0.18.2 the range is every
    non-merge commit of base..head -- on a PR's synthetic merge and on main's
    merge alike -- and each is judged against its own parent."""
    w = _walk_module()
    git = _git_repo(tmp_path)
    git("commit", "-q", "--allow-empty", "-m", "base")
    base = git("rev-parse", "HEAD")
    git("checkout", "-q", "-b", "feat")
    git("commit", "-q", "--allow-empty", "-m", "Re-export the profiles (numbers-move, issue #4)")
    a = git("rev-parse", "HEAD")
    git("commit", "-q", "--allow-empty", "-m", "Tidy the docs")
    b = git("rev-parse", "HEAD")
    git("checkout", "-q", "main")
    git("merge", "-q", "--no-ff", "-m", "Merge pull request #5 from feat", "feat")
    merge = git("rev-parse", "HEAD")
    assert w.commits(base, "HEAD", cwd=tmp_path) == [a, b] == w.commits(base, b, cwd=tmp_path)
    is_marked, up = (lambda s: w.marked(s, cwd=tmp_path)), (lambda s: w.parent(s, cwd=tmp_path))
    assert is_marked(a) and not is_marked(b) and not is_marked(merge)
    for b_moves, verdict in ((True, False), (False, True)):
        fps = {base: {"x": 1}, a: {"x": 2}, b: {"x": 3 if b_moves else 2}}
        fps[merge] = fps[b]
        ok, msgs = w.settle(base, fps[base], fps[merge], [], 12, lambda s, out: fps[s], w.commits(base, "HEAD", cwd=tmp_path),
                            is_marked, up, known={merge: fps[merge]})
        assert ok is verdict, msgs
        assert (f"error: {b[:7]}" in " ".join(msgs)) is b_moves


def test_fingerprint_walk_reads_the_subject_only(tmp_path):
    """The marker searched the whole message, and 6320ed7's body quoting the
    walk's own error ("... carries (numbers-move)") marked it (seventh health
    check). Only the subject line counts since 0.18.2."""
    w = _walk_module()
    git = _git_repo(tmp_path)
    git("commit", "-q", "--allow-empty", "-m", "CI fix", "-m", 'it failed with "no commit carries (numbers-move)"')
    quoted = git("rev-parse", "HEAD")
    git("commit", "-q", "--allow-empty", "-m", "Re-export (numbers-move, issue #4)", "-m", "body")
    subject = git("rev-parse", "HEAD")
    assert not w.marked(quoted, cwd=tmp_path) and w.marked(subject, cwd=tmp_path)


def test_fingerprint_walk_blames_no_commit_for_what_main_moved(tmp_path):
    """A PR branched from an older main: comparing its commits with main's
    newer tip charged them with main's own move (a false red; seventh health
    check). Each commit is judged against its own parent since 0.18.2."""
    w = _walk_module()
    git = _git_repo(tmp_path)
    git("commit", "-q", "--allow-empty", "-m", "x")
    x = git("rev-parse", "HEAD")
    git("checkout", "-q", "-b", "feat")
    git("commit", "-q", "--allow-empty", "-m", "Move y (numbers-move, why)")
    a = git("rev-parse", "HEAD")
    git("commit", "-q", "--allow-empty", "-m", "Docs only")
    b = git("rev-parse", "HEAD")
    git("checkout", "-q", "main")
    git("commit", "-q", "--allow-empty", "-m", "Main moves x (numbers-move, other PR)")
    y = git("rev-parse", "HEAD")
    git("checkout", "-q", "--detach", y)
    git("merge", "-q", "--no-ff", "-m", "synthetic merge", b)
    merge = git("rev-parse", "HEAD")
    fps = {x: {"x": 1, "y": 0}, y: {"x": 2, "y": 0}, a: {"x": 1, "y": 1}, b: {"x": 1, "y": 1}, merge: {"x": 2, "y": 1}}
    shas = w.commits(y, b, cwd=tmp_path)
    assert shas == [a, b]
    ok, msgs = w.settle(y, fps[y], fps[merge], [], 12, lambda s, out: fps[s], shas, lambda s: w.marked(s, cwd=tmp_path),
                        lambda s: w.parent(s, cwd=tmp_path), known={merge: fps[merge]})
    assert ok, msgs


def test_fingerprint_walk_cli(tmp_path, capsys):
    """The CLI CI calls: --head picks the PR's commits, --labels may be the
    JSON null a push gives, a failure prints ::error:: and exits 1."""
    w = _walk_module()
    repo = tmp_path / "repo"
    repo.mkdir()
    git = _git_repo(repo)
    git("commit", "-q", "--allow-empty", "-m", "base")
    git("commit", "-q", "--allow-empty", "-m", "Moves (numbers-move, x)")
    marked_head = git("rev-parse", "HEAD")
    git("commit", "-q", "--allow-empty", "-m", "Moves silently")
    (tmp_path / "b.json").write_text('{"v": 1}')
    (tmp_path / "h.json").write_text('{"v": 2}')
    args = ["--base-json", str(tmp_path / "b.json"), "--head-json", str(tmp_path / "h.json"), "--repo", str(repo),
            "--labels", "null"]
    assert w.main(["--base", "HEAD~2", "--head", marked_head, *args]) == 0
    assert w.main(["--base", "HEAD~1", *args]) == 1
    assert "::error::" in capsys.readouterr().out


def test_fingerprint_records_the_verdict_and_its_targets(fp):
    """Seventh health check: with a stricter eye-width target the verdict
    flipped while every recorded value stayed bit-identical. The verdict,
    the margin and each target with its source are recorded since 0.18.2."""
    import dataclasses

    from d2d_link.config import TargetConfig

    cfg = LinkConfig(clocking=ClockingConfig(pll_profile=PROFILE), sim=SimConfig(stat_phase_points=16))
    a = fp.stat_values(run_statistical(cfg))
    b = fp.stat_values(run_statistical(dataclasses.replace(cfg, target=TargetConfig(eye_width_ui=0.99))))
    moved = {k for k in a if a[k] != b[k]}
    assert {"passes", "margin", "target.eye_width_ui"} <= moved
    assert not moved & {"eye_width_ui", "eye_height_v", "ber", "bathtub"}            # the eye itself did not move
    assert a["target.eye_width_ui"] == repr((0.65, "spec"))
