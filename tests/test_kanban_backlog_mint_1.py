# filename: tests/test_kanban_backlog_mint_1.py
"""KANBAN-BACKLOG-MINT-1 — `scripts/kanban_write.py mint --state backlog`: the repo's one Kanban minter mints backlog
rows too (it minted READY only; G-1's four backlog rows — George 2026-12-10 15:55 ET "G1-5 Aligned" — were refused
"State does not start READY" and stayed in a lane's notes). Same copy-forward bump, same Kanban locks, same lint against
the board's own header. Everything is under tmp_path (a scratch board, scratch lock files).
  KB-1  two backlog rows minted after the highest row; the change block says "minted backlog"; v0-5 in Old/
  KB-2  in backlog mode a READY row, an upper-case BACKLOG row, a raw '|' or a missing ' |' is refused, nothing written
  KB-3  the default (READY) mode still refuses a backlog row, exactly as before (KM-2's words)
  KB-4  a lock another holder keeps → exit 2, nothing written (the same locks as a READY mint)
  KB-5  the daemon's close never flips a backlog row (State is not READY — left)
  KB-6  an unknown --state is usage (argparse exit 2); mint_edit refuses it too
"""
import fcntl
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import kanban_write as kw  # noqa: E402

HEAD = "| # | Item | Why | Brief | State | Executor | Gate notes |\n|---|---|---|---|---|---|---|\n"
ROW = "| {n} | `X-{n}` (t) | why | `b` | {state} | `m` | targeted |"
BACK = "| NEW | `QUEUE-DEPTH-9` (G-1) | why | not authored | backlog (candidate; not READY) | - | - |"


@pytest.fixture
def board(tmp_path):
    k = tmp_path / "canon"
    k.mkdir()
    body = "# SCP Kanban\n\n" + HEAD + "\n".join(ROW.format(n=n, state="READY (x)") for n in (801, 802)) + "\n"
    (k / "SCP_Kanban_v0-5.md").write_text(body)
    cfg = tmp_path / "repos.yaml"
    cfg.write_text(yaml.safe_dump({"kanban_dir": str(k), "kanban_locks": [str(tmp_path / "k.lock"),
                                                                          str(tmp_path / "c.lock")]}))
    return k, cfg, tmp_path


def mint(board, *rows, state="backlog"):
    k, cfg, tmp = board
    args = ["mint", "--by", "test lane", "--config", str(cfg), "--lock-wait", "0.3"]
    if state:
        args += ["--state", state]
    for i, r in enumerate(rows):
        f = tmp / f"row{i}.txt"
        f.write_text(r + "\n")
        args += ["--row-file", str(f)]
    return kw.main(args)


def versions(k):
    return sorted(p.name for p in k.glob("SCP_Kanban_v0-*.md"))


def test_kb1_backlog_rows_minted_after_the_highest(board, capsys):
    k, _, _ = board
    assert mint(board, BACK, BACK.replace("QUEUE-DEPTH-9", "STEM-TIER-9")) == 0
    text = (k / "SCP_Kanban_v0-6.md").read_text()
    lines = text.split("\n")
    assert lines[2].startswith("## v0-6 — test lane (") and "803, 804 minted backlog" in lines[2]
    assert "| 803 | `QUEUE-DEPTH-9` (G-1) | why | not authored | backlog (candidate; not READY) | - | - |" in text
    assert "| 804 | `STEM-TIER-9` (G-1)" in text
    assert text.index("| 802 |") < text.index("| 803 |") < text.index("| 804 |")
    assert (k / "Old" / "SCP_Kanban_v0-5.md").exists() and versions(k) == ["SCP_Kanban_v0-6.md"]
    assert "ok SCP_Kanban_v0-6.md: row(s) 803, 804 minted backlog" in capsys.readouterr().out


@pytest.mark.parametrize("row, why", [
    (BACK.replace("backlog (candidate; not READY)", "READY (dry run 3 passed)"), "State does not start backlog"),
    (BACK.replace("backlog (candidate; not READY)", "`BACKLOG` (candidate)"), "State does not start backlog"),
    (BACK.replace("backlog (candidate; not READY)", "Backlog"), "State does not start backlog"),
    (BACK.replace("why", "a | b"), "unescapable"),   # [KANBAN-WRITE-ESCAPE-1] a raw `|` is escaped now
    (BACK[:-2], "does not end with ' |'"),
    (BACK.replace("| - | - |", "| - |"), "cells; the table has 7")])
def test_kb2_a_bad_backlog_row_is_refused_and_nothing_written(board, capsys, row, why):
    k, _, _ = board
    assert mint(board, BACK, row) == 1
    assert why in capsys.readouterr().err
    assert versions(k) == ["SCP_Kanban_v0-5.md"] and not (k / "Old").exists()


@pytest.mark.parametrize("state", [None, "READY"])
def test_kb3_the_ready_mode_is_unchanged(board, capsys, state):
    k, _, _ = board
    assert mint(board, BACK, state=state) == 1
    assert "State does not start READY (rule #10: a row is minted READY)" in capsys.readouterr().err
    assert versions(k) == ["SCP_Kanban_v0-5.md"]


def test_kb4_a_held_lock_is_exit_2(board, capsys):
    k, _, tmp = board
    with open(tmp / "k.lock", "a") as f:
        fcntl.flock(f.fileno(), fcntl.LOCK_EX)
        assert mint(board, BACK) == 2
    assert "not taken within" in capsys.readouterr().err and versions(k) == ["SCP_Kanban_v0-5.md"]


def test_kb5_the_close_leaves_a_backlog_row(board, capsys):
    k, cfg, _ = board
    assert mint(board, BACK) == 0
    rc, line = kw.close_rows(["803"], "0123456789abcdef", "00000x-route", "queue daemon", config=cfg, lock_wait_s=0.3)
    assert rc == kw.EXIT_REFUSED and "row 803: State is not READY" in line
    assert "| 803 | `QUEUE-DEPTH-9` (G-1) | why | not authored | backlog (candidate; not READY) |" in \
        (k / "SCP_Kanban_v0-6.md").read_text()
    assert versions(k) == ["SCP_Kanban_v0-6.md"]


def test_kb6_an_unknown_state_is_usage(board):
    with pytest.raises(SystemExit) as e:
        mint(board, BACK, state="DRAFTED")
    assert e.value.code == 2
    with pytest.raises(kw.Refused) as r:
        kw.mint_edit([BACK], state="done")
    assert r.value.code == kw.EXIT_USAGE
