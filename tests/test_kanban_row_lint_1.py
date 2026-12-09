"""KANBAN-ROW-LINT-1 (LESSONS L-749, George 2026-12-09 08:40 ET "all recs"; rule #10 "no `|` in cells").

S7-CORE-77's Kanban mint failed twice: a row with no trailing " |", and a row with "lrow|row-27" inside a cell.
scripts/kanban_row.py lints one row before any writer puts it on the board. Pure text checks; the CLI cases read
only files written in tmp_path.
"""
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import kanban_row  # noqa: E402

HEADER = "| # | Item | Why | Brief | State | Executor | Gate notes |"
GOOD = ("| 1353 | `OWNER-FLOW-CRED-SHRED-1` (D-S7CORE75-03; ORCH tier; repo orchestrator) | a credential file is "
        "shredded after its step | `00000x-orch-glue-bundle-1.md` | READY | `claude-opus-5-5 --effort high` via header "
        "| targeted |")


def cli(*args):
    return subprocess.run([sys.executable, str(ROOT / "scripts" / "kanban_row.py"), *args],
                          capture_output=True, text=True, timeout=30)


def test_k1_a_well_formed_row_is_clean():
    assert kanban_row.lint_row(GOOD, 7) == []


def test_k2_the_missing_trailing_bar_is_refused_and_named():
    probs = kanban_row.lint_row(GOOD[:-2], 7)
    assert any("does not end with ' |'" in p for p in probs), probs


def test_k3_a_raw_bar_inside_a_cell_is_refused_with_its_context():
    bad = GOOD.replace("shredded after its step", "see lrow|row-27 for the case")
    probs = kanban_row.lint_row(bad, 7)
    assert any("raw '|' inside a cell" in p and "lrow|row-27" in p for p in probs), probs


def test_k4_a_spaced_bar_inside_a_cell_is_caught_by_the_cell_count():
    bad = GOOD.replace("shredded after its step", "shredded | after its step")
    probs = kanban_row.lint_row(bad, 7)
    assert probs == ["8 cells; the table has 7 (a ' | ' inside a cell, or a cell missing)"], probs


def test_k5_no_leading_bar_and_a_two_line_row_are_refused():
    assert any("does not start with '| '" in p for p in kanban_row.lint_row(GOOD[2:], 7))
    assert kanban_row.lint_row(GOOD + "\n| 1354 | x |", 7) == [
        "the row spans more than one line — a Kanban row is one line"]


def test_k6_row_number_and_upper_case_state_words():
    assert kanban_row.lint_row(GOOD.replace("| 1353 |", "| 1289r |"), 7) == []
    assert kanban_row.lint_row(GOOD.replace("| 1353 |", "| 1141d2 |"), 7) == []
    assert any("not a row number" in p for p in kanban_row.lint_row(GOOD.replace("| 1353 |", "| TBD |"), 7))
    for word in ("MERGED", "COMPLETE", "CUT", "ENQUEUED"):
        probs = kanban_row.lint_row(GOOD.replace("| READY |", f"| **`{word}`** abc123 |"), 7)
        assert any(f"upper-case {word}" in p for p in probs), (word, probs)
    assert kanban_row.lint_row(GOOD.replace("| READY |", "| merged `abc1234` |"), 7) == []


def test_k7_header_cells_reads_the_board_table():
    text = "# SCP Kanban\n\n## v0-1 note | with a bar\n\n" + HEADER + "\n|---|---|---|---|---|---|---|\n" + GOOD + "\n"
    assert kanban_row.header_cells(text) == 7
    assert kanban_row.header_cells("# no table\n") is None


def test_k8_cli_exit_codes(tmp_path):
    k = tmp_path / "SCP_Kanban_v0-1.md"
    k.write_text("# board\n" + HEADER + "\n|---|---|---|---|---|---|---|\n", encoding="utf-8")
    ok = cli("lint", "--kanban", str(k), "--row", GOOD)
    assert ok.returncode == 0 and ok.stdout.strip() == "ok: 7 cells", (ok.stdout, ok.stderr)
    rf = tmp_path / "row.txt"
    rf.write_text(GOOD[:-2] + "\n", encoding="utf-8")
    bad = cli("lint", "--cells", "7", "--row-file", str(rf))
    assert bad.returncode == 1 and "does not end with ' |'" in bad.stdout, (bad.stdout, bad.stderr)
    none = cli("lint", "--kanban", str(tmp_path / "missing.md"), "--row", GOOD)
    assert none.returncode == 2
    nohdr = tmp_path / "nohdr.md"
    nohdr.write_text("# nothing\n", encoding="utf-8")
    assert cli("lint", "--kanban", str(nohdr), "--row", GOOD).returncode == 2
