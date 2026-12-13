# filename: tests/test_kanban_line_row_list_1.py
"""KANBAN-LINE-ROW-LIST-1 — one reader of a brief's `## Kanban:` line (prefire.kanban_line_rows), used by prefire
(A1 / KROWS / REFIRE) and by the daemon's auto-close (queue_daemon.kanban_rows_of): `row(s) N` and the list that follows
it. DRY-FLOOR-2 (2026-12-13) wrote "row 1593 … also carries rows 1594 X, 1595 Y, 1596 Z" and the merged route closed
1593 / 1594 only; a replay of the 30 latest merged bundles found the same miss on 6 of them (te10 / te11 / te12 / te13r /
te14 / df2: 9 rows closed by hand). Lines below are copied from those briefs.
  KL-1  every real line → the rows its author meant
  KL-2  lists after "and" / "&" / "+" / "/", backticked names, ranges; a range over ROW_RANGE_MAX, backwards or of
        another width is not expanded
  KL-3  dates, times, versions, shas and a number after ";" are not rows; kanban_line_unread names a missed number
  KL-4  the daemon reads the same rows as prefire on every case
  KL-5  the daemon's real run_loop closes all three rows of a df2-shaped bundle (scratch board, real git merge)
"""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import prefire  # noqa: E402
from tests.test_kanban_auto_close_1 import K, ROW  # noqa: E402
from tests.test_queue_park_red import git, queue_daemon  # noqa: E402,F401

REAL = [
    ("SCP_Kanban row 1593 PREFIRE-SIT-STRING-GREP-1 (bundle DRY-FLOOR-2 also carries rows 1594 "
     "PREFIRE-SCAN-LITERAL-GREP-1, 1595 PREFIRE-MOUNT-READ-PIN-1, 1596 PREFIRE-AGENT-GATE-RUN-1)",
     ["1593", "1594", "1595", "1596"]),
    ("SCP_Kanban row 1575 TEN-2-PRACTICE-STAMP-1e14a (bundled with SCP_Kanban rows 1576 TEN-2-PRACTICE-STAMP-1e14b "
     "and 1577 TEN-2-PRACTICE-STAMP-1e14c)", ["1575", "1576", "1577"]),
    ("SCP_Kanban row 1571 TEN-2-PRACTICE-STAMP-1e13a (bundled with SCP_Kanban rows 1572 TEN-2-PRACTICE-STAMP-1e13b "
     "and 1573 TEN-2-PRACTICE-STAMP-1e13c)", ["1571", "1572", "1573"]),
    ("SCP_Kanban row 1567 TEN-2-PRACTICE-STAMP-1e12a (bundled with SCP_Kanban rows 1568 TEN-2-PRACTICE-STAMP-1e12b, "
     "1569 TEN-2-PRACTICE-STAMP-1e12c and 1570 TEN-2-PRACTICE-STAMP-1e12d)", ["1567", "1568", "1569", "1570"]),
    ("SCP_Kanban row 1563 TEN-2-PRACTICE-STAMP-1e11a (bundled with SCP_Kanban rows 1564 TEN-2-PRACTICE-STAMP-1e11b, "
     "1565 TEN-2-PRACTICE-STAMP-1e11c and 1566 TEN-2-PRACTICE-STAMP-1e11d)", ["1563", "1564", "1565", "1566"]),
    ("SCP_Kanban row 1601 KANBAN-CLOSE-BACKLOG-1 (bundle KANBAN-CENSUS-1 also carries row 1602 "
     "KANBAN-BACKLOG-LINK-CLOSE-1, row 1603 KANBAN-CENSUS-1, row 1604 ASK-LINT-POOL-BLOCKED-1 and row 1605 "
     "KANBAN-LINE-EVERY-ROW-1)", ["1601", "1602", "1603", "1604", "1605"]),
    ("SCP_Kanban row 1598 MINIG-GATE-PAUSE-1 (bundle MACHINE-CLEAR-3 also carries row 1599 HEAVY-LEG-ORPHAN-WAIT-1; "
     "1598 authors backlog row 1489's remaining half)", ["1598", "1599", "1489"]),
    ("SCP_Kanban row 1589 LAB-FLAG-MISSING-UNKNOWN-1 (bundled with SCP_Kanban row 1590 LAB-FLAG-UNKNOWN-BADGE-1 and "
     "row 1591 PANEL-PRESENCE-ONE-OWNER-1)", ["1589", "1590", "1591"]),
    ("SCP_Kanban row 1555 TEN-2-PRACTICE-STAMP-1e9a (bundled with SCP_Kanban row 1556 TEN-2-PRACTICE-STAMP-1e9b and "
     "SCP_Kanban row 1557 TEN-2-PRACTICE-STAMP-1e9c)", ["1555", "1556", "1557"]),
    ("SCP_Kanban row 1614 ORCH-UNIT-GATE-BUDGET-1 (bundle ORCH-GATE-HEADROOM-1 also carries row 1615 "
     "HEAVY-LEG-SIDE-GATE-1)", ["1614", "1615"]),
    ("SCP_Kanban row 1609 HARNESS-FLAKES-BUNDLE-19", ["1609"]),
]


def brief(tmp_path, line, name="00000kl1-x.md"):
    p = tmp_path / name
    p.write_text(f"#!queue model=m effort=e repo=orchestrator\n\n# X\n\n## Repo: orchestrator\n## Kanban: {line}\n")
    return p


@pytest.mark.parametrize("line, rows", REAL)
def test_kl1_real_lines(line, rows):
    assert prefire.kanban_line_rows(line) == rows
    assert prefire.kanban_line_unread(line) == []


@pytest.mark.parametrize("line, rows", [
    ("row 801 A-1 and 802 B-2 & 803 C-3 + 804 D-4 / 805 E-5", ["801", "802", "803", "804", "805"]),
    ("rows 801 `x`, 802 `y and z`, and 803", ["801", "802", "803"]),
    ("rows 1593–1596 (bundle X)", ["1593", "1594", "1595", "1596"]),
    ("rows 1593-1596", ["1593", "1594", "1595", "1596"]),
    ("rows 1593…1595, 1599", ["1593", "1594", "1595", "1599"]),
    ("rows 1500–1600", ["1500"]),                                    # over ROW_RANGE_MAX: not expanded
    ("rows 1596–1593", ["1596"]),                                    # backwards
    ("row 999-1002", ["999"]),                                       # another width
])
def test_kl2_lists_and_ranges(line, rows):
    assert prefire.kanban_line_rows(line) == rows


@pytest.mark.parametrize("line, rows, unread", [
    ("row 1594 X-1; 1595 Y-2", ["1594"], ["1595"]),
    ("row 1594 X-1, 2026-12-13 15:22 ET, v0-2120, sha 910b0cca, S7-CORE-83", ["1594"], []),
    ("row 1594 X-1 (George 14:13 ET, D-S7CORE82-09, v2-164)", ["1594"], []),
    ("see 1595 later; row 1594", ["1594"], ["1595"]),
    ("", [], []),
])
def test_kl3_not_rows(line, rows, unread):
    assert prefire.kanban_line_rows(line) == rows
    assert prefire.kanban_line_unread(line) == unread


@pytest.mark.parametrize("line", [l for l, _ in REAL] + ["rows 1593–1596", "row 1594 X-1; 1595 Y-2"])
def test_kl4_daemon_reads_the_same_rows(tmp_path, line):
    b = brief(tmp_path, line)
    assert queue_daemon.kanban_rows_of(b) == prefire.kanban_rows(b) == prefire.kanban_line_rows(line)


@pytest.fixture
def k(tmp_path, monkeypatch):
    return K(tmp_path, monkeypatch)


def test_kl5_a_df2_shaped_bundle_closes_every_row(k):
    k.brief("801-x-bundle-1", ["src/a.ts"],
            extra="## Kanban: SCP_Kanban row 801 X-801 (bundle B-1 also carries rows 802 X-802, 803 X-803)\n")
    d = k.run()
    sha = git(k.repo, "rev-parse", "main")
    for n in ("801", "802", "803"):
        assert f"| merged `{sha[:8]}` (auto-close " in k.row(n), k.row(n)
    assert d.completed[-1]["kanban"].startswith("closed in SCP_Kanban_v0-6.md: row(s) 801, 802, 803 → merged")
    assert ROW.format(n=803, state="READY (x)") not in k.board()[1]
