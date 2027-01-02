"""Vendor drift: the vendored tree matches the pinned upstream commits.

Runs the real ``tools/vendor_check.py``. Skips when the sibling checkouts are
absent (a bare checkout still passes); the ``vendor-drift`` CI job checks them
out at the pinned SHAs and passes ``--strict --fail-on-skip`` so there a skip
is red. Adapted from Halo_Serdes tests/test_vendor_check.py.
"""
import importlib.util
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("vendor_check", REPO / "tools" / "vendor_check.py")
vc = importlib.util.module_from_spec(_spec)
sys.modules["vendor_check"] = vc
_spec.loader.exec_module(vc)

SIBLINGS = ("Halo_Serdes", "pll_simulator")


def _candidates(repo):
    """Where a sibling checkout may sit besides the tool's own default
    (next to this repository, or D2D_SIBLING_<repo>): one directory down, as
    ``<owner>/<repo>``. Until 0.20.3 this was two absolute paths of one
    machine, one of them spelt ``halo_serdes``: on a case-sensitive file
    system it never matched, and the two tests that need the siblings
    skipped there in silence (tenth health check)."""
    return sorted(REPO.parent.glob(f"*/{repo}"))


def _siblings():
    roots = {}
    for repo in SIBLINGS:
        if vc.Siblings({}).path(repo) is None:
            for c in _candidates(repo):
                if (Path(c) / ".git").exists():
                    roots[repo] = str(c)
                    break
    return vc.Siblings(roots)


def _have_all(sib):
    return all(sib.path(r) is not None for r in SIBLINGS)


def test_no_drift():
    sib = _siblings()
    if not _have_all(sib):
        pytest.skip("sibling checkouts not present")
    manifest = vc.json.loads(vc.MANIFEST.read_text()) if vc.MANIFEST.exists() else {}
    results = vc.check(sib, manifest)
    drift = [r for r in results if r.status == "DRIFT"]
    assert not drift, "vendor drift:\n" + "\n".join(f"  {r.rel}: {r.detail}" for r in drift)
    assert not [r for r in results if r.status == "skip"]


def test_every_file_has_a_full_sha_header():
    bad = []
    vendor = REPO / "src/d2d_link/vendor"
    for f in sorted([*vendor.rglob("*.py"), *vendor.rglob("*.yaml")]):     # spec_sources' tables too (0.16.0)
        if f.name == "__init__.py":
            continue
        first = f.read_text().splitlines()[0]
        m = vc.HEADER.match(first)
        if not m or len(m["sha"]) != 40:
            bad.append(str(f.relative_to(REPO)))
    assert not bad, "vendored files without a full-SHA attribution header: " + ", ".join(bad)


def test_manifest_files_exist():
    declared = vc.json.loads(vc.MANIFEST.read_text()).get("files", {})
    missing = [rel for rel in declared if not (REPO / "src/d2d_link/vendor" / rel).exists()]
    assert not missing


def test_detects_injected_drift():
    sib = _siblings()
    if not _have_all(sib):
        pytest.skip("sibling checkouts not present")
    target = REPO / "src/d2d_link/vendor/pllsim/jitter.py"
    original = target.read_text()
    try:
        target.write_text(original + "\nINJECTED_DRIFT = 1\n")
        results = vc.check(sib, vc.json.loads(vc.MANIFEST.read_text()))
        assert any(r.status == "DRIFT" and "jitter.py" in r.rel for r in results)
    finally:
        target.write_text(original)


def test_strip_header_drops_only_the_two_attribution_lines():
    """A vendored YAML table's body opens with its own comment: only the
    ``Vendored from`` line and the policy line after it are the header
    (0.16.0; until then every leading ``# `` line went and the spec_sources
    table read as DRIFT -- issue #1)."""
    lines = ["# Vendored from spec_sources@" + "a" * 40 + ": src/spec_sources/data/ucie.yaml",
             "# Adapted-copy policy: see src/d2d_link/vendor/__init__.py",
             "# ucie -- the table's own comment", "entries: {}"]
    assert vc._strip_header(lines) == "# ucie -- the table's own comment\nentries: {}"
    assert vc._strip_header(["# not a header", "x = 1"]) == "# not a header\nx = 1"


def test_only_a_pure_import_line_counts_as_re_homed():
    """Ninth health check: any line starting with ``import`` or ``from``
    counted, so ``import os; os.environ['X'] = '1'`` appended to a vendored
    file left it "adapted". No sibling checkout needed."""
    up = "import numpy as np\nfrom .analytic import skin\n\nx = 1\n"
    assert vc._classify(up, up)[0] == "verbatim"
    rehomed = up.replace("from .analytic import skin", "from d2d_link.vendor.halo.analytic import skin")
    assert vc._classify(rehomed, up)[0] == "adapted"
    assert vc._classify(up + "import os; os.environ['X'] = '1'\n", up)[0] == "local"
    assert vc._classify(up + "from os import system; system('true')\n", up)[0] == "local"
    assert vc._classify(up + "x = 2  # d2d_link: declared\n", up)[0] == "adapted"      # the explicit marker still does
    for line in ("import a.b as c", "from a.b import (c, d)", "import a, b as c  # why", "    from . import x"):
        assert vc._is_import(line), line


def test_files_no_pin_answers_for_are_drift(tmp_path, monkeypatch):
    """Ninth health check: only ``*.py`` and ``*.yaml`` were looked at and
    ``__init__.py`` was never read, so ``data/extra.yml`` or code in a
    package ``__init__`` passed unreported."""
    (tmp_path / "pkg" / "data").mkdir(parents=True)
    (tmp_path / "pkg" / "__init__.py").write_text('"""Doc."""\nfrom .reader import value\n\n__all__ = ["value"]\n')
    assert vc.unchecked(tmp_path) == []
    (tmp_path / "pkg" / "data" / "extra.yml").write_text("a: 1\n")
    (tmp_path / "pkg" / "sub").mkdir()
    (tmp_path / "pkg" / "sub" / "__init__.py").write_text('"""Doc."""\nimport os\nos.environ["X"] = "1"\n')
    found = dict(vc.unchecked(tmp_path))
    assert set(found) == {"pkg/data/extra.yml", "pkg/sub/__init__.py"}
    assert "line 3" in found["pkg/sub/__init__.py"] and "not a .py or .yaml" in found["pkg/data/extra.yml"]
    monkeypatch.setattr(vc, "VENDOR", tmp_path)
    drift = [r for r in vc.check(vc.Siblings({}), {}) if r.status == "DRIFT"]
    assert {r.rel for r in drift} == set(found)
    assert vc.unchecked(REPO / "src" / "d2d_link" / "vendor") == []           # the real tree holds none
