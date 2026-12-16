# filename: tests/test_kanban_mint_lint_1.py
"""KANBAN-MINT-LINT-1 — the repo's one Kanban minter lints every row before it writes (scripts/kanban_write.py mint).

George 2026-12-09 19:18 ET "Yes to P1–P5" (retro S7-CORE-77 P5): 1354 KANBAN-ROW-LINT-1 landed scripts/kanban_row.py,
but every session still mints with its own copy (kanban-mint.py, mint3.py) and none calls the lint (L-749: a missing
trailing " |" and a raw "|" in a cell failed two mints). `kanban_write.py mint` is the minter: one copy-forward bump
under the Kanban locks, each row numbered after the board's highest and linted against the board's own header first.
Everything is under tmp_path (a scratch board, scratch lock files).

  KM-1  two rows minted: v0-6 holds them after the highest row, a change block under the title, v0-5 in Old/
  KM-2  a raw '|' in a cell, a missing trailing ' |', a State not READY, upper-case MERGED → refused, nothing written
  KM-3  --expect that is not the next row → refused; the next version already on disk → exit 2
  KM-4  a lock another holder keeps → exit 2 within --lock-wait, nothing written
  KM-5  the close half: a READY row → lower-case merged `<sha8>`, linted; a row not READY or missing → refused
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
NEW = "| NEW | `NEW-ONE-1` (t) | why | `b` | READY (dry run 3 passed) | `m` | targeted |"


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


def mint(board, *rows, extra=()):
    k, cfg, tmp = board
    args = ["mint", "--by", "test lane", "--config", str(cfg), "--lock-wait", "0.3", *extra]
    for i, r in enumerate(rows):
        f = tmp / f"row{i}.txt"
        f.write_text(r + "\n")
        args += ["--row-file", str(f)]
    return kw.main(args)


def test_km1_rows_minted_after_the_highest(board, capsys):
    k, _, _ = board
    assert mint(board, NEW, NEW.replace("NEW-ONE-1", "NEW-TWO-1")) == 0
    text = (k / "SCP_Kanban_v0-6.md").read_text()
    lines = text.split("\n")
    assert lines[0] == "# SCP Kanban" and lines[2].startswith("## v0-6 — test lane (") and "803, 804" in lines[2]
    assert "| 803 | `NEW-ONE-1` (t)" in text and "| 804 | `NEW-TWO-1` (t)" in text
    assert text.index("| 802 |") < text.index("| 803 |") < text.index("| 804 |")
    assert (k / "Old" / "SCP_Kanban_v0-5.md").exists() and not (k / "SCP_Kanban_v0-5.md").exists()
    assert "ok SCP_Kanban_v0-6.md: row(s) 803, 804 minted READY" in capsys.readouterr().out


@pytest.mark.parametrize("row, why", [
    (NEW.replace("why", "lrow | row-27"), "unescapable"),   # [KANBAN-WRITE-ESCAPE-1] a raw `|` is escaped now
    (NEW[:-2], "does not end with ' |'"),
    (NEW.replace("READY (dry run 3 passed)", "backlog"), "State does not start READY"),
    (NEW.replace("READY (dry run 3 passed)", "READY (re-cut of a MERGED row)"), "upper-case MERGED"),
    (NEW.replace("| NEW |", "| 900 |"), "does not start with '| NEW | '")])
def test_km2_a_bad_row_is_refused_and_nothing_written(board, capsys, row, why):
    k, _, _ = board
    assert mint(board, NEW, row) == 1
    assert why in capsys.readouterr().err
    assert sorted(p.name for p in k.glob("SCP_Kanban_v0-*.md")) == ["SCP_Kanban_v0-5.md"]


def test_km3_expect_and_an_existing_next_version(board, capsys, monkeypatch):
    k, _, _ = board
    assert mint(board, NEW, extra=("--expect", "900")) == 1 and "the next row is 803" in capsys.readouterr().err
    (k / "SCP_Kanban_v0-6.md").write_text("someone else")          # another writer's bump, seen after the read
    monkeypatch.setattr(kw, "newest", lambda kdir: (5, k / "SCP_Kanban_v0-5.md"))
    assert mint(board, NEW) == 2 and "exists already" in capsys.readouterr().err
    assert (k / "SCP_Kanban_v0-6.md").read_text() == "someone else"


def test_km4_a_held_lock_is_exit_2(board, capsys):
    k, _, tmp = board
    with open(tmp / "c.lock", "a") as f:
        fcntl.flock(f.fileno(), fcntl.LOCK_EX)
        assert mint(board, NEW) == 2
    assert "not taken within 0.3s" in capsys.readouterr().err
    assert not (k / "SCP_Kanban_v0-6.md").exists()


def test_km5_close_writes_lower_case_merged(board, capsys):
    k, cfg, _ = board
    assert kw.main(["close", "--row", "801", "--sha", "abcdef1234567", "--route", "00000801-x-1", "--by", "t",
                    "--config", str(cfg)]) == 0
    text = (k / "SCP_Kanban_v0-6.md").read_text()
    row = next(l for l in text.split("\n") if l.startswith("| 801 |"))
    assert "| merged `abcdef12` (auto-close " in row and "route 00000801-x-1" in row and row.endswith(" |")
    assert "MERGED" not in row and "| 802 | `X-802` (t) | why | `b` | READY (x) |" in text
    assert kw.main(["close", "--row", "801", "--sha", "abcdef1", "--route", "r", "--by", "t", "--config", str(cfg)]) == 1
    assert "State is not READY" in capsys.readouterr().err
    assert kw.main(["close", "--row", "999", "--sha", "abcdef1", "--route", "r", "--by", "t", "--config", str(cfg)]) == 1
