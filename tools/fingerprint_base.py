"""Which commit is a CI run's fingerprint compared with?

The fingerprint job records the checked-out head and one base and hands both
to ``tools/fingerprint_walk.py``. The base must be an ANCESTOR of the head
(two ends that are not on one line prove nothing), and the range between
them is what this run answers for:

- pull request: the PR's base commit;
- push, the previous head an ancestor of the new one: the previous head --
  if the fingerprint job JUDGED it (below). If not, the nearest first-parent
  ancestor it judged; on a branch the walk ends at main and the branch is
  judged afresh from its merge base;
- push after a force-push (the previous head is not an ancestor, or cannot
  be fetched): on main the merge base of the old and the new head -- or the
  nearest judged ancestor of it -- so every rewritten commit is in the range;
  on any other branch the branch is judged afresh from its merge base with
  main;
- first push of a branch (no previous head): the merge base with main; a
  branch that holds no commit of its own compares its head with the head's
  first parent (on main: the nearest judged commit from there back);
- no base at all: an error, never a skip.

On every branch but main the commits already on ``origin/main`` are not the
push's to answer for (``exclude``): main's own runs judged them.

JUDGED (``verdict_from_github``, with ``--slug``): a push run of THIS branch
on that commit whose fingerprint job reached its compare step, green or red.
Not a verdict: no run at all (GitHub starts none for a push whose head commit
carries the skip-ci tag), a run still on its way (it may yet be cancelled), a
cancelled run, a job that failed before it compared anything (install,
recording), a run of another branch or a manual run on the same commit (its
range was a different one, possibly empty). When GitHub cannot be asked, or
nothing within ``MAX_BACK`` commits was judged: on main an error (re-run the
job), on a branch the branch is judged afresh from its merge base with main.

History: until 0.19.2 this was shell in ``ci.yml`` with no test, and two
paths were wrong (eighth health check: after a force-push the old head was
the base, so an unmarked commit that moved numbers went green once amended
and pushed over itself; going back to the parent went red with no commit to
mark). 0.19.8 asked GitHub whether the previous head was judged (ninth). The
question was too loose (tenth health check, 0.20.3): any check run named
``fingerprint`` on the commit counted -- another branch's, a manual run's, one
in progress, one that died installing -- the force-push path never asked, and
both ways out ("could not ask", "nothing within 50 commits") passed with a
warning.

    python tools/fingerprint_base.py --event push --before SHA --ref refs/heads/x --github-output "$GITHUB_OUTPUT"
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import quote

REPO = Path(__file__).resolve().parent.parent
ZERO = "0" * 40
MAIN_REF = "refs/heads/main"
HEADS = "refs/heads/"


class NoBase(Exception):
    pass


def _run(*args: str, cwd: Path) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True)


def _sha(rev: str, cwd: Path) -> str | None:
    r = _run("rev-parse", "--verify", "--quiet", f"{rev}^{{commit}}", cwd=cwd)
    return r.stdout.strip() or None


def _merge_base(a: str, b: str, cwd: Path) -> str | None:
    return _run("merge-base", a, b, cwd=cwd).stdout.strip() or None


MAX_BACK = 50
VERDICTS = ("success", "failure")
WORKFLOW, JOB, STEP = "ci.yml", "fingerprint", "Compare"        # tests/test_fingerprint.py holds ci.yml to these


def _gh_api(path: str, tries: int = 3, pause: float = 2.0):
    """``gh api <path>`` as parsed JSON; None when GitHub cannot be asked (no
    ``gh``, no token, no permission, no network) after ``tries`` attempts."""
    for k in range(tries):
        try:
            r = subprocess.run(["gh", "api", path], capture_output=True, text=True, timeout=60)
        except OSError:
            return None                                          # no gh here: asking again will not find one
        except subprocess.TimeoutExpired:
            r = None
        if r is not None and r.returncode == 0:
            try:
                return json.loads(r.stdout)
            except ValueError:
                pass
        if k + 1 < tries:
            time.sleep(pause * (k + 1))
    return None


def verdict_from_github(repo: str, branch: str, workflow: str = WORKFLOW, job: str = JOB, step: str = STEP, api=_gh_api):
    """``judged(sha)`` for ``pick``: did the fingerprint job judge the range
    that ended at this commit of ``branch``? True / False, None when GitHub
    cannot be asked. ``judged.why[sha]`` says why not.

    True needs all of: a run of ``workflow`` for a PUSH of THIS branch at
    this commit, its ``job`` (latest attempt), and that job's ``step``
    concluded as success or failure -- the step that compares. The first
    version (0.19.8) asked for any check run named ``fingerprint`` on the
    commit and took "on its way" and every failure for a verdict (tenth
    health check): a manual run (it compares the head with its first parent
    only), a run of another branch pointing at the same commit (its range
    was empty), a run later cancelled and a job that died in ``pip install``
    all passed for main's verdict, and the commits of the range they never
    compared were never judged. A red compare step IS a verdict: the range
    was judged and the red stays on that commit; if it did not count, one
    unmarked move on main would keep every later push red."""
    why: dict[str, str] = {}

    def judged(sha: str) -> bool | None:
        runs = api(f"repos/{repo}/actions/workflows/{workflow}/runs?head_sha={sha}&event=push"
                   f"&branch={quote(branch, safe='')}&per_page=100")
        if not isinstance(runs, dict):
            why[sha] = "GitHub did not answer"
            return None
        seen = []
        for run in runs.get("workflow_runs") or []:
            # the query filters; what it returns is checked all the same
            if (run.get("head_sha"), run.get("event"), run.get("head_branch")) != (sha, "push", branch):
                continue
            jobs = api(f"repos/{repo}/actions/runs/{run.get('id')}/jobs?filter=latest&per_page=100")
            if not isinstance(jobs, dict):
                why[sha] = "GitHub did not answer"
                return None
            mine = [j for j in jobs.get("jobs") or [] if j.get("name") == job]
            if not mine:
                seen.append(f"its push run has no {job} job yet" if run.get("status") != "completed"
                            else f"its push run ended ({run.get('conclusion')}) without a {job} job")
            for j in mine:
                steps = j.get("steps") or []
                if any(s.get("name") == step and s.get("conclusion") in VERDICTS for s in steps):
                    return True
                if j.get("status") != "completed":
                    seen.append("its push run has not finished (re-run this job once it has, if the range is too wide)")
                    continue
                failed = next((s.get("name") for s in steps if s.get("conclusion") == "failure"), None)
                seen.append(f"its {job} job failed at \"{failed}\", before \"{step}\"" if failed
                            else f"its {job} job ended ({j.get('conclusion')}) before \"{step}\"")
        why[sha] = seen[-1] if seen else f"no push run of {branch} on it: a skip-ci push, or a commit that was never this branch's head"
        return False

    judged.why = why
    return judged


def _last_judged(start: str, cwd: Path, judged, stop: str | None) -> tuple[str | None, int, str]:
    """From ``start`` back along first parents to the nearest commit the
    fingerprint job judged: ``(sha, commits stepped over, why it stopped)``.
    ``sha`` is None unless the walk stopped for ``"found"``: it reached
    ``stop`` (``"main"``, on a branch) or a root (``"root"``), GitHub could
    not be asked (``"unknown"``), or nothing was found within ``MAX_BACK``
    (``"limit"``)."""
    sha = start
    for n in range(MAX_BACK):
        if stop is not None and _run("merge-base", "--is-ancestor", sha, stop, cwd=cwd).returncode == 0:
            return None, n, "main"
        v = judged(sha)
        if v is None:
            return None, n, "unknown"
        if v:
            return sha, n, "found"
        parent = _sha(f"{sha}^", cwd)
        if parent is None:
            return None, n, "root"
        sha = parent
    return None, MAX_BACK, "limit"


def pick(event: str, before: str = "", pr_base: str = "", ref: str = "", cwd: Path = REPO, main: str = "origin/main",
         fetch: bool = True, judged=None) -> tuple[str, str | None, list[str]]:
    """``(base sha, exclude ref or None, notes)``; raises ``NoBase``.

    ``judged(sha)`` says whether the fingerprint job judged the range that
    ended at a commit (``verdict_from_github``). A push's base is a commit
    that was judged: the range of a push nobody judged is folded into this
    one (ninth health check: an unmarked commit that moved numbers, pushed
    with the skip-ci tag, was never judged -- the next push started from its
    head and read "bit-identical"). Without ``judged`` nothing is asked."""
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
    afresh = f"the branch is judged afresh from its merge base with {main}"

    def settled(start: str, what: str) -> str | None:
        """``start`` if it was judged, else the nearest first-parent ancestor
        that was. None on a branch whose walk ended at main or could not be
        finished: the caller judges the branch afresh. On main a walk that
        cannot be finished is an error -- both ways out passed with a
        warning until 0.20.3, one of them after the tool had already learnt
        that the previous head was not judged (tenth health check)."""
        if judged is None:
            return start
        sha, n, end = _last_judged(start, cwd, judged, exclude)
        reason = getattr(judged, "why", {}).get(start, "no push run of this branch judged it")
        if end == "found":
            if n:
                notes.append(f"{what} {start[:7]} has no fingerprint verdict ({reason}); comparing with {sha[:7]}, the "
                             f"nearest commit that has one -- the {n} commit(s) in between are in the range")
            return sha
        if end == "main":
            if n:
                notes.append(f"{what} {start[:7]} has no fingerprint verdict ({reason}) and neither has any commit of "
                             f"this branch before it; comparing with the merge base with {main}: {afresh}")
            return None
        problem = {"unknown": f"could not ask GitHub whether {what} {start[:7]} was judged",
                   "limit": f"no fingerprint verdict on {what} {start[:7]} or its {MAX_BACK - 1} first-parent ancestors",
                   "root": f"no commit from {what} {start[:7]} back to the root has a fingerprint verdict"}[end]
        if on_main or end == "root":
            raise NoBase(problem + (": re-run this job" if end == "unknown" else
                                    ": re-run the push run of one of them, so that it has one" if end == "limit" else ""))
        notes.append(f"warning: {problem}; {afresh}")
        return None

    before = "" if before == ZERO else before.strip()
    if before:
        old = _sha(before, cwd)
        if old is None and fetch and _run("fetch", "--no-tags", "origin", before, cwd=cwd).returncode == 0:
            old = _sha(before, cwd)
        if old is not None and _run("merge-base", "--is-ancestor", old, head, cwd=cwd).returncode == 0:
            sha = settled(old, "the previous head")
            if sha is not None:
                return sha, exclude, notes
            # on a branch, no verdict back to main: judged afresh from the merge base with main, below
        elif on_main:
            # a force-push: the previous head is not on the new head's line (or is gone)
            sha = _merge_base(old, head, cwd) if old is not None else None
            if sha is None:
                raise NoBase(f"main was force-pushed and its previous head {before[:7]} "
                             + ("shares no history with the new one" if old is not None else "cannot be fetched"))
            notes.append(f"force-push to main: comparing with {sha[:7]}, the merge base of the previous head "
                         f"{before[:7]} and the new one -- every rewritten commit is in the range")
            return settled(sha, "that merge base"), None, notes
        else:
            notes.append(f"force-push: the previous head {before[:7]} is not an ancestor of the new one; {afresh}")
    sha = _merge_base(head, main, cwd)
    if sha is None:
        raise NoBase(f"HEAD shares no history with {main}")
    if sha == head:
        # the branch holds no commit of its own (it points into main's history)
        first = _sha("HEAD^", cwd)
        if first is None:
            raise NoBase("HEAD is a root commit: nothing to compare it with")
        notes.append(f"no commit of this branch's own; comparing the head with its first parent {first[:7]}")
        return (settled(first, "the head's first parent") if on_main else first), exclude, notes
    if not before:
        notes.append(f"no previous head for this push; comparing with {sha[:7]}, the merge base with {main}")
    return (settled(sha, "that merge base") if on_main else sha), exclude, notes


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--event", required=True, help="github.event_name")
    ap.add_argument("--before", default="", help="github.event.before (a push's previous head)")
    ap.add_argument("--pr-base", default="", help="github.event.pull_request.base.sha")
    ap.add_argument("--ref", default="", help="github.ref")
    ap.add_argument("--github-output", type=Path, default=None, help="append sha= and exclude= here")
    ap.add_argument("--slug", default="", help="owner/name (GITHUB_REPOSITORY): ask GitHub whether a push's previous "
                                               "head was judged (needs gh and a token with actions: read)")
    ap.add_argument("--workflow", default=WORKFLOW, help=f"the workflow file whose push runs count (default: {WORKFLOW})")
    ap.add_argument("--check", default=JOB, help=f"the job whose verdict counts (default: {JOB})")
    ap.add_argument("--step", default=STEP, help=f"the step of that job that compares (default: {STEP})")
    ap.add_argument("--repo", type=Path, default=REPO, help=argparse.SUPPRESS)       # tests
    a = ap.parse_args(argv)
    branch = a.ref[len(HEADS):] if a.ref.startswith(HEADS) else ""
    judged = None
    if a.slug and a.event != "pull_request":
        if not branch:
            print(f"::error::--slug needs --ref to name a branch ({HEADS}...), got {a.ref or '(nothing)'}")
            return 1
        judged = verdict_from_github(a.slug, branch, a.workflow, a.check, a.step)
    try:
        sha, exclude, notes = pick(a.event, a.before, a.pr_base, a.ref, cwd=a.repo, judged=judged)
    except NoBase as e:
        print(f"::error::no base to compare the fingerprint with: {e}")
        return 1
    for n in notes:
        print(f"::warning::{n[9:]}" if n.startswith("warning: ") else f"::notice::{n}")
    print(f"base {sha}" + (f", not answering for commits on {exclude}" if exclude else ""))
    if a.github_output is not None:
        with a.github_output.open("a", encoding="utf-8") as f:
            f.write(f"sha={sha}\nexclude={exclude or ''}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
