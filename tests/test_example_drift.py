"""tools/example_drift.py: expected outputs cover every example and are stored
masked; a moved number is paired and found in the docs that quote it.
Adapted from Halo_Serdes tests/test_example_drift.py."""

import importlib.util
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def drift():
    spec = importlib.util.spec_from_file_location("example_drift", REPO / "tools" / "example_drift.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    yield mod
    sys.modules.pop(spec.name, None)


def test_expected_outputs_cover_every_example(drift):
    examples = {p.stem for p in (REPO / "examples").glob("[0-9][0-9]_*.py")}
    assert {p.stem for p in drift.EXPECTED.glob("*.txt")} == examples


def test_expected_outputs_are_stored_normalised(drift):
    for p in sorted(drift.EXPECTED.glob("*.txt")):
        text = p.read_text(encoding="utf-8")
        assert drift.normalise(text) == text, p.name


def test_nothing_to_compare_is_not_a_match(drift, tmp_path):
    """Ninth health check: an empty directory, or a mistyped one, printed
    "0 output(s) match" and exited 0."""
    import io

    for new in (tmp_path, tmp_path / "no_such_dir"):
        out = io.StringIO()
        assert drift.compare(drift.EXPECTED, new, out=out) == 2
        assert "nothing was compared" in out.getvalue() and "match" not in out.getvalue()
    assert drift.main(["compare", str(tmp_path)]) == 2


def test_timings_and_paths_are_masked(drift):
    raw = "a  [3.2s]\n18 runs in 33s\n  wrote /home/runner/work/d/d/examples/output/00_x.png\n"
    assert drift.normalise(raw) == "a  [~s]\n18 runs in ~s\n  wrote examples/output/00_x.png\n"


def test_number_tokens_and_rounding(drift):
    assert drift.NUM.findall("-22.7dB 1.1e-27 UCIe1.0 v1.5.2 (11) 180m") == ["-22.7", "1.1e-27", "11", "180"]
    assert drift.rounds_to("4.7", 4.66) and not drift.rounds_to("4.7", 4.76)


def test_changes_pair_numbers(drift):
    old = "head\n  eye 93.2 mV 0.829 UI\ntail\n"
    new = "head\n  eye 93.5 mV 0.829 UI\ntail\n"
    (ch,) = drift.changes("00_x", old, new)
    assert ch.pairs == [("93.2", "93.5")]


def test_stale_quotes_are_found_by_scope(drift, tmp_path):
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "A.md").write_text("# One\n\n示例 00 的眼高 93.2 mV。\n\n# Two\n\n别处 93.2 mV。\n",
                                           encoding="utf-8")
    index = drift.DocIndex(drift.all_doc_numbers(tmp_path))
    ch = drift.Change("00_x", "", "", [("93.21", "93.50")])
    hits = sorted((d.lineno, where) for d, _, _, where in drift.stale(ch, index))
    assert hits == [(3, "block"), (7, "elsewhere")]


def test_every_registered_derived_quote_holds(drift):
    """The tool's docstring promised this and no test did it (third health
    check): every quote in examples/derived.yaml against the expected outputs."""
    entries = drift.load_derived()
    assert entries
    bad, broken = drift.check_derived(entries, drift._outputs(drift.EXPECTED), drift.REPO)
    assert not broken, broken
    assert not bad, [(e.name, doc, ln, tok, value) for e, doc, ln, tok, value in bad]


def test_accept_refuses_while_a_citing_table_quotes_a_moved_number(drift, tmp_path):
    """Phase 12 accepted example 07 with README's "194.7 mV" still quoting the
    old output; accept now refuses until the table is fixed (or --force)."""
    exp = tmp_path / "expected"
    new = tmp_path / "new"
    exp.mkdir()
    new.mkdir()
    doc = tmp_path / "README.md"
    doc.write_text("| `07_rate_sweep.py` | rate sweep | first failing rate 24 GT/s, eye 194.7 mV |\n", encoding="utf-8")
    (exp / "07_rate_sweep.txt").write_text("first failing rate 24 GT/s: eye 194.7 mV / 0.737 UI\n", encoding="utf-8")
    (new / "07_rate_sweep.txt").write_text("first failing rate 24 GT/s: eye 194.6 mV / 0.737 UI\n", encoding="utf-8")
    hits = drift.blocking_quotes(exp, new, tmp_path)
    assert [(h[0], h[2]) for h in hits] == [("README.md", "194.7")]
    doc.write_text("| `07_rate_sweep.py` | rate sweep | first failing rate 24 GT/s, eye 194.6 mV |\n", encoding="utf-8")
    assert drift.blocking_quotes(exp, new, tmp_path) == []


def _spec_table(repo, *values):
    """A vendored spec table holding ``values`` in a temporary repo (the gate
    reads the table of the repo it checks, 0.19.1)."""
    d = repo / "src" / "d2d_link" / "vendor" / "spec_sources" / "data"
    d.mkdir(parents=True, exist_ok=True)
    (d / "t.yaml").write_text("entries:\n" + "".join(f"  k{i}: {{value: {v}}}\n" for i, v in enumerate(values)), encoding="utf-8")


def test_accept_gate_reads_history_releases_and_spec_numbers_as_no_quote(drift, tmp_path):
    """Phase 15's accept flagged 104 doc numbers for 8 real stale quotes: a
    number labelled with an older release ("0.12 的 194.7"), a release number
    itself ("到 0.11 为止"), and a spec-table number an output passes by
    ("0.75 UI", the eye-width target) are not quotes of today's output. A
    since-then statement ("0.12 起 194.7") still is."""
    exp = tmp_path / "expected"
    new = tmp_path / "new"
    exp.mkdir()
    new.mkdir()
    (tmp_path / "pyproject.toml").write_text('version = "0.13.2"\n', encoding="utf-8")
    _spec_table(tmp_path, 0.75)
    doc = tmp_path / "README.md"
    (exp / "07_rate_sweep.txt").write_text("first failing rate 24 GT/s: eye 194.7 mV / 0.747 UI\n", encoding="utf-8")
    (new / "07_rate_sweep.txt").write_text("first failing rate 24 GT/s: eye 194.6 mV / 0.691 UI\n", encoding="utf-8")
    doc.write_text("| `07_rate_sweep.py` | rate sweep | eye 194.6 mV against the 0.75 UI target"
                   "(0.12 的口径下 194.7 mV;到 0.11 为止 0.11 的数) |\n", encoding="utf-8")
    assert drift.blocking_quotes(exp, new, tmp_path) == []
    doc.write_text("| `07_rate_sweep.py` | rate sweep | 0.12 起 eye 194.7 mV |\n", encoding="utf-8")
    assert [h[2] for h in drift.blocking_quotes(exp, new, tmp_path)] == ["194.7"]
    doc.write_text("| `07_rate_sweep.py` | rate sweep | 0.13.0 的 eye 194.7 mV |\n", encoding="utf-8")
    assert [h[2] for h in drift.blocking_quotes(exp, new, tmp_path)] == ["194.7"]   # today's release is not history
    doc.write_text("| `07_rate_sweep.py` | rate sweep | eye 194.6 mV(0.13.2 前 194.7 mV) |\n", encoding="utf-8")
    assert drift.blocking_quotes(exp, new, tmp_path) == []                          # ... unless marked as the past
    spans, versions = drift.history_spans("0.11 UI 与 0.5 与 0.12.3 的 1.5 mV", 13)
    assert versions == {"0.11 UI 与 0.5 与 0.12.3 的 1.5 mV".index("0.12.3")} and len(spans) == 1


def test_gate_checks_current_decimals_and_spec_valued_results(drift, tmp_path):
    """Fourth health check: 0.693 in "眼宽 0.693 对 0.75 UI" was read as a
    release number and never checked, and a reach of 25 mm was exempt
    because 25 is a spec-table value. Both are quotes of today's output."""
    exp, new = tmp_path / "expected", tmp_path / "new"
    exp.mkdir()
    new.mkdir()
    (tmp_path / "pyproject.toml").write_text('version = "0.13.9"\n', encoding="utf-8")
    _spec_table(tmp_path, 0.75, 25)
    doc = tmp_path / "README.md"
    (exp / "05_module_xtalk_repair.txt").write_text("worst lane 4: eye 226.3 mV / 0.693 UI\n", encoding="utf-8")
    (new / "05_module_xtalk_repair.txt").write_text("worst lane 4: eye 226.3 mV / 0.701 UI\n", encoding="utf-8")
    doc.write_text("| `05_module_xtalk_repair.py` | module | 最差 lane 逻辑 4 眼宽 0.693 对 0.75 UI;到 0.11 为止 |\n", encoding="utf-8")
    assert [h[2] for h in drift.blocking_quotes(exp, new, tmp_path)] == ["0.693"]
    (exp / "05_module_xtalk_repair.txt").unlink()
    (new / "05_module_xtalk_repair.txt").unlink()
    (exp / "02_reach_sweep.txt").write_text("reach 25 mm (eye width 0.751 UI); survey reach 25 mm\n", encoding="utf-8")
    (new / "02_reach_sweep.txt").write_text("reach 20 mm (eye width 0.752 UI); survey reach 25 mm\n", encoding="utf-8")
    doc.write_text("| `02_reach_sweep.py` | reach | reach 25 mm,对综述 25 mm 1.00× |\n", encoding="utf-8")
    hits = drift.blocking_quotes(exp, new, tmp_path)
    assert [h[2] for h in hits] == ["25"] and hits[0][0] == "README.md"     # the first 25 only: the second quotes the table


def test_changes_pair_table_rows_by_row_not_by_position(drift):
    """A row inserted at the top of a table used to shift every pairing under
    it; rows now pair by their text skeleton and shared numbers, and a row's
    label numbers that the new block still prints are not "moved"."""
    old = "floor  reading  eye\n-145   floor    0.693\n-150   floor    0.708\n"
    new = "floor  reading  eye\n-140   floor    0.650\n-145   floor    0.693\n-150   floor    0.709\n"
    ch = drift.changes("10_clock_tree_design", old, new)
    moved = {o: n for c in ch for o, n in c.pairs}
    assert moved == {"0.708": "0.709"}                 # -145 / 0.693 kept their row; -150's eye moved
    assert drift._pair_rows(["a 1 b 2 c 5"], ["a 3 b 2 c 6", "a 1 b 2 c 9"]) == [1]      # most numbers in place wins


def _gate(drift, tmp_path, old: str, new: str, doc: str, version: str = "0.18.7", example: str = "11_module_jitter_budget",
          bullet: bool = False):
    """The accept gate's verdict (flagged tokens) on one doc line citing one
    example: a table row, or with ``bullet`` a list line under a line that
    cites it (same block)."""
    exp, nw = tmp_path / "expected", tmp_path / "new"
    exp.mkdir(exist_ok=True)
    nw.mkdir(exist_ok=True)
    (tmp_path / "pyproject.toml").write_text(f'version = "{version}"\n', encoding="utf-8")
    spec = tmp_path / "src" / "d2d_link" / "vendor" / "spec_sources" / "data"
    spec.mkdir(parents=True, exist_ok=True)
    (spec / "t.yaml").write_text("entries:\n  w: {value: 0.75}\n  w2: {value: 0.65}\n", encoding="utf-8")
    (exp / f"{example}.txt").write_text(old, encoding="utf-8")
    (nw / f"{example}.txt").write_text(new, encoding="utf-8")
    text = f"示例 {example[:2]}:\n- {doc}\n" if bullet else f"| `{example}.py` | x | {doc} |\n"
    (tmp_path / "README.md").write_text(text, encoding="utf-8")
    drift.spec_values.cache_clear()
    return [h[2] for h in drift.blocking_quotes(exp, nw, tmp_path)]


def test_gate_reads_history_without_a_release_tag(drift, tmp_path):
    """Seventh health check: 0.17.0's conversion (BER 1e-27 -> 1e-15) flagged
    593 quotes, nearly all labelled history the gate did not read: a span
    opened by a word ("此前 88 / 119.9", "1e-27 时 204.1 / 0.709"), a value
    followed by its replacement ("331.5 fs(0.18.0 起 331.6)"), an English
    label ("0.714 at 1e-27"). Replayed on that conversion the gate keeps
    185 of 593 and no real stale quote is lost (the docs as they stood before
    the refresh: 0 of 178 dropped that were not targets or dated history)."""
    old, new = "a 119.9 b 0.709 c 331.5 d 0.714\n", "a 119.0 b 0.783 c 331.6 d 0.787\n"
    assert _gate(drift, tmp_path, old, new, "119.0(此前 88 / 119.9);眼宽 0.783(1e-27 时 204.1 mV / 0.709 UI);"
                 "今天 331.5 fs(0.18.0 起 331.6);0.787 UI (0.714 at 1e-27)") == []
    # the same numbers stated as today's are still caught, and a since-note is not a replacement
    assert _gate(drift, tmp_path, old, new, "119.9;0.709;331.5 fs(0.13.7 起剖面本身);0.714") == ["119.9", "0.709", "331.5", "0.714"]
    # a history span ends at the clause, or where the line turns back to today
    assert _gate(drift, tmp_path, old, new, "1e-27 时 0.709;0.714") == ["0.714"]
    assert _gate(drift, tmp_path, old, new, "此前 88,现在 119.9") == ["119.9"]


def test_gate_reads_release_ranges_but_not_release_bullets(drift, tmp_path):
    """A closed range of releases closing a bracket dates the clause after it
    ("(0.14.1–0.16.1)正相反:x1 +0.091"); a single "(0.14.0)" does not (it is
    as often a since-note on today's number). A line opened by a release is
    checked past its bracket: "**0.17.0(...)**:x1 +0.205" labels the regime
    still in force exactly as "0.14.1(...):x1 +0.091" labels a past one --
    0.18.8 read both as history and hid today's margins (eighth health
    check), so the gate leaves that call to the reader."""
    old, new = "x1 +0.091 sigma 400.6\n", "x1 +0.205 sigma 586.0\n"
    assert _gate(drift, tmp_path, old, new, "1e-27 时(0.14.1–0.16.1)正相反:x1 +0.091") == []
    assert _gate(drift, tmp_path, old, new, "对 0.65 UI(0.14.0)对应 σ* = 400.6 fs") == ["400.6"]
    assert _gate(drift, tmp_path, old, new, "0.13.3 重跑:x1 +0.091") == []                    # its own clause: history
    assert _gate(drift, tmp_path, old, new, "**0.17.0(32 GT/s 1e-15)**:x1 +0.091", bullet=True) == ["+0.091"]
    assert _gate(drift, tmp_path, old, new, "0.13.3 重跑:x1(0.70 UI 时 +0.013)最近的是 +0.091", bullet=True) == ["+0.091"]


def test_gate_keeps_signs_and_reads_table_decimals(drift, tmp_path):
    """A signed quote keeps its sign: today's margin "+0.144" is not the old
    "-0.144" another line printed (unsigned quotes still ignore it: "a loss
    of 22.7 dB"). A spec value written to the table's own two decimals is a
    quote of the table ("连 0.75 UI 也都过"), not of an eye width printed to
    three; the old 1e-27 eye 0.753 is still caught when written so."""
    assert not drift.rounds_to("+0.144", -0.144) and drift.rounds_to("22.7", -22.7) and drift.rounds_to("-0.144", -0.144)
    old, new = "margin -0.144 eye 0.753\n", "margin -0.031 eye 0.815\n"
    assert _gate(drift, tmp_path, old, new, "x16 repair +0.144;连 0.75 UI 也都过") == []
    assert _gate(drift, tmp_path, old, new, "margin -0.144;eye 0.753") == ["-0.144", "0.753"]


def test_gate_history_words_stand_alone_and_end_at_the_clause(drift, tmp_path):
    """Eighth health check: "以前向时钟" (以 + 前向时钟) and "当时钟树" (当 +
    时钟树) opened history spans, a word span ran past "，", "目前" counted as
    "前", a since-note with any number in it exempted the value before it,
    and "dcd_ui = 0.12:" read as a release. Each held today's numbers back."""
    old, new = "eye 0.643 sigma 331.5\n", "eye 0.633 sigma 330.0\n"
    for doc in ("以前向时钟为参考,残余 331.5 fs", "当时钟树带宽 8 GHz 时残余 331.5 fs", "此前的判据已撤，残余 331.5 fs",
                "Results at 1e-27 were dropped. Now 331.5 fs", "目前 331.5 fs", "当前 331.5 fs",
                "残余 331.5 fs(0.17.0 起 32 GT/s 按 1e-15 判)", "dcd_ui = 0.12:残余 331.5 fs"):
        assert _gate(drift, tmp_path, old, new, doc) == ["331.5"], doc
    # the forms that are history stay exempt
    for doc in ("以前 331.5 fs", "当时 331.5 fs", "此前 88 / 331.5", "残余 331.5 fs(0.18.0 起 330.0 fs)"):
        assert _gate(drift, tmp_path, old, new, doc) == [], doc


def test_gate_reads_the_spec_table_of_the_repo_it_checks(drift, tmp_path):
    """Eighth health check: ``stale`` read the spec table of this checkout,
    not of the repo under test, so ``_gate``'s own table was never used. A
    two-decimal number is a quote of the table only if that table holds it;
    the refusal lists each doc number once, however many lines it quotes."""
    old, new = "eye 0.753 x\neye 0.753 y\n", "eye 0.815 x\neye 0.815 y\n"
    assert _gate(drift, tmp_path, old, new, "连 0.75 UI 也都过") == []
    (tmp_path / "src" / "d2d_link" / "vendor" / "spec_sources" / "data" / "t.yaml").write_text("entries:\n  w: {value: 0.99}\n",
                                                                                                encoding="utf-8")
    drift.spec_values.cache_clear()
    exp, nw = tmp_path / "expected", tmp_path / "new"
    assert [h[2] for h in drift.blocking_quotes(exp, nw, tmp_path)] == ["0.75"]      # once, though two lines moved
