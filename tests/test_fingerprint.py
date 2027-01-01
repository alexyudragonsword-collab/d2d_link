"""Invariant #6: the fingerprint tool catches a moved value; engines are deterministic."""

import importlib.util
import json
import os
import subprocess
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
    whole range. The walk settles a moved range commit by commit; only the
    unmarked commits are recorded and judged (0.19.3)."""
    w = _walk_module()
    fps = {"base": {"x": 1}, "a": {"x": 1}, "b": {"x": 2}, "c": {"x": 3}}
    recorded = []

    def rec(sha, out):
        recorded.append(sha)
        return fps[sha]

    up = {"a": ["base"], "b": ["a"], "c": ["b"]}.get                      # a linear chain: each commit's parent

    def settle(head, shas, is_marked, max_walk=12):
        del recorded[:]
        return w.settle("base", fps["base"], fps[head], max_walk, rec, shas, is_marked, up, lambda ps: None, lambda s: s)

    assert settle("base", ["a"], lambda s: False)[0]                      # nothing moved
    assert not settle("c", ["a", "b", "c"], lambda s: False)[0] and not recorded   # moved, nothing marked: no walk needed
    assert settle("c", ["a", "b", "c"], lambda s: True)[0] and not recorded        # every commit marked
    ok, msgs = settle("c", ["a", "b", "c"], lambda s: s == "b")
    assert not ok and any("error: c" in m for m in msgs)                  # b says so, c does not
    ok, msgs = settle("c", ["a", "b", "c"], lambda s: s in ("b", "c"))
    assert ok and any(m.startswith("a unmarked: 0") for m in msgs)        # a moved nothing
    assert recorded == ["a"]                                              # the marked b and c are not recorded
    ok, msgs = settle("c", ["a", "b", "c"], lambda s: s == "b", max_walk=1)
    assert not ok and msgs[0].startswith("error: 2 unmarked commits")     # passed with a warning until 0.18.2
    assert w.MARKER.search("x (numbers-move: why)") and not w.MARKER.search("no numbers-move needed")
    # two commits of one tree cannot have two fingerprints: a recording that does not reproduce is an error
    ok, msgs = w.settle("base", {"x": 1}, {"x": 2}, 12, rec, ["a"], lambda s: False, {"a": ["base"], "m": ["base", "a"]}.get,
                        lambda ps: None, lambda s: "one-tree", known={"a": {"x": 2}})
    assert not ok and "same tree" in msgs[0]


def _walk_module(name="fingerprint_walk"):
    spec = importlib.util.spec_from_file_location(name, REPO / "tools" / f"{name}.py")
    w = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(w)
    return w


def _git_repo(tmp_path):
    import subprocess

    def git(*a, check=True):
        return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *a], cwd=tmp_path, check=check,
                              capture_output=True, text=True).stdout.strip()

    git("init", "-q", "-b", "main")
    return git


def _fp_repo(tmp_path):
    """A repository whose fingerprint is a function of its tree, as the real
    one is: one file per value under v/. ``commit(subject, x=1)`` writes the
    values and commits (``doc="..."`` changes the tree and no value);
    ``fp_at(sha)`` reads the values back."""
    git = _git_repo(tmp_path)

    def commit(subject, doc=None, **values):
        (tmp_path / "v").mkdir(exist_ok=True)
        if doc is not None:
            (tmp_path / "README").write_text(doc)
        for k, v in values.items():
            (tmp_path / "v" / k).write_text(f"{v}\n")
        git("add", "-A")
        git("commit", "-q", "--allow-empty", "-m", subject)
        return git("rev-parse", "HEAD")

    def fp_at(sha):
        return {n[2:]: git("show", f"{sha}:{n}") for n in git("ls-tree", "-r", "--name-only", sha, "v/").split()}

    return git, commit, fp_at


def _settle(w, repo, fp_at, base, head="HEAD", exclude=None, max_walk=12):
    """The walk as the CLI runs it, with the temporary repository's own
    fingerprints; also returns the commits it had to record."""
    recorded = []

    def rec(sha, out):
        recorded.append(sha)
        return fp_at(sha)

    head = w.git("rev-parse", head, cwd=repo).strip()
    ok, msgs = w.settle(base, fp_at(base), fp_at(head), max_walk, rec, w.commits(base, head, cwd=repo, exclude=exclude),
                        lambda s: w.marked(s, cwd=repo), lambda s: w.parents(s, cwd=repo),
                        lambda ps: w.merge_base(ps, cwd=repo), lambda s: w.tree(s, cwd=repo), known={head: fp_at(head)},
                        excluded=exclude)
    return ok, msgs, recorded


def test_fingerprint_walk_judges_every_commit_a_merge_brings_in(tmp_path):
    """0.18.1 counted a merge as marked when any one commit it brought in was:
    a marked commit and an unmarked one that also moved numbers merged
    together passed (seventh health check). Since 0.18.2 the range is every
    commit of base..head -- on a PR's synthetic merge and on main's merge
    alike -- and each is judged against its own parent."""
    w = _walk_module()
    for b_moves in (True, False):
        repo = tmp_path / f"r{int(b_moves)}"
        repo.mkdir()
        git, commit, fp_at = _fp_repo(repo)
        base = commit("base", x=1)
        git("checkout", "-q", "-b", "feat")
        a = commit("Re-export the profiles (numbers-move, issue #4)", x=2)
        b = commit("Tidy the docs", **({"x": 3} if b_moves else {}))
        git("checkout", "-q", "main")
        git("merge", "-q", "--no-ff", "-m", "Merge pull request #5 from feat", "feat")
        merge = git("rev-parse", "HEAD")
        assert w.commits(base, "HEAD", cwd=repo) == [a, b, merge] and w.commits(base, b, cwd=repo) == [a, b]
        assert w.marked(a, cwd=repo) and not w.marked(b, cwd=repo) and not w.marked(merge, cwd=repo)
        ok, msgs, recorded = _settle(w, repo, fp_at, base)
        assert ok is (not b_moves), msgs
        assert (f"error: {b[:7]}" in " ".join(msgs)) is b_moves
        assert f"{merge[:7]} merge: 0 values moved" in " ".join(msgs)          # the merge itself brought nothing of its own
        # b and the merge share a tree (known), the merge base is the base (known): only a is left to record,
        # and not even a when b changed nothing (same tree again)
        assert recorded == ([a] if b_moves else [])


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
    # ninth health check: git's %s is the first PARAGRAPH. With no blank line after the title the body was
    # read as subject, and the quoted error marked the commit again
    git("commit", "-q", "--allow-empty", "--cleanup=verbatim", "-m", 'Tidy the docs\nthe walk said "no commit carries (numbers-move)"')
    assert not w.marked(git("rev-parse", "HEAD"), cwd=tmp_path)
    # ... and a merge's default subject carries names nobody wrote as a marker
    for default in ("Merge branch 'fix(numbers-move)'", "Merge branch 'fix(numbers-move)' into main",
                    "Merge pull request #7 from owner/fix(numbers-move)", "Merge remote-tracking branch 'origin/x(numbers-move)'",
                    "Merge branch 'x' of https://host/o/r(numbers-move)"):
        assert not w.MARKER.search(w.subject_of(default)), default
    for meant in ("Merge pull request #7 from owner/fix (numbers-move: the merge keeps both retunes)",
                  "Merge branch 'fix' into main (numbers-move, resolved by hand)", "Retune the tree (numbers-move)"):
        assert w.MARKER.search(w.subject_of(meant + "\n\nbody")), meant


def test_fingerprint_walk_merges_two_merge_bases_before_judging(tmp_path):
    """Ninth health check: a criss-cross history (main merged the branch
    while the branch merged main) has two merge bases. ``git merge-base
    --octopus`` printed one, picked by commit date, and the three-way check
    over it called git's own clean merge a move (main's commit older) and
    passed a merge that dropped the branch's marked move. The two bases are
    merged first now, as git's recursive strategy does; either date order."""
    import os

    w = _walk_module()
    for main_first in (True, False):
        repo = tmp_path / f"r{int(main_first)}"
        repo.mkdir()
        git, commit, fp_at = _fp_repo(repo)

        def dated(day, fn, *a, **k):
            os.environ["GIT_AUTHOR_DATE"] = os.environ["GIT_COMMITTER_DATE"] = f"2026-01-{day:02d}T00:00:00Z"
            try:
                return fn(*a, **k)
            finally:
                del os.environ["GIT_AUTHOR_DATE"], os.environ["GIT_COMMITTER_DATE"]

        root = dated(1, commit, "root", v=1, w=1)
        git("checkout", "-q", "-b", "feat")
        f1 = dated(3 if main_first else 2, commit, "feat: docs", doc="feat")
        git("checkout", "-q", "main")
        a1 = dated(2 if main_first else 3, commit, "main retunes v (numbers-move)", v=2)
        dated(4, git, "merge", "-q", "--no-ff", "-m", "Merge branch 'feat'", f1)          # main merges feat
        m1 = git("rev-parse", "HEAD")
        git("checkout", "-q", "feat")
        dated(4, git, "merge", "-q", "--no-ff", "-m", "Merge branch 'main' into feat", a1)  # feat merges main
        dated(5, commit, "feat takes v back (numbers-move)", v=1)
        f3 = dated(6, commit, "feat retunes w (numbers-move)", w=2)
        assert sorted(w.merge_base([m1, f3], cwd=repo)) == sorted([a1, f1])
        git("checkout", "-q", "main")
        # git's own merge: v back to 1 (feat's marked move), w to 2
        dated(7, git, "merge", "-q", "--no-ff", "-m", "Merge branch 'feat'", f3)
        clean = git("rev-parse", "HEAD")
        assert fp_at(clean) == {"v": "1", "w": "2"}
        ok, msgs, _ = _settle(w, repo, fp_at, m1)
        assert ok and f"{clean[:7]} merge: 0 values moved" in " ".join(msgs), (main_first, msgs)
        # the same merge with feat's move of v dropped
        git("reset", "-q", "--hard", m1)
        git("merge", "-q", "--no-ff", "--no-commit", f3)
        (repo / "v" / "v").write_text("2\n")
        git("add", "-A")
        dated(7, git, "commit", "-q", "-m", "Merge branch 'feat'")
        dropped = git("rev-parse", "HEAD")
        ok, msgs, _ = _settle(w, repo, fp_at, m1)
        assert not ok and f"error: {dropped[:7]} moved 1 values" in " ".join(msgs) and msgs[-1].endswith(": v"), (main_first, msgs)
        assert root and root != a1
    # the merge of two fingerprints over a third; a value both sides changed differently equals neither
    assert w.three_way({"a": 1, "b": 2, "c": 5}, {"a": 1, "b": 3, "c": 6}, {"a": 0, "b": 2, "c": 4}) == {"a": 1, "b": 3, "c": w.CONFLICT}
    assert w.three_way({"a": 1}, {"a": 2}, None) == {"a": w.CONFLICT}


def test_fingerprint_walk_blames_no_commit_for_what_main_moved(tmp_path):
    """A PR branched from an older main: comparing its commits with main's
    newer tip charged them with main's own move (a false red; seventh health
    check). Each commit is judged against its own parent since 0.18.2, and
    GitHub's synthetic merge against the three-way merge of its parents:
    main moved x, the PR moved y, the merge has both and adds nothing."""
    w = _walk_module()
    git, commit, fp_at = _fp_repo(tmp_path)
    commit("x", x=1, y=0)
    git("checkout", "-q", "-b", "feat")
    a = commit("Move y (numbers-move, why)", y=1)
    b = commit("Docs only")
    git("checkout", "-q", "main")
    y = commit("Main moves x (numbers-move, other PR)", x=2)
    git("checkout", "-q", "--detach", y)
    git("merge", "-q", "--no-ff", "-m", "synthetic merge", b)
    merge = git("rev-parse", "HEAD")
    assert fp_at(merge) == {"x": "2", "y": "1"} and w.commits(y, "HEAD", cwd=tmp_path) == [a, b, merge]
    ok, msgs, _ = _settle(w, tmp_path, fp_at, y)
    assert ok, msgs


def test_fingerprint_walk_judges_the_merge_itself(tmp_path):
    """Eighth health check: merges were never judged. A marked commit M, an
    unmarked U that moved nothing, and a merge that changed a value by hand
    passed. An unmarked merge is held to the three-way merge of its parents'
    fingerprints: a value of its own, one side's move dropped, or two
    different moves of one value joined, each needs the marker in the
    merge's subject."""
    w = _walk_module()

    def scene(name, resolve, subject="Merge main into feat"):
        repo = tmp_path / name
        repo.mkdir()
        git, commit, fp_at = _fp_repo(repo)
        fork = commit("fork", x=1, y=1, z=1)
        git("checkout", "-q", "-b", "feat")
        commit("Move x (numbers-move: M)", x=2)
        u = commit("Docs only (U)")
        git("checkout", "-q", "main")
        commit("Main moves y (numbers-move: other PR)", y=2, **({"x": 5} if name == "both" else {}))
        git("checkout", "-q", "feat")
        git("merge", "--no-commit", "--no-ff", "main", check=False)
        for k, v in resolve.items():
            (repo / "v" / k).write_text(f"{v}\n")
        git("add", "-A")
        git("commit", "-q", "-m", subject)
        merge = git("rev-parse", "HEAD")
        ok, msgs, _ = _settle(w, repo, fp_at, fork)                       # as main's push run sees the merged branch
        return ok, " ".join(msgs), merge, u

    ok, text, merge, u = scene("clean", {})
    assert ok and f"{merge[:7]} merge: 0 values moved" in text and f"{u[:7]} unmarked: 0" in text
    ok, text, merge, _ = scene("own", {"z": 9})                           # a value neither side touched
    assert not ok and f"error: {merge[:7]} moved 1 values" in text and ": z" in text
    ok, text, merge, _ = scene("drops", {"y": 1})                         # main's move undone in the merge
    assert not ok and f"error: {merge[:7]} moved 1 values" in text and ": y" in text
    ok, text, merge, _ = scene("both", {"x": 2})                          # both sides moved x; the merge picked one
    assert not ok and f"error: {merge[:7]} moved 1 values" in text and ": x" in text
    ok, text, merge, _ = scene("marked", {"z": 9}, "Merge main into feat (numbers-move: z retuned for both)")
    assert ok and f"{merge[:7]} marked: not judged" in text
    # the pieces: one parent is a plain difference; three-way needs the merge base
    assert w.moved_by({"a": {"x": 1}}, [{"a": {"x": 2}}]) == ["a / x"]
    assert w.moved_by({"x": 2, "y": 2}, [{"x": 2, "y": 1}, {"x": 1, "y": 2}], {"x": 1, "y": 1}) == []
    assert w.moved_by({"x": 2, "y": 1}, [{"x": 2, "y": 1}, {"x": 1, "y": 2}], {"x": 1, "y": 1}) == ["y"]
    assert w.moved_by({"x": 2}, [{"x": 2}, {"x": 3}], None) == ["x"]      # unrelated histories that disagree


def test_fingerprint_walk_leaves_mains_commits_to_main(tmp_path):
    """Eighth health check: a feature branch that merged main had every
    commit of main walked again on its push run -- 13 of them is over
    --max-walk 12 and red, fewer means recording each one. Commits already
    on main are main's (--exclude origin/main on every branch but main);
    the merge is judged as a merge."""
    w = _walk_module()
    git, commit, fp_at = _fp_repo(tmp_path)
    fork = commit("fork", x=1, y=1)
    git("checkout", "-q", "-b", "feat")
    commit("Feature work", doc="one")
    before = commit("More feature work", doc="two")                       # the branch's previous head
    git("checkout", "-q", "main")
    for i in range(12):
        commit(f"Main, docs {i}")
    tip = commit("Main moves y (numbers-move: other PR)", y=2)
    git("update-ref", "refs/remotes/origin/main", tip)
    git("checkout", "-q", "feat")
    git("merge", "-q", "--no-ff", "-m", "Merge main into feat", "main")
    merge = git("rev-parse", "HEAD")
    assert len(w.commits(before, "HEAD", cwd=tmp_path)) == 14            # the 13 of main and the merge: how 0.19.2 saw it
    assert w.commits(before, "HEAD", cwd=tmp_path, exclude="origin/main") == [merge]
    ok, msgs, recorded = _settle(w, tmp_path, fp_at, before, exclude="origin/main")
    assert ok and f"{merge[:7]} merge: 0 values moved" in " ".join(msgs)
    assert sorted(recorded) == sorted([tip, fork])                        # main's tip and the merge base, nothing else
    # fast-forwarded onto main: every commit of the push is main's own
    git("checkout", "-q", "-b", "behind", fork)
    git("merge", "-q", "--ff-only", "main")
    ok, msgs, recorded = _settle(w, tmp_path, fp_at, fork, exclude="origin/main")
    assert ok and "already on origin/main" in msgs[0] and not recorded
    ok, msgs = w.settle(fork, fp_at(fork), fp_at(tip), 12, shas=[], tree_of=lambda s: s)    # nothing excluded: nobody answers
    assert not ok and "no commit to attribute" in msgs[0]


def test_fingerprint_base_is_picked_on_every_path(tmp_path, monkeypatch):
    """Eighth health check: the base was picked by shell in ci.yml with no
    test, and two paths were wrong. One temporary repository per path."""
    b = _walk_module("fingerprint_base")
    w = _walk_module()
    git, commit, fp_at = _fp_repo(tmp_path)
    c0 = commit("root", x=1)
    main_tip = commit("main work")
    git("update-ref", "refs/remotes/origin/main", main_tip)
    git("checkout", "-q", "-b", "feat")
    c1 = commit("feature 1")
    c2 = commit("feature 2 moves x, unmarked", x=2)
    feat = "refs/heads/feat"

    def pick(event="push", before="", pr_base="", ref=feat):
        return b.pick(event, before, pr_base, ref, cwd=tmp_path, fetch=False)

    # a pull request: its base, nothing excluded
    assert pick("pull_request", pr_base=main_tip)[:2] == (main_tip, None)
    with pytest.raises(b.NoBase):
        pick("pull_request", pr_base="")
    # a push on top of the previous head: that head; main's commits are not the branch's
    assert pick(before=c1)[:2] == (c1, "origin/main")
    # the first push of a branch (no previous head, or the zero SHA): the merge base with main
    for before in ("", b.ZERO):
        sha, exclude, notes = pick(before=before)
        assert (sha, exclude) == (main_tip, "origin/main") and "no previous head" in notes[0]
    # main itself: the previous head, nothing excluded
    git("checkout", "-q", "main")
    assert pick(before=c0, ref=b.MAIN_REF)[:2] == (c0, None)
    # a branch with no commit of its own (it points into main): the head's first parent
    sha, exclude, notes = pick(before="", ref="refs/heads/alias")
    assert (sha, exclude) == (c0, "origin/main") and "no commit of this branch's own" in notes[0]
    # ---- force-push, feature branch: the unmarked commit that moved x, amended and pushed over itself
    git("checkout", "-q", "feat")
    git("commit", "-q", "--amend", "-m", "feature 2, reworded")
    amended = git("rev-parse", "HEAD")
    assert fp_at(c2) == fp_at(amended)                                    # 0.19.2: base = the old head -> "bit-identical", green
    sha, exclude, notes = pick(before=c2)
    assert (sha, exclude) == (main_tip, "origin/main") and "judged afresh" in notes[0]
    ok, msgs, _ = _settle(w, tmp_path, fp_at, sha, exclude=exclude)
    assert not ok and "no commit subject in the range carries" in msgs[0]
    # ... and going back to the parent: 0.19.2 went red with no commit to mark
    git("reset", "-q", "--hard", c1)
    sha, exclude, _ = pick(before=amended)
    assert sha == main_tip and _settle(w, tmp_path, fp_at, sha, exclude=exclude)[0]
    # a previous head that cannot be fetched any more is a force-push too
    assert pick(before="1" * 40)[0] == main_tip
    # ... and one the origin still serves is fetched first (CI after a force-push: the checkout holds the new
    # line only). Every call above passes fetch=False; this is the path CI takes (ninth health check)
    origin = tmp_path.parent / (tmp_path.name + "_origin")
    subprocess.run(["git", "clone", "-q", "--bare", str(tmp_path), str(origin)], check=True)
    subprocess.run(["git", "-C", str(origin), "config", "uploadpack.allowAnySHA1InWant", "true"], check=True)
    gone = subprocess.run(["git", "-C", str(origin), "commit-tree", "-m", "a head pushed over", "-p", c1, f"{c1}^{{tree}}"],
                          check=True, capture_output=True, text=True,
                          env={**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t",
                               "GIT_COMMITTER_EMAIL": "t@t"}).stdout.strip()
    git("remote", "add", "origin", origin.as_uri())
    assert b._sha(gone, tmp_path) is None
    sha, exclude, notes = b.pick("push", gone, "", feat, cwd=tmp_path)           # fetch=True, the default
    assert b._sha(gone, tmp_path) == gone                                        # it was fetched ...
    assert (sha, exclude) == (main_tip, "origin/main") and "judged afresh" in notes[0]   # ... and is not an ancestor
    # ---- a previous head nobody judged (ninth health check): GitHub starts no workflow for a push whose head
    # commit says [skip ci], and the next push took that head as its base -- an unmarked move was never judged
    git("checkout", "-q", "-B", "skip", main_tip)
    s1 = commit("judged head")
    s2 = commit("Retune the tree, unmarked", x=5)
    s3 = commit("Typo [skip ci]")
    s4 = commit("docs")
    git("update-ref", "refs/remotes/origin/skipmain", c0)
    asked = []

    def verdicts(*judged_shas, answer=True):
        return lambda s: (asked.append(s), (s in judged_shas) if answer is True else answer)[1]

    kw = dict(cwd=tmp_path, fetch=False)
    sha, exclude, notes = b.pick("push", s3, "", b.MAIN_REF, judged=verdicts(s1), **kw)
    assert (sha, exclude) == (s1, None) and "has no fingerprint verdict" in notes[0] and "2 commit(s) in between" in notes[0]
    assert asked == [s3, s2, s1]
    ok, msgs, _ = _settle(w, tmp_path, fp_at, sha)
    assert not ok and "no commit subject in the range carries" in msgs[0]              # the skipped move is judged now
    assert _settle(w, tmp_path, fp_at, s3)[0]                                          # from the skipped head: green
    # a previous head that was judged is the base, as before
    assert b.pick("push", s3, "", b.MAIN_REF, judged=verdicts(s3), **kw) == (s3, None, [])
    # GitHub cannot be asked, or nothing has a verdict as far back as the tool looks: the previous head, loudly
    sha, _, notes = b.pick("push", s3, "", b.MAIN_REF, judged=verdicts(answer=None), **kw)
    assert sha == s3 and notes[0].startswith("warning: could not ask GitHub")
    monkeypatch.setattr(b, "MAX_BACK", 2)
    sha, _, notes = b.pick("push", s3, "", b.MAIN_REF, judged=verdicts(), **kw)
    assert sha == s3 and notes[0].startswith("warning: no fingerprint verdict")
    monkeypatch.undo()
    # on main, back to the root with no verdict anywhere: an error
    with pytest.raises(b.NoBase, match="back to the root"):
        b.pick("push", s3, "", b.MAIN_REF, judged=verdicts(), **kw)
    # on a branch the walk stops at main: the branch is judged afresh from its merge base with main
    sha, exclude, notes = b.pick("push", s3, "", "refs/heads/skip", judged=verdicts(), **kw)
    assert (sha, exclude) == (main_tip, "origin/main") and "the merge base with origin/main" in notes[0]
    assert s4
    # ---- force-push to main: the merge base of the old and the new head, every rewritten commit in the range
    git("checkout", "-q", "main")
    old = commit("main moves x, unmarked", x=3)
    git("commit", "-q", "--amend", "-m", "main, reworded")
    sha, exclude, notes = pick(before=old, ref=b.MAIN_REF)
    assert (sha, exclude) == (main_tip, None) and "force-push to main" in notes[0]
    assert not _settle(w, tmp_path, fp_at, sha)[0]
    with pytest.raises(b.NoBase, match="cannot be fetched"):
        pick(before="1" * 40, ref=b.MAIN_REF)
    # ---- no way to tell main's commits apart, or no shared history: an error, never a skip
    git("update-ref", "-d", "refs/remotes/origin/main")
    with pytest.raises(b.NoBase, match="origin/main is not a commit"):
        pick(before=c1)


def test_fingerprint_tools_cli(tmp_path, capsys):
    """The CLIs CI calls. The walk refuses a base that is not an ancestor of
    the head (two ends off one line read "bit-identical" after an amend),
    ignores the numbers-move label and says so (it waived the PR run and
    left main red after the merge), prints ::error:: and exits 1 on a
    failure. The base picker writes sha= and exclude= for the next step."""
    w, b = _walk_module(), _walk_module("fingerprint_base")
    repo = tmp_path / "repo"
    repo.mkdir()
    git, commit, fp_at = _fp_repo(repo)
    base = commit("base", v=1)
    git("update-ref", "refs/remotes/origin/main", base)
    git("checkout", "-q", "-b", "feat")
    marked_head = commit("Moves (numbers-move, x)", v=2)
    silent = commit("Moves silently", v=3)

    def walk(base_sha, head_sha, *extra):
        (tmp_path / "b.json").write_text(json.dumps(fp_at(base_sha)))
        (tmp_path / "h.json").write_text(json.dumps(fp_at(head_sha)))
        return w.main(["--base", base_sha, "--head", head_sha, "--base-json", str(tmp_path / "b.json"),
                       "--head-json", str(tmp_path / "h.json"), "--repo", str(repo), *extra])

    assert walk(base, marked_head) == 0
    assert walk(marked_head, silent) == 1 and "::error::" in capsys.readouterr().out
    with pytest.raises(SystemExit):                                               # the label's argument is gone (0.19.8)
        walk(marked_head, silent, "--labels", '["numbers-move"]')
    capsys.readouterr()
    git("update-ref", "refs/remotes/origin/feat", silent)
    assert walk(base, silent, "--exclude", "origin/feat") == 0 and "already on origin/feat" in capsys.readouterr().out
    assert walk(base, silent, "--exclude", "origin/nowhere") == 1 and "does not name a commit" in capsys.readouterr().out
    git("checkout", "-q", "-b", "side", base)
    side = commit("Elsewhere", w=1)
    assert walk(side, silent) == 1 and "not an ancestor" in capsys.readouterr().out
    out = tmp_path / "gh_output"
    assert b.main(["--event", "push", "--before", base, "--ref", "refs/heads/side", "--repo", str(repo),
                   "--github-output", str(out)]) == 0
    assert out.read_text() == f"sha={base}\nexclude=origin/main\n"
    assert b.main(["--event", "pull_request", "--pr-base", "", "--repo", str(repo)]) == 1
    assert "::error::no base" in capsys.readouterr().out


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


def test_a_case_left_out_for_a_missing_backend_is_said(monkeypatch, tmp_path, capsys):
    """Without scikit-rf the Touchstone case was dropped in silence: the
    recording held 4187 values instead of 4319 and two such recordings were
    "bit-identical" (reported by spec_sources when it accepted our re-pin).
    The recording says what it left out, and CI's --fail-on-skip refuses it."""
    spec = importlib.util.spec_from_file_location("fingerprint_tool", REPO / "tools" / "fingerprint.py")
    tool = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tool)
    monkeypatch.setattr(tool, "record_configs", lambda: {"c": {"v": 1}})

    def synthetic():
        tool.SKIPPED.append("synthetic / touchstone_per_lane (scikit-rf is not installed)")
        return {"s": {"v": 2}}

    monkeypatch.setattr(tool, "record_synthetic", synthetic)
    assert tool.main(["record", str(tmp_path / "a.json")]) == 0
    assert "skipped: synthetic / touchstone_per_lane" in capsys.readouterr().out
    assert tool.main(["record", str(tmp_path / "b.json"), "--fail-on-skip"]) == 1
    # the real case builder: None, and a note, when the import fails
    import builtins

    real_import = builtins.__import__
    monkeypatch.setattr(builtins, "__import__", lambda name, *a, **k: (_ for _ in ()).throw(ImportError(name))
                        if name == "skrf" else real_import(name, *a, **k))
    assert tool._touchstone_case(None) is None
