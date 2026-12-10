# filename: tests/test_kanban_auto_close_1.py
"""KANBAN-AUTO-CLOSE-1 — on a merged PASS the queue daemon writes `merged <sha>` into the route's Kanban row(s).

LESSONS L-758 (George 2026-12-09 19:18 ET "Yes to P1–P5"): 10+ merged routes' rows were still READY at the 12-09 EOS.
Right after a route returns exit 0 with its log saying merged and canon_assert.route_merged naming the commit, every
READY row its `## Kanban:` line names becomes "merged `<sha8>` (auto-close …; route <stem>; …) · was READY" through
scripts/kanban_write.py (Kanban locks, copy-forward, lint). The daemon runs its real run_loop over the scratch queue of
tests/test_queue_park_red.py; each route is stubbed and really merged with git; the board is a scratch copy.

  AC-1  a merged bundle closes both its rows, lower case, with the merge commit; the entry says so; v0-5 → Old/
  AC-2  exit 0 with nothing merged, a red route → nothing written
  AC-3  a row not READY is left and said; ORCH_KANBAN_AUTO_CLOSE=off → nothing written
  AC-4  a Kanban lock another holder keeps → one line, nothing written, the queue goes on
  AC-5  prefire's A1 reads a closed row as not READY
"""
import fcntl
import json
from datetime import datetime
from pathlib import Path

import pytest
import yaml

from tests.test_queue_park_red import PRODUCT, Q, git, queue_daemon  # noqa: F401
import prefire  # noqa: E402

HEAD = "| # | Item | Why | Brief | State | Executor | Gate notes |\n|---|---|---|---|---|---|---|\n"
ROW = "| {n} | `X-{n}` (t) | why | `b` | {state} | `m` | targeted |"


class K(Q):
    """Q, whose passing routes really merge (a merge commit on main) and log the merge line, over a scratch board."""

    def __init__(self, tmp_path, monkeypatch):
        super().__init__(tmp_path, monkeypatch)
        self.canon = tmp_path / "canon"
        self.canon.mkdir()
        (self.canon / "SCP_Kanban_v0-5.md").write_text(
            "# SCP Kanban\n\n" + HEAD + "\n".join(ROW.format(n=n, state="READY (x)") for n in (801, 802, 803)) + "\n")
        cfg = yaml.safe_load(self.cfg.read_text())
        cfg.update(kanban_dir=str(self.canon), kanban_locks=[str(tmp_path / "k.lock"), str(tmp_path / "c.lock")])
        self.cfg.write_text(yaml.safe_dump(cfg))
        monkeypatch.setattr(queue_daemon, "KANBAN_CLOSE_LOCK_WAIT_S", 0.3)
        monkeypatch.delenv(queue_daemon.KANBAN_CLOSE_ENV, raising=False)
        self.merge = True
        self.d._run_route = self._merging_route

    def _merging_route(self, cmd, batch_name, log_path):
        code = self._route(cmd, batch_name, log_path)
        stem = Path(batch_name).stem
        if code == 0 and self.merge:
            git(self.repo, "checkout", "-q", "-b", f"orch-mp-{stem}", "main")
            git(self.repo, "commit", "-q", "--allow-empty", "-m", f"route {stem}")
            git(self.repo, "checkout", "-q", "main")
            git(self.repo, "merge", "-q", "--no-ff", f"orch-mp-{stem}", "-m", f"fix: {stem}")
            with open(log_path, "a") as f:
                f.write(f"🔀 Merged orch-mp-{stem} → main (fix: {stem})\n🏁 FINAL STATUS: passed | gate: PASS\n")
        return code

    def board(self):
        files = sorted(self.canon.glob("SCP_Kanban_v0-*.md"))
        return files[-1].name, files[-1].read_text()

    def row(self, n):
        return next(l for l in self.board()[1].split("\n") if l.startswith(f"| {n} |"))


@pytest.fixture
def k(tmp_path, monkeypatch):
    return K(tmp_path, monkeypatch)


BUNDLE = "## Kanban: SCP_Kanban row 801 X-801 (bundled with SCP_Kanban row 802 X-802)\n"


def test_ac1_a_merged_bundle_closes_both_rows(k, capsys):
    k.brief("801-x-bundle-1", ["src/a.ts"], extra=BUNDLE)
    d = k.run()
    sha = git(k.repo, "rev-parse", "main")
    name, text = k.board()
    assert name == "SCP_Kanban_v0-6.md" and (k.canon / "Old" / "SCP_Kanban_v0-5.md").exists()
    for n in ("801", "802"):
        assert f"| merged `{sha[:8]}` (auto-close " in k.row(n) and "route 801-x-bundle-1" in k.row(n), k.row(n)
    assert k.row("803") == ROW.format(n=803, state="READY (x)")
    assert "MERGED" not in k.row("801")
    said = d.completed[-1]["kanban"]
    assert said.startswith("closed in SCP_Kanban_v0-6.md: row(s) 801, 802 → merged") and sha[:8] in said
    assert f"📋 Kanban: 801-x-bundle-1.md: closed in SCP_Kanban_v0-6.md" in capsys.readouterr().out


def test_ac2_nothing_merged_or_red_writes_nothing(k):
    k.merge = False
    k.brief("801-x-bundle-1", ["src/a.ts"], extra=BUNDLE)
    d = k.run()
    assert k.board()[0] == "SCP_Kanban_v0-5.md" and "not closed" in d.completed[-1]["kanban"]
    k.d.status = "running"
    k.merge = True
    k.brief("803-y-1", ["src/b.ts"], extra="## Kanban: SCP_Kanban row 803\n")
    k.script["803-y-1.md"] = PRODUCT
    k.run()
    assert k.board()[0] == "SCP_Kanban_v0-5.md" and "READY (x)" in k.row("803")


def test_ac3_a_row_not_ready_is_left_and_the_switch_off(k, monkeypatch):
    (k.canon / "SCP_Kanban_v0-5.md").write_text((k.canon / "SCP_Kanban_v0-5.md").read_text().replace(
        ROW.format(n=802, state="READY (x)"), ROW.format(n=802, state="backlog (x)")))
    k.brief("801-x-bundle-1", ["src/a.ts"], extra=BUNDLE)
    d = k.run()
    assert "merged `" in k.row("801") and "backlog (x)" in k.row("802")
    assert "row 802: State is not READY" in d.completed[-1]["kanban"]
    monkeypatch.setenv(queue_daemon.KANBAN_CLOSE_ENV, "off")
    k.d.status = "running"
    k.brief("803-y-1", ["src/b.ts"], extra="## Kanban: SCP_Kanban row 803\n")
    k.run()
    assert "READY (x)" in k.row("803") and k.d.completed[-1]["kanban"].startswith("auto-close off")


def test_ac4_a_held_lock_is_one_line_and_the_queue_goes_on(k):
    k.brief("801-x-bundle-1", ["src/a.ts"], extra=BUNDLE)
    k.brief("803-y-1", ["src/b.ts"], extra="## Kanban: SCP_Kanban row 803\n")
    with open(k.tmp / "k.lock", "a") as f:
        fcntl.flock(f.fileno(), fcntl.LOCK_EX)
        d = k.run()
    assert k.fired == ["801-x-bundle-1.md", "803-y-1.md"]
    assert k.board()[0] == "SCP_Kanban_v0-5.md" and all("not taken within" in e["kanban"] for e in d.completed)


def test_ac5_prefire_reads_a_closed_row_as_not_ready(k, monkeypatch):
    k.brief("801-x-bundle-1", ["src/a.ts"], extra=BUNDLE)
    k.run()
    monkeypatch.setattr(prefire, "REPOS_CONFIG", k.cfg)
    b = k.tmp / "again.md"
    b.write_text("#!queue repo=cmp\n## Kanban: SCP_Kanban row 801\n")
    fail, _ = prefire.check_kanban(b)
    assert fail and "row 801 is 'merged " in fail and "not READY" in fail, fail   # A1 strips the backticks
