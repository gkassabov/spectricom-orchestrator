"""[PILOT-REFRESH-SCHEDULE-1] queue_daemon.py — the pilot refresh (scripts/pilot_refresh.py) every other day after a
PASSING nightly full gate, as a scheduler step between routes, and on demand (`queue_daemon.py pilot-refresh`).
George 2026-12-07 14:37 ET on O-1: "o1 is too much, may be we can do this every other day or on demand".
tmp_path ORCH_DIR, queue, state and config; the refresh itself is never run (its runner is replaced) and no process
is spawned (Popen replaced) — never the live queue, daemon, pilot or units.

  S-1  nightly PASS today, cadence met, idle, running → runs once, never before 03:45 (heavy-leg window) and
       never twice the same day
  S-2  a red (NEW FAILURES) nightly → not run, said once with the reason; the day is judged
  S-3  tonight's nightly not run yet → not judged; once it finishes PASS → runs
  S-4  a tester FREEZE marker → not today
  S-5  a STOP marker (~/_eos/<session>/STOP) → not today
  S-6  paused, or a full gate in hand → not judged
  S-7  admission busy (a route live) → not judged; runs when idle
  S-8  a scheduled refresh yesterday → not today (every other day)
  S-9  kill switch config/pilot-refresh.json {"scheduled": false} → never
  S-10 the pilot's repo has no nightly schedule → never
  S-11 `pilot-refresh --dry-run` → the plan only (pilot_refresh.py plan), nothing spawned
  S-12 `pilot-refresh` with a STOP marker → exit 3, nothing spawned
  S-13 `pilot-refresh --sha S` → `pilot_refresh.py run --sha S` detached (own session), log under logs/pilot-refresh/
  S-14 `pilot-refresh --bogus` → usage, exit 2
  S-15 an on-demand refresh holds the queue: pilot_refresh_busy() names it while its pid lives, None after
"""
import json
import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
import queue_daemon  # noqa: E402
import pilot_refresh as pr  # noqa: E402

SHA = "c" * 40


class Lab:
    def __init__(self, tmp_path, monkeypatch, nightly_repo="clinical-mp"):
        self.tmp = tmp_path
        self.orch = tmp_path / "spectricom-orchestrator"
        (self.orch / "state").mkdir(parents=True)
        (self.orch / "config").mkdir()
        self.queue = self.orch / "queue"
        self.cfg = self.orch / "config" / "repos.yaml"
        self.cfg.write_text(yaml.safe_dump({"repos": {nightly_repo: {"project_dir": str(tmp_path),
                                                                     "full_gate_nightly": "02:30"}}}))
        self.freeze = tmp_path / "scp-review" / "FREEZE"
        self.freeze.parent.mkdir()
        (self.orch / "config" / "pilot-refresh.json").write_text(json.dumps({"freeze_markers": [str(self.freeze)]}))
        monkeypatch.setattr(pr, "ORCH_DIR", self.orch)
        for name, val in (("ORCH_DIR", self.orch), ("QUEUE_DIR", self.queue), ("QUEUE_DONE", self.queue / "done"),
                          ("QUEUE_FAILED", self.queue / "failed"), ("QUEUE_STATE", self.orch / "queue-state.json"),
                          ("REPOS_CONFIG", self.cfg), ("LOG_DIR", tmp_path / "logs")):
            monkeypatch.setattr(queue_daemon, name, val)
        self.now = datetime(2026, 12, 9, 3, 50)
        monkeypatch.setattr(queue_daemon, "PILOT_REFRESH_CLOCK", lambda: self.now)
        monkeypatch.setattr(pr.Host, "now", lambda h: self.now)
        monkeypatch.setattr(pr.Host, "run", lambda h, argv, **kw: subprocess.CompletedProcess(argv, 1, "", None))
        self.idle = True
        monkeypatch.setattr(queue_daemon.admission, "admit", lambda repo, batch=None, **kw: (
            (True, "admitted") if self.idle else (False, "route limit — 1 live route(s)")))
        self.events = []
        self.d = queue_daemon.QueueDaemon()
        self.d.is_daemon, self.d.status = True, "running"
        self.d._run_pilot_refresh = lambda started: self.events.append(started) or 0

    def nightly(self, outcome="PASS", day=9, finished=True):
        d = {"repo": "clinical-mp", "sha": SHA, "trigger": "nightly", "outcome": outcome,
             "started_at": datetime(2026, 12, day, 2, 30).isoformat()}
        if finished:
            d["finished_at"] = datetime(2026, 12, day, 3, 26).isoformat()
        (self.orch / "state" / "full-gate-clinical-mp.json").write_text(json.dumps(d))

    def step(self, h=3, m=50, day=9):
        self.now = datetime(2026, 12, day, h, m)
        return self.d._pilot_refresh_step()


@pytest.fixture
def lab(tmp_path, monkeypatch):
    return Lab(tmp_path, monkeypatch)


def test_s1_due_runs_once_a_day(lab):
    lab.nightly()
    assert lab.step(3, 44) is False and lab.d.pilot_refresh_day is None and lab.events == []
    assert lab.step() is True and len(lab.events) == 1
    assert lab.step(4, 0) is False and lab.step(23, 0) is False and len(lab.events) == 1


def test_s2_red_nightly_never(lab, capsys):
    lab.nightly(outcome="NEW FAILURES")
    assert lab.step() is False and lab.step(5, 0) is False and lab.events == []
    out = capsys.readouterr().out
    assert out.count("pilot-refresh: not today") == 1 and "never refresh on a red or blocked nightly" in out


def test_s3_waits_for_tonights_nightly(lab):
    lab.nightly(day=8)
    assert lab.step(3, 46) is False and lab.d.pilot_refresh_day is None
    lab.nightly(finished=False)
    assert lab.step(3, 47) is False and lab.d.pilot_refresh_day is None
    lab.nightly()
    assert lab.step(3, 50) is True and len(lab.events) == 1


def test_s4_freeze_marker(lab, capsys):
    lab.nightly()
    lab.freeze.write_text("")
    assert lab.step() is False and lab.events == [] and "FREEZE" in capsys.readouterr().out


def test_s5_stop_marker(lab, capsys):
    lab.nightly()
    (lab.tmp / "_eos" / "s7core77").mkdir(parents=True)
    (lab.tmp / "_eos" / "s7core77" / "STOP").write_text("")
    assert lab.step() is False and lab.events == [] and "STOP marker" in capsys.readouterr().out


def test_s6_paused_or_full_gate_in_hand_not_judged(lab):
    lab.nightly()
    lab.d.status = "paused"
    assert lab.step() is False and lab.d.pilot_refresh_day is None
    lab.d.status, lab.d.full_gate_running = "running", {"repo": "clinical-mp"}
    assert lab.step() is False and lab.d.pilot_refresh_day is None
    lab.d.full_gate_running = None
    assert lab.step() is True


def test_s7_busy_waits_for_idle(lab):
    lab.nightly()
    lab.idle = False
    assert lab.step() is False and lab.d.pilot_refresh_day is None and lab.events == []
    lab.idle = True
    assert lab.step(4, 10) is True and lab.events == [datetime(2026, 12, 9, 4, 10)]


def test_s8_every_other_day(lab, capsys):
    lab.nightly()
    pr.write_json(lab.orch / "state" / "pilot-refresh.json", {"last_scheduled_day": "2026-12-08"})
    assert lab.step() is False and lab.events == [] and "every 2 days" in capsys.readouterr().out


def test_s9_kill_switch(lab):
    lab.nightly()
    (lab.orch / "config" / "pilot-refresh.json").write_text(json.dumps({"scheduled": False}))
    assert lab.step() is False and lab.events == [] and lab.d.pilot_refresh_day is None


def test_s10_no_nightly_schedule_never(tmp_path, monkeypatch):
    lab = Lab(tmp_path, monkeypatch, nightly_repo="yorsie")
    lab.nightly()
    assert lab.step() is False and lab.events == []


def test_s11_cli_dry_run_is_the_plan(lab, monkeypatch):
    calls = []
    monkeypatch.setattr(pr, "main", lambda argv, **kw: calls.append(argv) or 0)
    monkeypatch.setattr(queue_daemon.subprocess, "Popen", lambda *a, **k: pytest.fail("spawned"))
    assert queue_daemon.main(["pilot-refresh", "--dry-run"]) == 0 and calls == [["plan"]]
    assert queue_daemon.main(["pilot-refresh", "--dry-run", "--sha", SHA]) == 0 and calls[-1] == ["plan", "--sha", SHA]


def test_s12_cli_refuses_under_stop(lab, monkeypatch, capsys):
    (lab.orch / "STOP").write_text("")
    monkeypatch.setattr(queue_daemon.subprocess, "Popen", lambda *a, **k: pytest.fail("spawned"))
    assert queue_daemon.main(["pilot-refresh"]) == 3
    assert "pilot-refresh not started — STOP marker" in capsys.readouterr().out


def test_s13_cli_spawns_detached_run(lab, monkeypatch, capsys):
    seen = {}

    class P:
        pid = 4242

    def popen(argv, **kw):
        seen.update(argv=argv, **kw)
        return P()
    monkeypatch.setattr(queue_daemon.subprocess, "Popen", popen)
    assert queue_daemon.main(["pilot-refresh", "--sha", SHA]) == 0
    assert seen["argv"][-4:] == [str(lab.orch / "scripts" / "pilot_refresh.py"), "run", "--sha", SHA]
    assert seen["start_new_session"] is True
    log = Path(seen["env"]["PILOT_REFRESH_LOG"])
    assert log.parent == lab.tmp / "logs" / "pilot-refresh" and log.name.startswith("refresh-")
    assert "pid 4242" in capsys.readouterr().out


def test_s14_cli_usage(lab, capsys):
    assert queue_daemon.main(["pilot-refresh", "--bogus"]) == 2
    assert queue_daemon.main(["pilot-refresh", "--sha", "abc"]) == 2
    assert "pilot-refresh [--dry-run]" in capsys.readouterr().err


def test_s15_busy_while_its_pid_lives(lab):
    p = lab.orch / "state" / "pilot-refresh-running.json"
    assert queue_daemon.pilot_refresh_busy() is None
    p.write_text(json.dumps({"pid": os.getpid(), "trigger": "on-demand", "started_at": "2026-12-09T10:00:00",
                             "phase": "build"}))
    words = queue_daemon.pilot_refresh_busy()
    assert words and "a pilot refresh is running" in words and "no route fires over it" in words
    p.write_text(json.dumps({"pid": 2 ** 22 + 12345, "trigger": "on-demand"}))
    assert queue_daemon.pilot_refresh_busy() is None
