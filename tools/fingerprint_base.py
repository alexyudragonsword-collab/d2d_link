"""Which commit is a CI run's fingerprint compared with?

The fingerprint job records the checked-out head and one base and hands both
to ``tools/fingerprint_walk.py``. The base must be an ANCESTOR of the head
(two ends that are not on one line prove nothing), and the range between
them is what this run answers for:

- pull request: the PR's base commit;
- push, the previous head an ancestor of the new one: the previous head;
- push after a force-push (the previous head is not an ancestor, or cannot
  be fetched): on main the merge base of the old and the new head, so every
  rewritten commit is in the range; on any other branch the branch is judged
  afresh from its merge base with main;
- first push of a branch (no previous head): the merge base with main; a
  branch that holds no commit of its own compares its head with the head's
  first parent;
- no base at all: an error, never a skip.

On every branch but main the commits already on ``origin/main`` are not the
push's to answer for (``exclude``): main's own runs judged them.

Until 0.19.2 this was shell in ``ci.yml`` with no test. Two of its paths were
wrong (eighth health check): after a force-push the old head was the base, so
an unmarked commit that moved numbers went green once amended and pushed over
itself (both ends had the same fingerprint), and going back to the parent
commit went red with no commit to mark.

    python tools/fingerprint_base.py --event push --before SHA --ref refs/heads/x --github-output "$GITHUB_OUTPUT"
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
ZERO = "0" * 40
MAIN_REF = "refs/heads/main"


class NoBase(Exception):
    pass


def _run(*args: str, cwd: Path) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True)


def _sha(rev: str, cwd: Path) -> str | None:
    r = _run("rev-parse", "--verify", "--quiet", f"{rev}^{{commit}}", cwd=cwd)
    return r.stdout.strip() or None


def _merge_base(a: str, b: str, cwd: Path) -> str | None:
    return _run("merge-base", a, b, cwd=cwd).stdout.strip() or None


def pick(event: str, before: str = "", pr_base: str = "", ref: str = "", cwd: Path = REPO, main: str = "origin/main",
         fetch: bool = True) -> tuple[str, str | None, list[str]]:
    """``(base sha, exclude ref or None, notes)``; raises ``NoBase``."""
    head = _sha("HEAD", cwd)
    if head is None:
        raise NoBase("no HEAD to compare")
    if event == "pull_request":
        sha = _sha(pr_base, cwd) if pr_base else None
        if sha is None:
            raise NoBase(f"the pull request's base {pr_base or '(none given)'} is not a commit here")
        return sha, None, []
    on_main = ref == MAIN_REF
    exclude = None if on_main else main
    if not on_main and _sha(main, cwd) is None:
        raise NoBase(f"{main} is not a commit here: the commits already on main cannot be told from this branch's own")
    notes: list[str] = []
    before = "" if before == ZERO else before.strip()
    if before:
        old = _sha(before, cwd)
        if old is None and fetch and _run("fetch", "--no-tags", "origin", before, cwd=cwd).returncode == 0:
            old = _sha(before, cwd)
        if old is not None and _run("merge-base", "--is-ancestor", old, head, cwd=cwd).returncode == 0:
            return old, exclude, notes
        # a force-push: the previous head is not on the new head's line (or is gone)
        if on_main:
            sha = _merge_base(old, head, cwd) if old is not None else None
            if sha is None:
                raise NoBase(f"main was force-pushed and its previous head {before[:7]} "
                             + ("shares no history with the new one" if old is not None else "cannot be fetched"))
            notes.append(f"force-push to main: comparing with {sha[:7]}, the merge base of the previous head "
                         f"{before[:7]} and the new one -- every rewritten commit is in the range")
            return sha, None, notes
        notes.append(f"force-push: the previous head {before[:7]} is not an ancestor of the new one; the branch is "
                     f"judged afresh from its merge base with {main}")
    sha = _merge_base(head, main, cwd)
    if sha is None:
        raise NoBase(f"HEAD shares no history with {main}")
    if sha == head:
        # the branch holds no commit of its own (it points into main's history)
        first = _sha("HEAD^", cwd)
        if first is None:
            raise NoBase("HEAD is a root commit: nothing to compare it with")
        notes.append(f"no commit of this branch's own; comparing the head with its first parent {first[:7]}")
        return first, exclude, notes
    if not before:
        notes.append(f"no previous head for this push; comparing with {sha[:7]}, the merge base with {main}")
    return sha, exclude, notes


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--event", required=True, help="github.event_name")
    ap.add_argument("--before", default="", help="github.event.before (a push's previous head)")
    ap.add_argument("--pr-base", default="", help="github.event.pull_request.base.sha")
    ap.add_argument("--ref", default="", help="github.ref")
    ap.add_argument("--github-output", type=Path, default=None, help="append sha= and exclude= here")
    ap.add_argument("--repo", type=Path, default=REPO, help=argparse.SUPPRESS)       # tests
    a = ap.parse_args(argv)
    try:
        sha, exclude, notes = pick(a.event, a.before, a.pr_base, a.ref, cwd=a.repo)
    except NoBase as e:
        print(f"::error::no base to compare the fingerprint with: {e}")
        return 1
    for n in notes:
        print(f"::notice::{n}")
    print(f"base {sha}" + (f", not answering for commits on {exclude}" if exclude else ""))
    if a.github_output is not None:
        with a.github_output.open("a", encoding="utf-8") as f:
            f.write(f"sha={sha}\nexclude={exclude or ''}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
