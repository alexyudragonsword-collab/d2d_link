"""Which commit of a push moved the numbers -- and did it say so?

The CI fingerprint job compares the range's base with its head. A range whose
fingerprint moved is settled here:

- no commit marked (and no PR label): fail;
- every commit marked: pass -- nothing to attribute;
- some marked: record the fingerprint of every commit and of its parent
  (each in a worktree with its own code) and compare each commit with its
  OWN parent. An unmarked commit whose fingerprint differs from its parent's
  fails, named. A mixed range longer than ``--max-walk`` commits fails: mark
  every commit that moves numbers, or split the range.

The range is every non-merge commit of ``base..head``: merges are not judged,
the commits they bring in are. On a pull request CI checks out GitHub's
synthetic merge and passes the PR's head as ``--head``; on main a merged PR is
one merge commit whose PR commits are judged one by one.

    python tools/fingerprint_walk.py --base SHA --base-json base.json --head-json head.json [--head SHA]

The marker is ``(numbers-move`` followed by ``)``, ``:`` or ``,`` in the
commit's SUBJECT line; the body does not count, so quoting it in prose does
not mark a commit.

History of the holes this closes: until 0.13.10 one marker waived the whole
range (fourth health check); 0.18.0 read only the synthetic merge on a PR;
0.18.1 let one marked commit inside a merge waive the merge; the marker was
matched anywhere in the message, ranges over ``--max-walk`` passed with a
warning, and a commit of a PR behind main was compared with main's newer
tip (all three: seventh health check, 0.18.2).
"""

from __future__ import annotations

import argparse
import json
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


def commits(base: str, head: str = "HEAD", cwd: Path = REPO) -> list[str]:
    """Every non-merge commit of base..head, oldest first (topological).

    Merges are not judged themselves; the commits they bring in are. On main
    a merged PR is one merge commit on the first-parent line, and 0.18.1
    let any one marked commit inside it waive the rest -- the fourth health
    check's hole again, at merge granularity (seventh health check). Commits
    reachable from ``base`` (main's own history merged into a PR branch) are
    outside the range."""
    return git("rev-list", "--reverse", "--topo-order", "--no-merges", f"{base}..{head}", cwd=cwd).split()


def parent(sha: str, cwd: Path = REPO) -> str:
    return git("rev-parse", f"{sha}^", cwd=cwd).strip()


def marked(sha: str, cwd: Path = REPO) -> bool:
    """The commit's subject line carries the marker. Only the subject: a
    body that quotes the walk's own error ("... carries (numbers-move)")
    matched the whole-message search, and 6320ed7 passed as marked for it
    (seventh health check)."""
    subject = git("log", "-1", "--format=%s", sha, cwd=cwd)
    return bool(MARKER.search(subject))


def record_at(sha: str, out: Path) -> dict:
    """Fingerprint of commit ``sha`` with its own code: a worktree, an
    editable install of it, its own tools/fingerprint.py."""
    with tempfile.TemporaryDirectory(prefix="fpwalk_") as tmp:
        wt = Path(tmp) / "wt"
        git("worktree", "add", "--detach", str(wt), sha)
        try:
            subprocess.run([sys.executable, "-m", "pip", "install", "-q", "--no-deps", "-e", str(wt)], check=True)
            subprocess.run([sys.executable, "tools/fingerprint.py", "record", str(out)], cwd=wt, check=True)
        finally:
            git("worktree", "remove", "--force", str(wt))
            subprocess.run([sys.executable, "-m", "pip", "install", "-q", "--no-deps", "-e", str(REPO)], check=True)
    return json.loads(out.read_text(encoding="utf-8"))


def settle(base: str, base_fp: dict, head_fp: dict, labels: list[str], max_walk: int, recorder=record_at,
           shas: list[str] | None = None, is_marked=marked, parent_of=parent,
           known: dict[str, dict] | None = None) -> tuple[bool, list[str]]:
    """``(ok, messages)`` for a range whose head may differ from its base.

    Mixed ranges are settled commit by commit, each against its OWN parent
    (``parent_of``), not against the previous commit of the list: a PR
    branched from an older main has commits whose parent is not ``base``,
    and comparing them with ``base_fp`` charged them with what main moved
    since (seventh health check). ``known`` holds fingerprints already
    recorded (the base, the checked-out head) so they are not recorded
    again."""
    n = len(fp.compare(base_fp, head_fp)[1])
    if n == 0:
        return True, ["fingerprint bit-identical over the range"]
    if "numbers-move" in labels:
        return True, [f"{n} values moved; the PR carries the numbers-move label"]
    shas = commits(base) if shas is None else shas
    if not shas:
        return False, [f"error: {n} values moved and the range holds no commit to attribute them to"]
    flags = {s: is_marked(s) for s in shas}
    if not any(flags.values()):
        return False, [f"error: {n} values moved and no commit subject in the range carries the numbers-move marker"]
    if all(flags.values()):
        return True, [f"{n} values moved; every commit subject in the range carries the numbers-move marker"]
    if len(shas) > max_walk:
        # this passed with a warning nobody saw until the seventh health check
        return False, [f"error: {len(shas)} commits, some unmarked, exceed --max-walk {max_walk}: mark every commit "
                       "that moves numbers, or split the range"]
    cache = {base: base_fp, **(known or {})}

    def fp_of(sha):
        if sha not in cache:
            cache[sha] = recorder(sha, Path(tempfile.mkstemp(suffix=".json")[1]))
        return cache[sha]

    msgs, bad = [], False
    for s in shas:
        k = len(fp.compare(fp_of(parent_of(s)), fp_of(s))[1])
        state = "marked" if flags[s] else "unmarked"
        msgs.append(f"{s[:7]} {state}: {k} values moved against its parent")
        if k and not flags[s]:
            bad = True
            msgs.append(f"error: {s[:7]} moved {k} values without the numbers-move marker in its subject")
    return not bad, msgs


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--base", required=True)
    ap.add_argument("--base-json", type=Path, required=True)
    ap.add_argument("--head-json", type=Path, required=True, help="the fingerprint of the checked-out HEAD")
    ap.add_argument("--labels", default="[]", help="the PR's labels as JSON (empty, or null, on a push)")
    ap.add_argument("--max-walk", type=int, default=12)
    ap.add_argument("--head", default="HEAD", help="the range's last commit: on a PR its head commit, not the "
                                                   "synthetic merge CI checks out")
    ap.add_argument("--repo", type=Path, default=REPO, help=argparse.SUPPRESS)       # tests
    a = ap.parse_args(argv)
    labels = json.loads(a.labels or "[]") or []
    base_fp, head_fp = json.loads(a.base_json.read_text()), json.loads(a.head_json.read_text())
    checkout = git("rev-parse", "HEAD", cwd=a.repo).strip()
    base = git("rev-parse", a.base, cwd=a.repo).strip()
    ok, msgs = settle(base, base_fp, head_fp, labels, a.max_walk, shas=commits(base, a.head, cwd=a.repo),
                      is_marked=lambda s: marked(s, cwd=a.repo), parent_of=lambda s: parent(s, cwd=a.repo),
                      known={checkout: head_fp})
    for m in msgs:
        print(("::error::" + m) if m.startswith("error") else m)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
