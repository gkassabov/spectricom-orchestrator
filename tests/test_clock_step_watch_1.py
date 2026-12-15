"""[DAEMON-CLOCK-STEP-WATCH-1] S7-CORE-85 Lane ORCH2 — 2026-12-15 the WSL wall clock stepped BACK ~0.8 s mid-gate
(Lane RED, Medplum / docker stamps 14:40:51.517Z → 14:40:50.709Z); Medplum's not-before check refused the SIT afterAll
token and the catch-up full gate went BLOCKED, and nothing on the pipeline said the clock had moved. A thread beside the
daemon loop now watches wall − monotonic; a drop of CLOCK_STEP_BACK_S or more is logged, recorded and alerted (record
only), and `status` says it. RA-3 (only adds a check). No verdict, pause or route changes.
  CS-1  clock_step: a 0.81 s drop is a step (back_s 0.81); 0.1 s is not; a forward jump (host sleep) is not
  CS-2  the 12-15 replay on the thread with scripted clocks: one log line, state/clock-steps.json, one record-only
        owner alert `clock-step` (no toast); the readings after it are steady → nothing more
  CS-3  status line 1 says the newest step of the last 24 h (and how many); --json carries clock_steps; none → no
        segment and []
  CS-4  the record keeps the newest CLOCK_STEPS_KEEP; an unreadable file is []
  CS-5  ORCH_CLOCK_WATCH=off → no thread; main() starts it beside the loop and ends it with the loop
  CS-6  owner_alert knows the kind and records it only
ORCH_DIR, the queue and the state are tmp_path; the real state/ is never read or written.
"""
import json
import sys
import threading
import types
from datetime import datetime, timedelta
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import owner_alert  # noqa: E402
import queue_daemon  # noqa: E402


@pytest.fixture
def orch(tmp_path, monkeypatch):
    orch = tmp_path / "orch"
    (orch / "state").mkdir(parents=True)
    queue = orch / "queue"
    cfg = tmp_path / "repos.yaml"
    cfg.write_text(yaml.safe_dump({"repos": {}}))
    for name, val in (("ORCH_DIR", orch), ("QUEUE_DIR", queue), ("QUEUE_DONE", queue / "done"),
                      ("QUEUE_FAILED", queue / "failed"), ("QUEUE_STATE", tmp_path / "queue-state.json"),
                      ("REPOS_CONFIG", cfg), ("LOG_DIR", tmp_path / "logs")):
        monkeypatch.setattr(queue_daemon, name, val)
    monkeypatch.delenv(queue_daemon.CLOCK_WATCH_VAR, raising=False)
    monkeypatch.delenv("OWNER_ALERT", raising=False)
    monkeypatch.delenv("OWNER_ALERT_DIR", raising=False)
    return orch


def alerts(orch):
    return [json.loads(p.read_text()) for p in sorted((orch / "state" / "owner-alerts").glob("*.json"))]


def test_cs1_step_or_not():
    s = queue_daemon.clock_step(100.0, 99.19, datetime(2026, 12, 15, 9, 40, 50, 709000).timestamp())
    assert s["back_s"] == 0.81 and s["at"] == "2026-12-15T09:40:50.709"
    assert queue_daemon.clock_step(100.0, 99.9, 0.0) is None
    assert queue_daemon.clock_step(100.0, 400.0, 0.0) is None          # wall jumped forward (sleep / resume)


class Script:
    """wall and mono read in pairs: the offset (wall − mono) steps back 0.808 s at the third reading."""
    def __init__(self):
        self.t, self.walls = 0, [1765809650.0, 1765809655.0, 1765809659.192, 1765809665.0, 1765809670.0]
        self.monos = [1000.0, 1005.0, 1010.0, 1015.808, 1020.808]
        self.done = threading.Event()
        self.reads = 0

    def wall(self):
        return self.walls[min(self.t, len(self.walls) - 1)]

    def mono(self):
        v = self.monos[min(self.t, len(self.monos) - 1)]
        self.t += 1
        self.reads += 1
        if self.t >= len(self.monos):
            self.done.set()
        return v


def test_cs2_replay_on_the_thread(orch, capsys):
    sc = Script()
    d = types.SimpleNamespace(status="running")
    stop = threading.Event()
    t = queue_daemon.start_clock_watch(d, every_s=0.01, wall=sc.wall, mono=sc.mono, stop=stop)
    assert sc.done.wait(5)
    stop.set()
    t.join(5)
    out = capsys.readouterr().out
    assert out.count("⏱ CLOCK STEP: the wall clock stepped BACK 0.81 s") == 1, out
    steps = json.loads((orch / "state" / queue_daemon.CLOCK_STEPS_NAME).read_text())
    assert len(steps) == 1 and steps[0]["back_s"] == 0.808
    al = alerts(orch)
    assert len(al) == 1 and al[0]["kind"] == "clock-step" and al[0]["toast"] == owner_alert.RECORD_ONLY_TOAST


def test_cs3_status_says_it(orch, capsys):
    now = datetime.now()
    rec = [{"at": (now - timedelta(hours=30)).isoformat(timespec="milliseconds"), "back_s": 2.0},
           {"at": (now - timedelta(hours=3)).isoformat(timespec="milliseconds"), "back_s": 0.5},
           {"at": (now - timedelta(hours=1)).isoformat(timespec="milliseconds"), "back_s": 0.808}]
    assert queue_daemon.main(["status"]) == 0
    assert "clock stepped back" not in capsys.readouterr().out.splitlines()[0]
    assert queue_daemon.main(["status", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["clock_steps"] == []
    (orch / "state" / queue_daemon.CLOCK_STEPS_NAME).write_text(json.dumps(rec))
    assert queue_daemon.main(["status"]) == 0
    line1 = capsys.readouterr().out.splitlines()[0]
    assert f"⏱ clock stepped back 0.81 s at {rec[-1]['at'][5:19].replace('T', ' ')} (2 in 24 h)" in line1, line1
    assert queue_daemon.main(["status", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["clock_steps"] == rec
    assert queue_daemon.clock_step_line(rec, now=now + timedelta(hours=25)) == ""


def test_cs4_keep_and_unreadable(orch, monkeypatch):
    monkeypatch.setattr(queue_daemon, "owner_push", lambda kind, text, key=None: "pushed")
    f = orch / "state" / queue_daemon.CLOCK_STEPS_NAME
    f.write_text("{not json")
    assert queue_daemon.clock_steps() == []
    for i in range(queue_daemon.CLOCK_STEPS_KEEP + 3):
        queue_daemon.record_clock_step({"at": f"2026-12-15T10:{i // 60:02d}:{i % 60:02d}.000", "back_s": 0.3})
    steps = json.loads(f.read_text())
    assert len(steps) == queue_daemon.CLOCK_STEPS_KEEP and steps[-1]["at"] == "2026-12-15T10:00:52.000"


def test_cs5_off_switch_and_main(orch, monkeypatch):
    monkeypatch.setenv(queue_daemon.CLOCK_WATCH_VAR, "off")
    assert queue_daemon.start_clock_watch(types.SimpleNamespace(status="running")) is None
    monkeypatch.delenv(queue_daemon.CLOCK_WATCH_VAR)
    started = []
    real = queue_daemon.start_clock_watch
    monkeypatch.setattr(queue_daemon, "start_clock_watch", lambda d: started.append(real(d, every_s=0.01)) or started[-1])
    monkeypatch.setattr(queue_daemon, "start_auth_watch", lambda d: None)
    monkeypatch.setattr(queue_daemon.QueueDaemon, "run_loop", lambda self: None)
    assert queue_daemon.main([]) == 0
    t = started[0]
    t.join(5)
    assert not t.is_alive()


def test_cs6_owner_alert_kind():
    assert queue_daemon.CLOCK_STEP_KIND in owner_alert.KINDS
    assert queue_daemon.CLOCK_STEP_KIND in owner_alert.RECORD_ONLY_KINDS
