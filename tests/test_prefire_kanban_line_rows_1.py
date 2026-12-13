# filename: tests/test_prefire_kanban_line_rows_1.py
"""KANBAN-LINE-EVERY-ROW-1 — at enqueue prefire reads every row a bundle's `## Kanban:` line names: a number the
`row N` reading misses is refused, and every row read besides the first (A1's) must be READY on the board. DRY-FLOOR-2
(2026-12-13) wrote "row 1593 … also carries rows 1594 X, 1595 Y, 1596 Z"; the daemon's auto-close read 1593 / 1594 and
left 1595 / 1596 READY on a merged route. Scratch board under tmp_path.
  KR-1  the df2 line → refused naming 1595, 1596; "row 1593 … row 1594 … row 1595" → clean
  KR-2  a second row that is merged / backlog / missing → refused; "backlog row N" is not judged; dates, versions,
        times, shas and IDs are not row numbers
  KR-3  check(enqueue=True) carries KROWS, the fire's check() does not; PREFIRE_KANBAN_ROWS=off skips it
  KR-4  the daemon's reading (queue_daemon.kanban_rows_of) reads the same rows as prefire.kanban_rows on every case
"""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import prefire  # noqa: E402
import queue_daemon  # noqa: E402

HEAD = "| # | Item | Why | Brief | State | Executor | Gate notes |\n|---|---|---|---|---|---|---|\n"
STATES = {1593: "READY (a)", 1594: "READY (a)", 1595: "READY (a)", 1596: "READY (a)",
          1597: "merged `abc12345` (x) · was READY", 1489: "backlog (x)"}
DF2 = ("SCP_Kanban row 1593 PREFIRE-SIT-STRING-GREP-1 (bundle DRY-FLOOR-2 also carries rows 1594 "
       "PREFIRE-SCAN-LITERAL-GREP-1, 1595 PREFIRE-MOUNT-READ-PIN-1, 1596 PREFIRE-AGENT-GATE-RUN-1)")
SEMI = "SCP_Kanban row 1593 A-1 (also rows 1594 B-2; 1595 C-3; 1596 D-4)"   # KL1-G1: ';' ends a row list
GOOD = "SCP_Kanban row 1593 A-1 (bundle B-2 also carries row 1594 C-3, row 1595 D-4 and row 1596 E-5)"
MC3 = ("SCP_Kanban row 1594 MINIG-GATE-PAUSE-1 (bundle MACHINE-CLEAR-3 also carries row 1595 HEAVY-LEG-ORPHAN-WAIT-1; "
       "1594 authors backlog row 1489's remaining half; v0-2120, 2026-12-13 15:22 ET, sha 910b0cca, S7-CORE-83)")


@pytest.fixture
def canon(tmp_path, monkeypatch):
    k = tmp_path / "canon"
    k.mkdir()
    rows = [f"| {n} | `X-{n}` (t) | w | `b` | {s} | `m` | t |" for n, s in STATES.items()]
    (k / "SCP_Kanban_v0-7.md").write_text("# SCP Kanban\n\n" + HEAD + "\n".join(rows) + "\n")
    monkeypatch.setattr(prefire, "kanban_dir", lambda: k)
    monkeypatch.delenv(prefire.KROWS_ENV, raising=False)
    return k


def brief(tmp_path, line, name="00000kr1-x.md"):
    p = tmp_path / name
    p.write_text(f"#!queue model=m effort=e repo=orchestrator\n\n# X\n\n## Repo: orchestrator\n## Kanban: {line}\n")
    return p


def test_kr1_df2_line_refused_good_line_clean(canon, tmp_path):
    assert prefire.kanban_line_problems(brief(tmp_path, DF2)) == []    # KL1-G1: KANBAN-LINE-ROW-LIST-1 reads it whole
    out = prefire.kanban_line_problems(brief(tmp_path, SEMI))
    assert len(out) == 1 and out[0].startswith("KROWS ❌ KANBAN-LINE-EVERY-ROW-1 — '## Kanban:' names 1595, 1596")
    assert "read only 1593, 1594" in out[0] and "PREFIRE_KANBAN_ROWS=off" in out[0]
    assert prefire.kanban_line_problems(brief(tmp_path, GOOD)) == []


@pytest.mark.parametrize("second, word", [(1597, "merged"), (1599, "missing")])
def test_kr2_a_second_row_not_ready(canon, tmp_path, second, word):
    out = prefire.kanban_line_problems(brief(tmp_path, f"SCP_Kanban row 1593 A (also row {second} B)"))
    assert len(out) == 1 and f"row {second} is" in out[0] and "not READY" in out[0] and word in out[0]


def test_kr2_backlog_row_dates_and_ids_are_not_judged(canon, tmp_path):
    assert prefire.kanban_line_problems(brief(tmp_path, MC3)) == []


def test_kr3_enqueue_only_and_off(canon, tmp_path, monkeypatch):
    b = brief(tmp_path, SEMI)                                           # KL1-G1
    monkeypatch.setattr(prefire, "check_kanban", lambda p: ("A1 KANBAN — stubbed", None))
    monkeypatch.setattr(prefire, "refire_problems", lambda p: [])
    monkeypatch.setattr(prefire, "ask_problems", lambda p: [])
    assert [l for l in prefire.check(b, enqueue=True) if l.startswith("KROWS ❌")] != []
    assert [l for l in prefire.check(b) if l.startswith("KROWS ❌")] == []
    monkeypatch.setenv(prefire.KROWS_ENV, "off")
    assert prefire.kanban_line_problems(b) == []


@pytest.mark.parametrize("line", [DF2, GOOD, MC3])
def test_kr4_daemon_reads_the_same_rows(tmp_path, line):
    b = brief(tmp_path, line)
    assert queue_daemon.kanban_rows_of(b) == prefire.kanban_rows(b)
