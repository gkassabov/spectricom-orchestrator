# filename: tests/test_kanban_auto_close_unread_1.py
"""KANBAN-AUTO-CLOSE-UNREAD-1 — the daemon's 📋 close line also names every number on the `## Kanban:` line that no row
reading took, so a row written in a shape the reader misses is seen at the merge (DRY-FLOOR-2's 1595 / 1596 were silent
until a hand census). Words only: nothing more is closed. Real run_loop over the scratch queue / board of
tests/test_kanban_auto_close_1.py.
  KU-1  "row 801 X-801; 802 X-802" → 801 closed, 802 left READY, the line names 802 and the rule
  KU-2  a line read whole → no ⚠ words (the close line is as before)
  KU-3  ORCH_KANBAN_UNREAD=off → no words; kanban_unread_of reads only the `## Kanban:` line
"""
from pathlib import Path

import pytest

from tests.test_kanban_auto_close_1 import BUNDLE, K, ROW  # noqa: E402
from tests.test_queue_park_red import git, queue_daemon  # noqa: E402,F401


@pytest.fixture
def k(tmp_path, monkeypatch):
    monkeypatch.delenv(queue_daemon.KANBAN_UNREAD_ENV, raising=False)
    return K(tmp_path, monkeypatch)


def test_ku1_an_unread_number_is_named(k, capsys):
    k.brief("801-x-1", ["src/a.ts"], extra="## Kanban: SCP_Kanban row 801 X-801; 802 X-802\n")
    d = k.run()
    said = d.completed[-1]["kanban"]
    assert "merged `" in k.row("801") and k.row("802") == ROW.format(n=802, state="READY (x)")
    assert said.startswith("closed in SCP_Kanban_v0-6.md: row(s) 801 → merged")
    assert "⚠ the '## Kanban:' line also names 802, which no row reading takes" in said
    assert "(KANBAN-AUTO-CLOSE-UNREAD-1)" in said and "KANBAN-AUTO-CLOSE-UNREAD-1" in capsys.readouterr().out


def test_ku2_a_line_read_whole_has_no_words(k):
    k.brief("801-x-bundle-1", ["src/a.ts"], extra=BUNDLE)
    d = k.run()
    assert "⚠" not in d.completed[-1]["kanban"]


def test_ku3_off_and_the_reader(k, monkeypatch, tmp_path):
    monkeypatch.setenv(queue_daemon.KANBAN_UNREAD_ENV, "off")
    k.brief("801-x-1", ["src/a.ts"], extra="## Kanban: SCP_Kanban row 801 X-801; 802 X-802\n")
    d = k.run()
    assert "⚠" not in d.completed[-1]["kanban"]
    monkeypatch.delenv(queue_daemon.KANBAN_UNREAD_ENV)
    b = tmp_path / "b.md"
    b.write_text("# 999 title\n## Kanban: row 801 A; 802 B, 2026-12-13\nbody 777\n")
    assert queue_daemon.kanban_unread_of(b) == ["802"]
    assert queue_daemon.kanban_unread_of(tmp_path / "missing.md") == []
