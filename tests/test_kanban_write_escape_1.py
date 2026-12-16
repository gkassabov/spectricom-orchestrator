# filename: tests/test_kanban_write_escape_1.py
"""KANBAN-WRITE-ESCAPE-1 — S7-CORE-85 Lane ORCH4 (dream DR-2026-12-15-4; George 2026-12-16 09:42 ET "agree with the rest
of the recs"). The 12-14 EOS mint was refused 3x for a `|` in leg summaries (L-677 broken again). `kanban_write.py
mint` escapes inside cells instead: `|` → `\\|`, a line break → `<br>`, a runner tally "5 passed | 1 skipped" stays
one cell; one `escaped N` line. Only unescapable text is refused. Everything under tmp_path.

  KE-1  a raw `|` and a two-line row file are escaped and minted; `escaped 3` printed; the row lints clean on the board
  KE-2  vitest's "Tests  5 passed | 1 skipped (6)" in the State cell stays one cell (` \\| `)
  KE-3  a spaced ` | ` that is no tally → refused "unescapable", nothing written; two `| NEW |` rows in one file refused
  KE-4  KANBAN_ESCAPE=off → today's refusals (raw `|`, more than one line)
  KE-5  prefire's Kanban reader keeps `\\|` inside its cell: the State column of an escaped row reads READY
  KE-6  kanban_row.lint_row passes `\\|`; a raw `|` is still a lint problem
"""
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT))
import kanban_row  # noqa: E402
import kanban_write as kw  # noqa: E402
import prefire  # noqa: E402

HEAD = "| # | Item | Why | Brief | State | Executor | Gate notes |\n|---|---|---|---|---|---|---|\n"
ROW = "| {n} | `X-{n}` (t) | why | `b` | READY (x) | `m` | targeted |"
NEW = "| NEW | `NEW-ONE-1` (t) | why | `b` | READY (dry run 3 passed) | `m` | targeted |"


@pytest.fixture
def board(tmp_path, monkeypatch):
    monkeypatch.delenv(kw.ESCAPE_VAR, raising=False)
    k = tmp_path / "canon"
    k.mkdir()
    (k / "SCP_Kanban_v0-5.md").write_text("# SCP Kanban\n\n" + HEAD + "\n".join(ROW.format(n=n) for n in (801, 802))
                                          + "\n")
    cfg = tmp_path / "repos.yaml"
    cfg.write_text(yaml.safe_dump({"kanban_dir": str(k), "kanban_locks": [str(tmp_path / "k.lock"),
                                                                          str(tmp_path / "c.lock")]}))
    return k, cfg, tmp_path


def mint(board, *texts):
    k, cfg, tmp = board
    args = ["mint", "--by", "test lane", "--config", str(cfg), "--lock-wait", "0.3"]
    for i, r in enumerate(texts):
        f = tmp / f"row{i}.txt"
        f.write_text(r + "\n")
        args += ["--row-file", str(f)]
    return kw.main(args)


def board_row(k, n):
    text = (k / "SCP_Kanban_v0-6.md").read_text()
    return next(l for l in text.split("\n") if l.startswith(f"| {n} |"))


def test_ke1_raw_pipe_and_line_break_are_escaped(board, capsys):
    k, _, _ = board
    assert mint(board, NEW.replace("why", "lrow|row-27 and a|b").replace("targeted", "line one\nline two")) == 0
    out = capsys.readouterr().out
    assert "escaped 3\n" in out and "Escaped 3 character(s) in cells" in out
    row = board_row(k, 803)
    assert "lrow\\|row-27 and a\\|b" in row and "line one<br>line two" in row
    assert kanban_row.lint_row(row, 7) == []


def test_ke2_runner_tally_stays_one_cell(board, capsys):
    k, _, _ = board
    assert mint(board, NEW.replace("READY (dry run 3 passed)", "READY (GREEN Tests  5 passed | 1 skipped (6))")) == 0
    row = board_row(k, 803)
    assert "5 passed \\| 1 skipped (6)" in row and len(kanban_row.split_cells(row)) == 7
    assert "escaped 1" in capsys.readouterr().out


def test_ke3_unescapable_is_refused(board, capsys):
    k, _, _ = board
    assert mint(board, NEW.replace("why", "a | b")) == 1
    assert "unescapable" in capsys.readouterr().err
    assert sorted(p.name for p in k.glob("SCP_Kanban_v0-*.md")) == ["SCP_Kanban_v0-5.md"]
    assert mint(board, NEW + "\n" + NEW) == 1
    assert "more than one '| NEW |' row" in capsys.readouterr().err


def test_ke4_escape_off_keeps_todays_refusals(board, capsys, monkeypatch):
    monkeypatch.setenv(kw.ESCAPE_VAR, "off")
    assert mint(board, NEW.replace("why", "lrow|row-27")) == 1
    assert "raw '|' inside a cell" in capsys.readouterr().err
    assert mint(board, NEW.replace("targeted", "a\nb")) == 1
    assert "more than one line" in capsys.readouterr().err


def test_ke5_prefire_reader_keeps_escaped_pipe_in_its_cell():
    text = ("| # | Item | Why | Brief | State | Executor | Gate notes |\n|---|---|---|---|---|---|---|\n"
            "| 1800 | `A-1` (x\\|y) | w\\|z | `b` | READY (5 passed \\| 1 skipped) | m | t |\n")
    assert prefire.kanban_states(text, "1800") == ["READY (5 passed \\| 1 skipped)"]


def test_ke6_lint_reads_escaped_pipe():
    assert kanban_row.lint_row("| 1800 | a\\|b | c |", 3) == []
    assert any("raw '|'" in p for p in kanban_row.lint_row("| 1800 | a|b | c |", 3))
