"""Run the example scripts end to end, small enough for CI.

Adapted from Halo_Serdes tools/run_examples.py (package path re-homed).

``tests/test_examples.py`` only checks that each example compiles and
that what it imports exists. That misses everything that happens at run
time: a renamed config field, a changed result key, a shape that no longer
lines up, a plot call on an array that became None. This runs them.

``--smoke`` (what CI runs) caps every ``SimConfig.n_symbols`` an example
asks for at ``--cap`` symbols, in the child process only: the library stays
as it is, the examples stay as the documentation shows them, and the numbers
they print are meaningless -- the run is checking that the code paths work,
not what they compute. Without ``--smoke`` the examples run at their own
sizes (slow; the numbers the docs quote).

Each example runs in its own interpreter with a non-interactive matplotlib
backend and writes its figures where it always does (``examples/output``,
ignored by git). An example that needs an optional extra that is not
installed (``scikit-rf`` or ``matplotlib``) is reported as skipped, not failed.

    python tools/run_examples.py --smoke                  # all of them
    python tools/run_examples.py --smoke 05 07            # by number prefix
    python tools/run_examples.py --jobs 3 --save out/     # full size, outputs kept

``--save DIR`` keeps each example's stdout as ``DIR/<name>.txt``: the numbers
the docs quote come from these, so a full-size run is only useful if what it
printed can be compared with the docs (and with the previous full-size run,
by ``diff``) afterwards. ``--jobs N`` runs N examples at once.
"""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
EXAMPLES = REPO / "examples"

#: missing modules that make an example a skip rather than a failure: the
#: optional backends (not in any extra CI installs, or the [pll] / [fec] ones)
OPTIONAL = ("skrf", "matplotlib")

# The child: cap n_symbols at every SimConfig construction (dataclasses.replace
# and load_config build it through __init__ as well), then run the example as
# __main__ from its own directory, as a user would.
_CHILD = r"""
import runpy, sys
cap = int(sys.argv[2])
if cap > 0:
    from d2d_link.config import schema
    _init = schema.SimConfig.__init__
    def _capped(self, *args, **kw):
        if args:
            args = (min(int(args[0]), cap),) + args[1:]
        elif "n_symbols" in kw:
            kw["n_symbols"] = min(int(kw["n_symbols"]), cap)
        else:
            kw["n_symbols"] = min(schema.SimConfig.__dataclass_fields__["n_symbols"].default, cap)
        _init(self, *args, **kw)
    schema.SimConfig.__init__ = _capped
sys.argv = [sys.argv[1]]
runpy.run_path(sys.argv[0], run_name="__main__")
"""


_NO_MODULE = re.compile(r"ModuleNotFoundError: No module named '([\w.]+)'")


def _missing_optional(stderr: str) -> str | None:
    """The optional package whose absence ended the run, else None. Only a
    ``No module named`` for the package itself (or one of its submodules)
    counts: an ImportError from inside an installed matplotlib is a failure,
    not a skip (third health check)."""
    for line in stderr.splitlines()[::-1]:
        m = _NO_MODULE.search(line)
        if m and m.group(1).split(".")[0] in OPTIONAL:
            return m.group(1).split(".")[0]
    return None


def _one(p: Path, cap: int, timeout: float, env: dict, save: Path | None):
    """Run one example in its own interpreter: (exit code, stderr, seconds)."""
    t0 = time.time()
    try:
        r = subprocess.run([sys.executable, "-c", _CHILD, str(p), str(cap)],
                           cwd=EXAMPLES, env=env, capture_output=True, text=True,
                           timeout=timeout)
        code, out, err = r.returncode, r.stdout, r.stderr
    except subprocess.TimeoutExpired as exc:
        code, out, err = -1, exc.stdout or "", f"timed out after {timeout:.0f} s\n{exc.stderr or ''}"
    if save is not None:
        (save / f"{p.stem}.txt").write_text(out if isinstance(out, str) else out.decode())
    return code, err, time.time() - t0


def run(paths: list[Path], cap: int, timeout: float, jobs: int = 1,
        save: Path | None = None, fail_on_skip: bool = False) -> int:
    env = dict(os.environ, MPLBACKEND="Agg",
               PYTHONPATH=os.pathsep.join(filter(None, [str(REPO / "src"),
                                                        os.environ.get("PYTHONPATH")])))
    # the examples whose cost is not in n_symbols (the sensitivity reruns of
    # example 13, the bisections of 14) read this and run a subset under
    # --smoke; their full-size output is unchanged (0.14.8)
    env["D2D_LINK_SMOKE"] = "1" if cap > 0 else "0"
    if save is not None:
        save.mkdir(parents=True, exist_ok=True)
    failed, skipped = [], []
    with ThreadPoolExecutor(max_workers=max(jobs, 1)) as pool:
        # results come back in the examples' order whatever finishes first
        results = pool.map(lambda p: _one(p, cap, timeout, env, save), paths)
        for p, (code, err, dt) in zip(paths, results):
            _report(p, code, err, dt, failed, skipped)
    # a skipped example did not run: two examples without their backend used to read "2 of 2 examples ran",
    # exit 0 (ninth health check). Where every backend is installed (CI) a skip is a broken install
    print(f"\n{len(paths) - len(failed) - len(skipped)} of {len(paths)} examples ran"
          + (f"; skipped: {', '.join(skipped)}" if skipped else "")
          + (f"; failed: {', '.join(failed)}" if failed else ""))
    if skipped and fail_on_skip:
        print("--fail-on-skip: an optional backend is missing where all of them should be installed", file=sys.stderr)
    return 1 if failed or (skipped and fail_on_skip) else 0


def _report(p: Path, code: int, err: str, dt: float, failed: list, skipped: list) -> None:
    """One line per example; the tail of stderr for a failure."""
    if code == 0:
        print(f"ok    {p.name:<32} {dt:6.1f} s", flush=True)
        return
    opt = _missing_optional(err)
    if opt is not None:
        print(f"skip  {p.name:<32} {dt:6.1f} s  (optional backend '{opt}' not installed)",
              flush=True)
        skipped.append(p.name)
        return
    failed.append(p.name)
    print(f"FAIL  {p.name:<32} {dt:6.1f} s", flush=True)
    print("\n".join("      " + ln for ln in err.strip().splitlines()[-25:]), flush=True)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("only", nargs="*", help="number prefixes to run (default: all)")
    ap.add_argument("--smoke", action="store_true", help="cap n_symbols (see --cap)")
    ap.add_argument("--cap", type=int, default=20_000, help="n_symbols cap with --smoke")
    ap.add_argument("--timeout", type=float, default=2400.0, help="seconds per example (the x64 module and the rate sweep take ~15 min)")
    ap.add_argument("--jobs", type=int, default=1, help="examples run at once")
    ap.add_argument("--save", type=Path, default=None,
                    help="directory to keep each example's stdout in (<name>.txt)")
    ap.add_argument("--fail-on-skip", action="store_true",
                    help="exit 1 when an example is skipped for a missing optional backend (CI installs them all)")
    a = ap.parse_args(argv)
    paths = sorted(EXAMPLES.glob("[0-9][0-9]_*.py"))
    if a.only:
        paths = [p for p in paths if any(p.name.startswith(o) for o in a.only)]
    if not paths:
        # "--smoke 99" ran nothing and exited 0 (eighth health check)
        print(f"no example matches {' '.join(a.only) or '[0-9][0-9]_*.py'} in {EXAMPLES}", file=sys.stderr)
        return 2
    return run(paths, a.cap if a.smoke else 0, a.timeout, a.jobs, a.save, a.fail_on_skip)


if __name__ == "__main__":
    sys.exit(main())
