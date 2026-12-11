# filename: tests/test_queue_depth_2.py
"""QUEUE-DEPTH-2 (first slice) — retro S7-CORE-78 fix 4 (George 2026-12-10 15:55 ET "G1-5 Aligned", G-1): the signal an
authoring spawner reads BEFORE the queue drains. 12-09: lanes were spawned only once the queue was empty — 252 min over
10 gaps of > 10 min. `queue_daemon.py depth` = briefs in queue/*.md that are not the one firing; exit 1 when below the
floor (2, ORCH_QUEUE_DEPTH_MIN), 0 otherwise; `status --json` carries `queue_depth`. Read-only.
  QD-1  an empty queue is low: exit 1, a 📉 line naming the floor
  QD-2  the firing brief is not counted: 2 queued + 1 firing → 0 (✅); 1 queued + 1 firing → 1 (📉)
  QD-3  queue/held/**, failed/, done/ are not counted
  QD-4  ORCH_QUEUE_DEPTH_MIN moves the floor; a junk value keeps 2
  QD-5  status --json carries queue_depth; status line 1 is unchanged (no depth text on it)
  QD-6  read-only: no file in the queue moves, the state file is unchanged; a bad argument is usage, exit 2
Every path is under tmp_path (tests.test_control_scope.Daemon).
"""

import json
from datetime import datetime

import pytest

import queue_daemon
from tests.test_control_scope import Daemon


@pytest.fixture
def daemon(tmp_path, monkeypatch):
    monkeypatch.delenv(queue_daemon.QUEUE_DEPTH_ENV, raising=False)
    return Daemon(tmp_path, monkeypatch)


def _firing(daemon, name):
    d = daemon.d
    d.is_daemon = True
    d.status = "running"
    d.current_batch = {"file": name, "started_at": datetime.now().isoformat()}
    d._save_state()


def test_QD1_an_empty_queue_is_low(daemon, capsys):
    daemon.d._save_state()
    assert queue_daemon.main(["depth"]) == 1
    out = capsys.readouterr().out.strip()
    assert out == "📉 queue depth 0 (queued, not firing) < 2 — author the next bundle now (QUEUE-DEPTH-2)"


def test_QD2_the_firing_brief_is_not_counted(daemon, capsys):
    for s in ("001-a", "002-b", "003-c"):
        daemon.brief(s)
    _firing(daemon, "001-a.md")
    assert queue_daemon.main(["depth"]) == 0
    assert capsys.readouterr().out.strip() == "✅ queue depth 2 (queued, not firing; firing 001-a.md) ≥ 2"
    (daemon.queue / "003-c.md").unlink()
    assert queue_daemon.main(["depth", "--json"]) == 1
    dp = json.loads(capsys.readouterr().out)
    assert dp == {"queued": 1, "briefs": ["002-b.md"], "firing": "001-a.md", "min": 2, "low": True}


def test_QD3_held_failed_and_done_are_not_counted(daemon):
    daemon.brief("001-a")
    for sub in ("held/parked", "held/depends-on", "held/prefire", "failed", "done"):
        p = daemon.queue / sub
        p.mkdir(parents=True, exist_ok=True)
        (p / "009-x.md").write_text("#!queue repo=r\n")
    dp = queue_daemon.queue_depth(queue_daemon.read_persisted_state())
    assert (dp["queued"], dp["briefs"], dp["firing"], dp["low"]) == (1, ["001-a.md"], None, True)


@pytest.mark.parametrize("env, floor, low", [("0", 0, False), ("1", 1, False), ("3", 3, True), ("two", 2, True),
                                             ("-1", 2, True), ("", 2, True)])
def test_QD4_the_floor_is_configurable(daemon, monkeypatch, env, floor, low):
    daemon.brief("001-a")
    monkeypatch.setenv(queue_daemon.QUEUE_DEPTH_ENV, env)
    dp = queue_daemon.queue_depth({})
    assert (dp["min"], dp["low"]) == (floor, low)


def test_QD5_status_json_carries_it_and_line_1_is_unchanged(daemon, capsys):
    daemon.brief("001-a")
    daemon.brief("002-b")
    daemon.d._save_state()
    assert queue_daemon.main(["status", "--json"]) == 0
    r = json.loads(capsys.readouterr().out)
    assert r["queue_depth"] == {"queued": 2, "briefs": ["001-a.md", "002-b.md"], "firing": None, "min": 2,
                                "low": False}
    assert queue_daemon.main(["status"]) == 0
    line1 = capsys.readouterr().out.split("\n", 1)[0]
    assert "queue depth" not in line1 and "QUEUE-DEPTH-2" not in line1


def test_QD6_read_only_and_usage(daemon, capsys):
    daemon.brief("001-a")
    daemon.d._save_state()
    before = (sorted(p.name for p in daemon.queue.rglob("*")), daemon.state_file.read_text())
    assert queue_daemon.main(["depth"]) == 1 and queue_daemon.main(["depth", "--json"]) == 1
    assert (sorted(p.name for p in daemon.queue.rglob("*")), daemon.state_file.read_text()) == before
    capsys.readouterr()
    assert queue_daemon.main(["depth", "--bogus"]) == 2
    assert "Usage: python3 queue_daemon.py depth [--json]" in capsys.readouterr().err
