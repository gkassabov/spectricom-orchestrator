# filename: tests/test_kanban_close_backlog_1.py
"""KANBAN-CLOSE-BACKLOG-1 — `scripts/kanban_write.py close-backlog`: a backlog row is closed through the row(s) it was
done by (L-795, S7-CORE-81: `close` refuses backlog rows, so 1458 / 1459 / 1490–1498 stayed backlog after 1479 / 1480 /
1502–1511 merged). Every via row must already read merged `<sha>` on the board. Scratch board and locks under tmp_path.
  CB-1  a backlog row → "done via row(s) 903 (merged `abc12345`; close … by …) · was backlog"; v0-5 in Old/; linted
  CB-2  a via row that is READY (not merged) or missing → refused, exit 1, nothing written
  CB-3  a row that is not backlog (READY, merged) is left and said; none closable → refused, nothing written
  CB-4  two via rows → both rows and both shas named; a via row whose Item does not name the row is noted
  CB-5  a lock another holder keeps → exit 2, nothing written; `close` still refuses a backlog row (unchanged)
"""
import fcntl
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import kanban_row  # noqa: E402
import kanban_write as kw  # noqa: E402

HEAD = "| # | Item | Why | Brief | State | Executor | Gate notes |\n|---|---|---|---|---|---|---|\n"
ROWS = [
    "| 901 | `BACK-1` (ORCH tier) | why | not authored | backlog (candidate) | - | - |",
    "| 902 | `BACK-2` (ORCH tier) | why | not authored | backlog (candidate) | - | - |",
    "| 903 | `DONE-1` (authors backlog row 901) | why | `b.md` | merged `abc12345` (auto-close x by queue daemon) · was READY | `m` | t |",
    "| 904 | `OPEN-1` (authors backlog row 902) | why | `c.md` | READY (x) | `m` | t |",
    "| 905 | `DONE-2` (other work) | why | `d.md` | merged `def67890` (auto-close y) · was READY | `m` | t |",
]


@pytest.fixture
def board(tmp_path):
    k = tmp_path / "canon"
    k.mkdir()
    (k / "SCP_Kanban_v0-5.md").write_text("# SCP Kanban\n\n" + HEAD + "\n".join(ROWS) + "\n")
    cfg = tmp_path / "repos.yaml"
    cfg.write_text(yaml.safe_dump({"kanban_dir": str(k), "kanban_locks": [str(tmp_path / "k.lock"),
                                                                          str(tmp_path / "c.lock")]}))
    return k, cfg, tmp_path


def run(board, rows, via):
    _, cfg, _ = board
    args = ["close-backlog", "--by", "test lane", "--config", str(cfg), "--lock-wait", "0.3"]
    for r in rows:
        args += ["--row", str(r)]
    for v in via:
        args += ["--via-row", str(v)]
    return kw.main(args)


def row(k, n):
    newest = kw.newest(k)[1]
    return next(l for l in newest.read_text().split("\n") if l.startswith(f"| {n} |"))


def test_cb1_backlog_row_done_via_a_merged_row(board, capsys):
    k, _, _ = board
    assert run(board, [901], [903]) == 0
    r = row(k, 901)
    state = r.split(" | ")[4]
    assert state.startswith("done via row(s) 903 (merged `abc12345`; close ")
    assert state.endswith("by test lane) · was backlog")
    assert (k / "Old" / "SCP_Kanban_v0-5.md").exists()
    text = (k / "SCP_Kanban_v0-6.md").read_text()
    assert "backlog row(s) 901 → done via row(s) 903 (KANBAN-CLOSE-BACKLOG-1)" in text.split("\n")[2]
    assert row(k, 902) == ROWS[1] and row(k, 904) == ROWS[3]
    assert "ok SCP_Kanban_v0-6.md: backlog row(s) 901" in capsys.readouterr().out
    assert kanban_row.lint_row(r, 7) == []


@pytest.mark.parametrize("via", [904, 999])
def test_cb2_a_via_row_not_merged_is_refused(board, capsys, via):
    k, _, _ = board
    assert run(board, [902], [via]) == 1
    assert "not merged on the board" in capsys.readouterr().err
    assert sorted(p.name for p in k.glob("SCP_Kanban_v0-*.md")) == ["SCP_Kanban_v0-5.md"]


def test_cb3_a_row_not_backlog_is_left_and_said(board, capsys):
    k, _, _ = board
    assert run(board, [901, 904], [903]) == 0
    out = capsys.readouterr().out
    assert "row 904: State is not backlog (READY (x)" in out
    assert row(k, 904) == ROWS[3]
    assert run(board, [904], [903]) == 1          # v0-6 now: nothing closable → refused
    assert "no backlog row closed" in capsys.readouterr().err
    assert not (k / "SCP_Kanban_v0-7.md").exists()


def test_cb4_two_via_rows_and_the_unlinked_note(board, capsys):
    k, _, _ = board
    assert run(board, [901], [903, 905]) == 0
    state = row(k, 901).split(" | ")[4]
    assert state.startswith("done via row(s) 903, 905 (merged `abc12345`, `def67890`; close ")
    assert "note: via row 905's Item does not name row 901" in capsys.readouterr().out


def test_cb5_lock_held_and_close_unchanged(board, capsys):
    k, cfg, tmp = board
    with open(tmp / "k.lock", "a") as f:
        fcntl.flock(f.fileno(), fcntl.LOCK_EX)
        assert run(board, [901], [903]) == 2
    assert "not taken within" in capsys.readouterr().err
    assert not (k / "SCP_Kanban_v0-6.md").exists()
    assert kw.main(["close", "--by", "t", "--config", str(cfg), "--lock-wait", "0.3", "--row", "901",
                    "--sha", "abc12345", "--route", "r"]) == 1
    assert "State is not READY" in capsys.readouterr().err
