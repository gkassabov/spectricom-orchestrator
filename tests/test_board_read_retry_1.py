# filename: tests/test_board_read_retry_1.py
"""[BOARD-READ-RETRY-1] S7-CORE-92 Lane OE6. Route 000000mb1 was refused at its fire (2026-12-21 20:24:00, "no
SCP_Kanban_v*.md in …") while kanban_write.py was replacing the board. tmp_path boards only; no real sleep.
  BR-1  the replay: the board moves to Old/ between the listing and the per-name question, and A1 still reads it
  BR-2  no board at the first read, one at the next: A1 passes, after one wait
  BR-3  still no board: the refusal is today's, word for word, after the bounded waits
  BR-4  a board that cannot be read is read again; still unreadable is today's refusal
  BR-5  a row not READY, or missing, is refused at once — no second read
  BR-6  a board first absent, then there with the row not READY, is refused: the retry never passes what A1 refuses
  BR-7  no canon folder at all, or PREFIRE_BOARD_RETRY=off: one read
  BR-8  KROWS reads through the same reader
  BR-9  list_root: files only, sorted, [] for a missing folder
"""
import os
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import canon_assert  # noqa: E402
import prefire  # noqa: E402

HEAD = "# Kanban\n\n| # | Item | State |\n|---|---|---|\n"


def board(state="READY", other="READY"):
    return HEAD + "| 105 | `A-1` | %s |\n| 106 | `B-1` | %s |\n" % (state, other)


@pytest.fixture
def w(tmp_path, monkeypatch):
    class W:
        canon = tmp_path / "canon"
        brief = tmp_path / "b.md"
        sleeps: list = []
        on_sleep = staticmethod(lambda n: None)
    W.sleeps = []
    (W.canon / "Old").mkdir(parents=True)
    cfg = tmp_path / "repos.yaml"
    cfg.write_text(yaml.safe_dump({"kanban_dir": str(W.canon)}))
    monkeypatch.setattr(prefire, "REPOS_CONFIG", cfg)
    monkeypatch.delenv("PREFIRE_BOARD_RETRY", raising=False)
    monkeypatch.delenv("PREFIRE_KANBAN_ROWS", raising=False)
    W.brief.write_text("#!queue repo=orchestrator\n\n# X\n\n## Kanban: SCP_Kanban row 105 A-1 (bundled with SCP_Kanban row 106 B-1)\n")

    def sleep(s):
        W.sleeps.append(s)
        W.on_sleep(len(W.sleeps))
    monkeypatch.setattr("time.sleep", sleep)
    return W


def put(w, n, text):
    (w.canon / ("SCP_Kanban_v0-%d.md" % n)).write_text(text)


def missing(w):
    return "A1 KANBAN — SCP_Kanban row 105 is unreadable (no SCP_Kanban_v*.md in %s), not READY" % w.canon


def test_br1_the_replay(w, monkeypatch):
    put(w, 2559, board())
    old, real = w.canon / "SCP_Kanban_v0-2559.md", Path.is_file

    def is_file(self):                                       # the writer lands between the listing and this question
        if self.name == old.name and old.exists():
            put(w, 2560, board())
            os.replace(old, w.canon / "Old" / old.name)
        return real(self)
    monkeypatch.setattr(Path, "is_file", is_file)
    fail, row = prefire.check_kanban(w.brief)
    assert fail is None and "row 105 READY" in row and w.sleeps == []


def test_br2_a_board_at_the_next_read(w):
    w.on_sleep = lambda n: put(w, 2560, board())
    assert prefire.check_kanban(w.brief) == (None, "SCP_Kanban row 105 READY (SCP_Kanban_v0-2560.md)")
    assert len(w.sleeps) == 1


def test_br3_still_no_board(w):
    assert prefire.check_kanban(w.brief) == (missing(w), "")
    assert w.sleeps == list(prefire.BOARD_READ_WAITS_S) and 3 <= sum(w.sleeps) <= 10


@pytest.mark.parametrize("heals", [True, False])
def test_br4_unreadable(w, monkeypatch, heals):
    put(w, 9, board())
    real, bad = Path.read_text, [True]

    def read_text(self, *a, **k):
        if self.name.startswith("SCP_Kanban") and bad[0]:
            raise PermissionError("held")
        return real(self, *a, **k)
    monkeypatch.setattr(Path, "read_text", read_text)
    w.on_sleep = lambda n: bad.__setitem__(0, not heals)
    fail, row = prefire.check_kanban(w.brief)
    if heals:
        assert fail is None and len(w.sleeps) == 1
    else:
        assert fail == ("A1 KANBAN — SCP_Kanban row 105 is unreadable (SCP_Kanban_v0-9.md unreadable in %s), not READY"
                        % w.canon) and w.sleeps == list(prefire.BOARD_READ_WAITS_S)


@pytest.mark.parametrize("text, says", [(board("backlog"), "not READY"), (HEAD + "| 107 | `C` | READY |\n", "is missing from")])
def test_br5_refused_at_once(w, monkeypatch, text, says):
    put(w, 9, text)
    reads, real = [], canon_assert.list_root
    monkeypatch.setattr(canon_assert, "list_root", lambda c: reads.append(c) or real(c))
    assert says in prefire.check_kanban(w.brief)[0]
    assert w.sleeps == [] and len(reads) == 1


def test_br6_the_retry_passes_nothing_a1_refuses(w):
    w.on_sleep = lambda n: put(w, 9, board("merged `abcdef12`"))
    assert "not READY" in prefire.check_kanban(w.brief)[0] and len(w.sleeps) == 1


def test_br7_one_read(w, monkeypatch):
    monkeypatch.setenv("PREFIRE_BOARD_RETRY", "off")
    assert prefire.check_kanban(w.brief)[0] == missing(w) and w.sleeps == []
    monkeypatch.delenv("PREFIRE_BOARD_RETRY")
    (w.canon / "Old").rmdir()
    w.canon.rmdir()
    assert prefire.check_kanban(w.brief)[0] == missing(w) and w.sleeps == []


def test_br8_krows(w):
    w.on_sleep = lambda n: put(w, 9, board())
    assert prefire.kanban_line_problems(w.brief) == [] and len(w.sleeps) == 1
    put(w, 10, board(other="backlog"))
    out = prefire.kanban_line_problems(w.brief)
    assert len(out) == 1 and "row 106" in out[0] and len(w.sleeps) == 1


def test_br9_list_root(tmp_path):
    for n in ("b.md", "a.md"):
        (tmp_path / n).write_text("x")
    (tmp_path / "Old").mkdir()
    (tmp_path / "gone.md").symlink_to(tmp_path / "nowhere")
    assert canon_assert.list_root(tmp_path) == ["a.md", "b.md"]
    assert canon_assert.list_root(tmp_path / "none") == []
