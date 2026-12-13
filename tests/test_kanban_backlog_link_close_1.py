# filename: tests/test_kanban_backlog_link_close_1.py
"""KANBAN-BACKLOG-LINK-CLOSE-1 — the close the daemon and the CLI run also closes the backlog rows a closed row says it
"closes" ("closes backlog row N" / "closes backlog rows N, M and K"), once every row saying so reads merged. Only
"closes" links: "authors backlog row N" (1501 authored half of 1489) never closes anything. Scratch board under tmp_path.
  LC-1  closing 911 (Item "closes backlog row 901") → 911 merged and 901 "done via row(s) 911 (merged …; auto-close …)"
  LC-2  two rows close 902; closing one leaves 902 backlog and says so; closing the second closes 902 via both
  LC-3  "authors backlog row 903" closes nothing; "closes backlog rows 904 and 905" closes both
  LC-4  KANBAN_BACKLOG_LINK_CLOSE=off → only the READY rows close; a linked row that is not backlog is left and said
  LC-5  close_rows (the daemon's entry) carries it
"""
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import kanban_write as kw  # noqa: E402

HEAD = "| # | Item | Why | Brief | State | Executor | Gate notes |\n|---|---|---|---|---|---|---|\n"
B = "| {n} | `BACK-{n}` (ORCH tier) | why | not authored | backlog (candidate) | - | - |"
R = "| {n} | `ROW-{n}` ({item}) | why | `b{n}.md` | {state} | `m` | t |"


def make(tmp_path, rows):
    k = tmp_path / "canon"
    k.mkdir()
    (k / "SCP_Kanban_v0-5.md").write_text("# SCP Kanban\n\n" + HEAD + "\n".join(rows) + "\n")
    cfg = tmp_path / "repos.yaml"
    cfg.write_text(yaml.safe_dump({"kanban_dir": str(k), "kanban_locks": [str(tmp_path / "k.lock"),
                                                                          str(tmp_path / "c.lock")]}))
    return k, cfg


def close(cfg, rows, sha="1234abcd"):
    args = ["close", "--by", "test lane", "--config", str(cfg), "--lock-wait", "0.3", "--sha", sha, "--route", "r1"]
    for r in rows:
        args += ["--row", str(r)]
    return kw.main(args)


def state(k, n):
    newest = kw.newest(k)[1]
    line = next(l for l in newest.read_text().split("\n") if l.startswith(f"| {n} |"))
    return line.split(" | ")[4]


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    monkeypatch.delenv(kw.LINK_CLOSE_ENV, raising=False)


def test_lc1_a_closed_row_closes_the_backlog_row_it_names(tmp_path):
    k, cfg = make(tmp_path, [B.format(n=901), R.format(n=911, item="closes backlog row 901", state="READY (x)")])
    assert close(cfg, [911]) == 0
    assert state(k, 911).startswith("merged `1234abcd`")
    s = state(k, 901)
    assert s.startswith("done via row(s) 911 (merged `1234abcd`; auto-close ") and s.endswith(" · was backlog")
    head = (k / "SCP_Kanban_v0-6.md").read_text().split("\n")[2]
    assert "Backlog row(s) 901 → done via the rows that close them" in head


def test_lc2_every_closer_must_be_merged(tmp_path, capsys):
    k, cfg = make(tmp_path, [B.format(n=902),
                             R.format(n=912, item="closes backlog row 902", state="READY (x)"),
                             R.format(n=913, item="closes backlog row 902", state="READY (x)")])
    assert close(cfg, [912]) == 0
    assert "backlog row 902: row(s) 913 that close it are not merged yet — left" in capsys.readouterr().out
    assert state(k, 902).startswith("backlog")
    assert close(cfg, [913], sha="5678ef90") == 0
    assert state(k, 902).startswith("done via row(s) 912, 913 (merged `1234abcd`, `5678ef90`; auto-close ")


def test_lc3_authors_never_closes_and_lists_do(tmp_path):
    k, cfg = make(tmp_path, [B.format(n=903), B.format(n=904), B.format(n=905),
                             R.format(n=914, item="authors backlog row 903", state="READY (x)"),
                             R.format(n=915, item="closes backlog rows 904 and 905", state="READY (x)")])
    assert close(cfg, [914, 915]) == 0
    assert state(k, 903).startswith("backlog")
    assert state(k, 904).startswith("done via row(s) 915") and state(k, 905).startswith("done via row(s) 915")
    assert kw.link_targets("closes backlog rows 1490, 1491 and 1492; authors backlog row 1489") == ["1490", "1491",
                                                                                                    "1492"]


def test_lc4_off_switch_and_a_linked_row_not_backlog(tmp_path, monkeypatch, capsys):
    k, cfg = make(tmp_path, [B.format(n=906), R.format(n=907, item="t", state="READY (y)"),
                             R.format(n=916, item="closes backlog row 906", state="READY (x)"),
                             R.format(n=917, item="closes backlog row 907", state="READY (x)")])
    monkeypatch.setenv(kw.LINK_CLOSE_ENV, "off")
    assert close(cfg, [916]) == 0
    assert state(k, 906).startswith("backlog")
    monkeypatch.delenv(kw.LINK_CLOSE_ENV)
    assert close(cfg, [917]) == 0
    assert "row 907: State is not backlog (READY (y)" in capsys.readouterr().out
    assert state(k, 907) == "READY (y)"


def test_lc5_close_rows_carries_it(tmp_path):
    k, cfg = make(tmp_path, [B.format(n=908), R.format(n=918, item="closes backlog row 908", state="READY (x)")])
    code, line = kw.close_rows([918], "9abc0def", "r2", "queue daemon", config=cfg, lock_wait_s=0.3)
    assert code == 0 and line.startswith("closed in SCP_Kanban_v0-6.md: row(s) 918 → merged `9abc0def`")
    assert state(k, 908).startswith("done via row(s) 918 (merged `9abc0def`; auto-close ")
    assert "by queue daemon) · was backlog" in state(k, 908)
