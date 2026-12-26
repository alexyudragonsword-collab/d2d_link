"""The project records follow AGENTS.md's own rules (seventh health check,
0.18.3: nothing checked them, and two LOG entries had grown past the limit)."""

import re
from datetime import date

from conftest import REPO


def test_agents_md_stays_short():
    """AGENTS.md: rules and navigation, at most 65 lines."""
    assert len((REPO / "AGENTS.md").read_text(encoding="utf-8").splitlines()) <= 65


def test_log_entries_are_newest_first_and_short():
    """cairn/LOG.md: new entries on top, each at most 20 lines (blank lines at
    its end not counted)."""
    lines = (REPO / "cairn" / "LOG.md").read_text(encoding="utf-8").splitlines()
    heads = [i for i, line in enumerate(lines) if line.startswith("## ")]
    assert heads, "no entries"
    dates = []
    for a, b in zip(heads, heads[1:] + [len(lines)]):
        m = re.match(r"## (\d{4})-(\d{2})-(\d{2}) ", lines[a])
        assert m, f"entry heading without a date: {lines[a]!r}"
        dates.append(date(*map(int, m.groups())))
        body = lines[a + 1:b]
        while body and not body[-1].strip():
            body.pop()
        assert len(body) <= 20, f"{lines[a]!r}: {len(body)} lines"
    assert dates == sorted(dates, reverse=True), "entries out of order"


def test_version_agrees_everywhere():
    """pyproject, the package and the newest CHANGELOG heading name one
    version."""
    import d2d_link

    pyproject = (REPO / "pyproject.toml").read_text(encoding="utf-8")
    version = re.search(r'^version = "([^"]+)"', pyproject, re.M).group(1)
    newest = re.search(r"^## \[([^\]]+)\]", (REPO / "CHANGELOG.md").read_text(encoding="utf-8"), re.M).group(1)
    assert version == d2d_link.__version__ == newest
