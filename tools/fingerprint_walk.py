"""Which commit of a push moved the numbers -- and did it say so?

The CI fingerprint job compares the range's base with its head. A range whose
fingerprint moved is settled here, commit by commit:

- a commit whose SUBJECT carries the marker may move numbers and is not
  judged. The marker is a declaration, and it travels with the subject:
  ``Revert "... (numbers-move: ...)"`` carries it (a revert of a move is a
  move), and so does ``fixup! ... (numbers-move: ...)``, which is not judged
  either -- squash fixups before pushing;
- an unmarked commit is judged against its OWN parent: its fingerprint must
  equal the parent's (each recorded in a worktree with its own code);
- an unmarked MERGE is judged against the three-way merge of its parents'
  fingerprints: a value only one side changed since the merge base must be
  that side's, a value both sides left alone must stay (two merge bases are
  merged first, as git does; 0.19.8). A merge that brings a
  value of its own (a conflict resolved by hand), drops one side's move, or
  joins two different moves of the same value fails unless its subject is
  marked (0.19.3; merges were not judged at all before). With no merge base,
  or with three or more, every side counts as having changed everything:
  such a merge needs the marker whatever it did, and the error says so;
- more than ``--max-walk`` commits to judge fails: mark every commit that
  moves numbers, or split the range.

The range is every commit of ``base..head``, merges included, minus those
reachable from ``--exclude`` (CI passes ``origin/main`` on every branch but
main: main's commits were judged by main's own runs, and a merge of main into
a feature branch is judged as a merge, not by re-walking main). ``base`` must
be an ancestor of ``head``; ``tools/fingerprint_base.py`` picks it.

    python tools/fingerprint_walk.py --base SHA --base-json base.json --head-json head.json [--exclude REF]

The marker is ``(numbers-move`` followed by ``)``, ``:`` or ``,`` in the
commit's SUBJECT: the message's first line, minus the branch names of a
default merge subject (``subject_of``). The body does not count, so quoting
it in prose does not mark a commit. There is no other waiver: the PR label ``numbers-move``
waived the pull-request run only and left main red after the merge (eighth
health check), and is not read since 0.19.3. A SQUASH merge takes the pull
request's title for its subject: the marked commits inside it are gone, so
a squashed PR that moves numbers is green as a PR and red on main unless
its title carries the marker -- merge with a merge commit.

Not judged: a range whose two ends are bit-identical is not walked, so a merge
of main into a feature branch that drops main's move passes that branch's own
push run; it fails where main is the base (the pull request, main's push).

History of the holes this closes: until 0.13.10 one marker waived the whole
range (fourth health check); 0.18.0 read only the synthetic merge on a PR;
0.18.1 let one marked commit inside a merge waive the merge; the marker was
matched anywhere in the message, ranges over ``--max-walk`` passed with a
warning, and a commit of a PR behind main was compared with main's newer
tip (all three: seventh health check, 0.18.2); merges were never judged, a
merge of main re-walked main's commits, and the label was a trap (eighth
health check, 0.19.3); the subject was read as the first paragraph and from
branch names, and a criss-cross merge was judged over one of its two merge
bases (ninth health check, 0.19.8).
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "tools"))

import fingerprint as fp  # noqa: E402

MARKER = re.compile(r"\(numbers-move[:,)]")


def git(*args: str, cwd: Path = REPO) -> str:
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout


def git_ok(*args: str, cwd: Path = REPO) -> bool:
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True).returncode == 0


def commits(base: str, head: str = "HEAD", cwd: Path = REPO, exclude: str | None = None) -> list[str]:
    """Every commit of base..head, merges included, oldest first (topological),
    minus those reachable from ``exclude``.

    On main a merged PR is one merge commit on the first-parent line: the
    commits it brings in are in the range (0.18.1 let one marked commit
    inside it waive the rest -- the fourth health check's hole again, at
    merge granularity), and so is the merge itself (0.19.3). Commits
    reachable from ``base`` are outside the range; so are those reachable
    from ``exclude`` -- a feature branch that merged main had all of main's
    commits walked again, over ``--max-walk`` after 13 (eighth health
    check)."""
    args = ["rev-list", "--reverse", "--topo-order", head, f"^{base}"] + ([f"^{exclude}"] if exclude else [])
    return git(*args, cwd=cwd).split()


def parents(sha: str, cwd: Path = REPO) -> list[str]:
    return git("rev-list", "--parents", "-n", "1", sha, cwd=cwd).split()[1:]


def merge_base(shas: list[str], cwd: Path = REPO) -> list[str]:
    """Every merge base of the commits, none for unrelated histories.

    Criss-cross histories (main merged the branch while the branch merged
    main) have two. ``git merge-base --octopus`` prints one of them, picked
    by commit date, and the three-way check over that one called git's own
    clean merge a move and passed a merge that dropped a marked move; with
    the commit dates swapped both verdicts were right (ninth health check).
    ``settle`` merges the bases first, as git's recursive strategy does."""
    r = subprocess.run(["git", "merge-base", "--all", "--octopus", *shas], cwd=cwd, capture_output=True, text=True)
    return r.stdout.split()


def tree(sha: str, cwd: Path = REPO) -> str:
    """The commit's tree: two commits with the same tree have the same
    fingerprint, so one recording serves both (a PR's head and GitHub's
    synthetic merge of an up-to-date PR; an amended message)."""
    return git("rev-parse", f"{sha}^{{tree}}", cwd=cwd).strip()


_MERGE_WORDS = frozenset({"branch", "branches", "tag", "tags", "commit", "commits", "remote-tracking", "and"})


def subject_of(message: str) -> str:
    """The text a marker is looked for in: the message's FIRST LINE, minus
    the names git and GitHub put into a merge's default subject.

    ``git log --format=%s`` is the first paragraph, not the first line: a
    message with no blank line after its title had its body read as subject
    ("Tidy the docs\\n... carries (numbers-move)" was marked -- 6320ed7's
    hole again). And "Merge branch 'fix(numbers-move)'" or "Merge pull
    request #7 from owner/fix(numbers-move)" carried the marker in a branch
    name nobody wrote as one (both: ninth health check)."""
    lines = message.splitlines()
    first = lines[0] if lines else ""
    if not first.startswith("Merge "):
        return first
    # Only the DEFAULT subject's own words are dropped, from the front, word by word; whatever follows is
    # text somebody wrote. 0.19.8 removed every quoted span and every word after from / of / into anywhere
    # in the line, and a hand-written "Merge the PLL's retune (numbers-move: x5's lanes)" lost its marker
    # between two apostrophes (tenth health check: a false red). A ref name holds no space, so a name is
    # one word: the one that starts with a quote, or follows from / of / into.
    words = first.split(" ")[1:]
    i = 0
    if len(words) >= 5 and words[:2] == ["pull", "request"] and re.fullmatch(r"#\d+", words[2]) and words[3] == "from":
        i = 5                                                                      # Merge pull request #7 from owner/branch
    elif words and "://" in words[0]:
        i = 1                                                                      # Merge <url> (git pull <url>)
    while i < len(words):
        w = words[i]
        if w in _MERGE_WORDS or w.startswith("'"):                                 # branch 'x', tags 'a', 'b' and 'c'
            i += 1
        elif w in ("of", "into") and i and i + 1 < len(words):                     # ... of <url>; ... into <branch>
            i += 2
        else:
            break
    return " ".join(["Merge", *words[i:]])


def marked(sha: str, cwd: Path = REPO) -> bool:
    """The commit's subject line carries the marker. Only the subject: a
    body that quotes the walk's own error ("... carries (numbers-move)")
    matched the whole-message search, and 6320ed7 passed as marked for it
    (seventh health check). See ``subject_of`` for what the subject is."""
    return bool(MARKER.search(subject_of(git("log", "-1", "--format=%B", sha, cwd=cwd))))


def record_at(sha: str, out: Path, repo: Path = REPO) -> dict:
    """Fingerprint of commit ``sha`` of ``repo`` with its own code: a
    worktree, an editable install of it, its own tools/fingerprint.py.
    (``--repo`` was ignored here until 0.19.8: a test that reached this
    would have added a worktree to, and reinstalled, the real checkout.)"""
    with tempfile.TemporaryDirectory(prefix="fpwalk_") as tmp:
        wt = Path(tmp) / "wt"
        git("worktree", "add", "--detach", str(wt), sha, cwd=repo)
        try:
            subprocess.run([sys.executable, "-m", "pip", "install", "-q", "--no-deps", "-e", str(wt)], check=True)
            subprocess.run([sys.executable, "tools/fingerprint.py", "record", str(out)], cwd=wt, check=True)
        finally:
            git("worktree", "remove", "--force", str(wt), cwd=repo)
            subprocess.run([sys.executable, "-m", "pip", "install", "-q", "--no-deps", "-e", str(repo)], check=True)
    return json.loads(out.read_text(encoding="utf-8"))


def flat(fingerprint: dict) -> dict[str, object]:
    """The fingerprint's leaves by path, as ``fingerprint.compare`` walks them."""
    out: dict[str, object] = {}

    def walk(path, x):
        if isinstance(x, dict):
            for k, v in x.items():
                walk(path + [str(k)], v)
        else:
            out[" / ".join(path)] = x

    walk([], fingerprint)
    return out


CONFLICT = "<the merge bases disagree>"


def three_way(a: dict, b: dict, o: dict | None) -> dict[str, object]:
    """The flat three-way merge of two fingerprints over ``o``: a value one
    side changed is that side's, a value both changed alike is theirs, a
    value they changed differently is ``CONFLICT`` (equal to no recorded
    value, so in ``moved_by`` both sides count as having changed it)."""
    a, b, o = flat(a), flat(b), flat(o) if o is not None else None
    out: dict[str, object] = {}
    for k in set(a) | set(b) | set(o or ()):
        x, y = a.get(k), b.get(k)
        if x == y:
            out[k] = x
        elif o is not None and x == o.get(k):
            out[k] = y
        elif o is not None and y == o.get(k):
            out[k] = x
        else:
            out[k] = CONFLICT
    return {k: v for k, v in out.items() if v is not None}


def moved_by(commit_fp: dict, parent_fps: list[dict], origin_fp: dict | None = None) -> list[str]:
    """The values a commit moved itself: those that differ from what its
    parents give.

    One parent: every value that differs from the parent's. A merge: the
    three-way merge of the parents' values over their merge base
    ``origin_fp`` -- where no side changed a value it must stay, where the
    sides that changed it agree it must be theirs; anything else (a value
    of the merge's own, one side's move dropped, two different moves of the
    same value) is the merge's doing. Without a merge base every side
    counts as having changed everything."""
    c, ps = flat(commit_fp), [flat(p) for p in parent_fps]
    if len(ps) == 1:
        return sorted(k for k in set(c) | set(ps[0]) if c.get(k) != ps[0].get(k))
    o = flat(origin_fp) if origin_fp is not None else None
    out = []
    for k in set(c).union(*ps, o or ()):
        vals = [p.get(k) for p in ps]
        changed = vals if o is None else [v for v in vals if v != o.get(k)]
        if not changed:
            expected = [o.get(k)]
        elif all(v == changed[0] for v in changed):
            expected = [changed[0]]
        else:
            expected = []                       # the sides disagree: whatever the merge chose is its own choice
        if c.get(k) not in expected:
            out.append(k)
    return sorted(out)


def settle(base: str, base_fp: dict, head_fp: dict, max_walk: int, recorder=record_at,
           shas: list[str] | None = None, is_marked=marked, parents_of=parents, base_of=merge_base, tree_of=tree,
           known: dict[str, dict] | None = None, excluded: str | None = None) -> tuple[bool, list[str]]:
    """``(ok, messages)`` for a range whose head may differ from its base.

    A moved range is settled commit by commit: every unmarked commit of
    ``shas`` against its OWN parents (``parents_of``), not against the
    previous commit of the list -- a PR branched from an older main has
    commits whose parent is not ``base``, and comparing them with
    ``base_fp`` charged them with what main moved since (seventh health
    check). Marked commits are not recorded. ``known`` holds fingerprints
    already recorded (the base, the checked-out head); recordings are
    shared between commits of the same tree (``tree_of``)."""
    n = len(fp.compare(base_fp, head_fp)[1])
    if n == 0:
        return True, ["fingerprint bit-identical over the range"]
    cache: dict[str, dict] = {}
    for s, f in {base: base_fp, **(known or {})}.items():
        if cache.setdefault(tree_of(s), f) != f:
            # the same code gave two fingerprints on one runner: nothing can be attributed to a commit
            return False, [f"error: {s[:7]} has the same tree as another recorded commit and a different fingerprint: "
                           "the fingerprint does not reproduce on this runner"]
    shas = commits(base) if shas is None else shas
    if not shas:
        if excluded:
            return True, [f"{n} values moved, all by commits already on {excluded}: this push brings none of its own"]
        return False, [f"error: {n} values moved and the range holds no commit to attribute them to"]
    flags = {s: is_marked(s) for s in shas}
    ups = {s: parents_of(s) for s in shas}
    todo = [s for s in shas if not flags[s]]
    if not todo:
        return True, [f"{n} values moved; every commit subject in the range carries the numbers-move marker"]
    if not any(flags.values()) and all(len(ups[s]) == 1 for s in shas):
        return False, [f"error: {n} values moved and no commit subject in the range carries the numbers-move marker"]
    if len(todo) > max_walk:
        # this passed with a warning nobody saw until the seventh health check
        return False, [f"error: {len(todo)} unmarked commits to judge exceed --max-walk {max_walk}: mark every commit "
                       "that moves numbers, or split the range"]

    def fp_of(sha):
        key = tree_of(sha)
        if key not in cache:
            fd, name = tempfile.mkstemp(suffix=".json")
            os.close(fd)
            try:
                cache[key] = recorder(sha, Path(name))
            finally:
                Path(name).unlink(missing_ok=True)       # every recording left one behind (ninth health check)
        return cache[key]

    def bases(shas_):
        found = base_of(shas_)
        return [] if not found else [found] if isinstance(found, str) else list(found)

    def origin_of(shas_, depth=0):
        """The fingerprint the parents are merged over: their merge base's;
        with two merge bases the merge of those two over THEIR merge base
        (git's recursive strategy builds the same virtual ancestor); None
        for unrelated histories and for anything deeper, where every side
        counts as having changed everything (the merge says so or fails)."""
        found = bases(shas_)
        if len(found) == 1:
            return fp_of(found[0])
        if len(found) == 2 and depth < 4:
            return three_way(fp_of(found[0]), fp_of(found[1]), origin_of(found, depth + 1))
        return None

    msgs, bad = [f"{s[:7]} marked: not judged" for s in shas if flags[s]], False
    for s in todo:
        merge = len(ups[s]) > 1
        if not ups[s]:
            msgs.append(f"{s[:7]} unmarked: a root commit, nothing to compare it with")
            continue
        moved = moved_by(fp_of(s), [fp_of(p) for p in ups[s]], origin_of(ups[s]) if merge else None)
        what = "merge" if merge else "unmarked"
        against = "the three-way merge of its parents" if merge else "its parent"
        msgs.append(f"{s[:7]} {what}: {len(moved)} values moved against {against}")
        if moved:
            bad = True
            shown = ", ".join(moved[:3]) + (f" and {len(moved) - 3} more" if len(moved) > 3 else "")
            hint = ""
            if merge:
                hint = (" (a merge that changes a value itself, drops one side's move or joins two moves of the "
                        "same value says so in its subject)")
                n_bases = len(bases(ups[s]))
                if n_bases != 1 and origin_of(ups[s]) is None:
                    # only a docstring said this until 0.20.3: git's own clean merge fails here too
                    hint = (f" (its parents have {n_bases or 'no'} merge bases: every side counts as having changed "
                            "everything, so this merge says so in its subject whatever it did)")
            msgs.append(f"error: {s[:7]} moved {len(moved)} values without the numbers-move marker in its subject"
                        + hint + f": {shown}")
    return not bad, msgs


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--base", required=True, help="an ancestor of --head (tools/fingerprint_base.py picks it)")
    ap.add_argument("--base-json", type=Path, required=True)
    ap.add_argument("--head-json", type=Path, required=True, help="the fingerprint of the checked-out HEAD")
    ap.add_argument("--exclude", default=None, help="a ref whose commits are not this range's to answer for "
                                                    "(origin/main on every branch but main)")
    ap.add_argument("--max-walk", type=int, default=12)
    ap.add_argument("--head", default="HEAD", help="the range's last commit (default: the checkout; on a PR GitHub's "
                                                   "synthetic merge, judged as a merge)")
    ap.add_argument("--repo", type=Path, default=REPO, help=argparse.SUPPRESS)       # tests
    a = ap.parse_args(argv)
    cwd = a.repo
    base_fp, head_fp = json.loads(a.base_json.read_text()), json.loads(a.head_json.read_text())
    checkout = git("rev-parse", "HEAD", cwd=cwd).strip()
    base = git("rev-parse", a.base, cwd=cwd).strip()
    head = git("rev-parse", a.head, cwd=cwd).strip()
    if not git_ok("merge-base", "--is-ancestor", base, head, cwd=cwd):
        # comparing two ends that are not on one line judged nothing: an amended
        # commit force-pushed over itself read as "bit-identical" (eighth health check)
        print(f"::error::error: the base {base[:7]} is not an ancestor of the head {head[:7]}: after a force-push the "
              "base is a merge base (tools/fingerprint_base.py)")
        return 1
    if a.exclude and not git_ok("rev-parse", "--verify", "--quiet", f"{a.exclude}^{{commit}}", cwd=cwd):
        print(f"::error::error: --exclude {a.exclude} does not name a commit here")
        return 1
    ok, msgs = settle(base, base_fp, head_fp, a.max_walk, recorder=lambda s, o: record_at(s, o, cwd),
                      shas=commits(base, head, cwd=cwd, exclude=a.exclude),
                      is_marked=lambda s: marked(s, cwd=cwd), parents_of=lambda s: parents(s, cwd=cwd),
                      base_of=lambda ps: merge_base(ps, cwd=cwd), tree_of=lambda s: tree(s, cwd=cwd),
                      known={checkout: head_fp}, excluded=a.exclude)
    for m in msgs:
        print(("::error::" + m) if m.startswith("error") else m)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
