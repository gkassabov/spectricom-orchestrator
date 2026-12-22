# filename: tests/test_kanban_quiet_wait_1.py
"""[KANBAN-QUIET-WAIT-1] S7-CORE-92 Lane OE6 (rule #10, D-S7CORE56-27 (4)). A tmp_path orchestrator with its own
config; the daemon's state is a fake; no real sleep, lock, board or daemon.
  KQ-1  a route enqueued or fired less than 60 s ago: the wait lasts until 60 s, one line says why
  KQ-2  a queued route about to fire is waited for, then its own 60 s
  KQ-3  bounded: still busy at the limit ⇒ it goes on, said
  KQ-4  quiet, paused, waiting, or a queue that only waits on a dependency: no wait, no line
  KQ-5  another folder than the daemon's board: the daemon's state is not read; off is said
  KQ-6  state that cannot be read: no wait, said
  KQ-7  mint and close-backlog wait before any lock is taken; close and the daemon's close_rows never wait
"""
import sys
from datetime import datetime
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import kanban_write as kw  # noqa: E402

T0 = datetime(2026, 12, 21, 20, 23, 54).timestamp()


def iso(t):
    return datetime.fromtimestamp(t).isoformat()


class Env:
    def __init__(self, st, enq=None):
        self.st, self.enq, self.t, self.reads = st, enq or {}, T0, 0

    def now(self):
        return self.t

    def sleep(self, s):
        self.t += s

    def enqueued(self, orch):
        return self.enq

    def status(self, orch):
        self.reads += 1
        return self.st(self.t) if callable(self.st) else self.st


def idle(**kw_):
    return {"daemon_status": "running", "current_batch": None, "queue_count": 0, "waiting": None, **kw_}


def fired(t):
    return idle(current_batch={"started_at": iso(t)}, queue_count=1)


@pytest.fixture
def w(tmp_path, monkeypatch):
    monkeypatch.delenv("KANBAN_QUIET_WAIT", raising=False)
    (tmp_path / "orch" / "config").mkdir(parents=True)
    (tmp_path / "board").mkdir()
    (tmp_path / "orch/config/repos.yaml").write_text(yaml.safe_dump({"kanban_dir": str(tmp_path / "board")}))
    said = []

    def go(env, kdir=None):
        return kw.wait_quiet(kdir or tmp_path / "board", env=env, orch=tmp_path / "orch", say=said.append)
    go.said, go.tmp = said, tmp_path
    return go


@pytest.mark.parametrize("env, left, why", [
    (Env(idle(), {"x.md": iso(T0 - 10)}), 50, "enqueued 10 s ago"),
    (Env(fired(T0 - 6)), 54, "fired 6 s ago")])
def test_kq1_enqueued_or_fired(w, env, left, why):
    assert w(env) == pytest.approx(left, abs=1)
    assert len(w.said) == 1 and why in w.said[0] and "rule #10" in w.said[0]


def test_kq2_about_to_fire(w):
    env = Env(lambda t: idle(queue_count=1) if t < T0 + 12 else fired(T0 + 12))
    assert 70 <= w(env) <= 80
    assert len(w.said) == 1 and "about to fire" in w.said[0]


def test_kq3_bounded(w):
    assert w(Env(idle(queue_count=1))) == kw.QUIET_MAX_S
    assert len(w.said) == 2 and "still busy" in w.said[1]


@pytest.mark.parametrize("st", [idle(), fired(T0 - 600), idle(queue_count=2, daemon_status="paused"),
                                idle(queue_count=1, waiting="full gate"),
                                idle(queue_count=1, depends_waiting={"x.md": "y"})])
def test_kq4_quiet(w, st):
    assert w(Env(st, {"x.md": iso(T0 - 61)})) == 0 and w.said == []


def test_kq5_other_board_and_off(w, monkeypatch):
    env = Env(fired(T0))
    assert w(env, w.tmp) == 0 and env.reads == 0 and w.said == []
    monkeypatch.setenv("KANBAN_QUIET_WAIT", "off")
    assert w(env) == 0 and env.reads == 0 and "KANBAN_QUIET_WAIT=off" in w.said[0]


@pytest.mark.parametrize("st", [{}, lambda t: 1 / 0])
def test_kq6_not_measured(w, st):
    assert w(Env(st)) == 0 and len(w.said) == 1 and "not measured" in w.said[0]


def test_kq7_who_waits(w, monkeypatch, tmp_path):
    seen = []
    monkeypatch.setattr(kw, "wait_quiet", lambda kdir: seen.append("wait"))
    monkeypatch.setattr(kw, "_take", lambda p, s: seen.append("lock"))           # not taken ⇒ exit 2, nothing written
    row = tmp_path / "row.txt"
    row.write_text("| NEW | `A` | x |")
    cfg = ["--by", "t", "--config", str(tmp_path / "orch/config/repos.yaml")]
    assert kw.main(["mint", *cfg, "--row-file", str(row)]) == 2 and seen == ["wait", "lock"]
    seen.clear()
    assert kw.main(["close-backlog", *cfg, "--row", "5", "--via-row", "6"]) == 2 and seen == ["wait", "lock"]
    seen.clear()
    assert kw.main(["close", *cfg, "--row", "5", "--sha", "abcdef1", "--route", "r"]) == 2 and seen == ["lock"]
    seen.clear()
    assert kw.close_rows(["5"], "abcdef1", "r", "daemon", tmp_path / "orch/config/repos.yaml")[0] == 2
    assert seen == ["lock"]
