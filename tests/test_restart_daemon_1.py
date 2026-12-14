"""[DAEMON-RESTART-SCRIPT-1] dream DR-2026-12-14-5 (F13: 2026-12-14 01:06:41 the session restart script's bare resume
was refused at max-consecutive:100 and the queue sat 19 min); RA-3 (George 2026-11-28 10:13 ET "yes on ra 1-8": a
change that only adds a check). scripts/restart_daemon.py, run here only against a fake daemon (FakeIo): no test starts,
stops, pauses or resumes a real daemon — subprocess and os.kill are made to raise for the whole file.
  RD-1  quiet (running, queue empty, no batch) → stop the recorded pid, start, running → exit 0, no resume, no alert
  RD-2  waits for the window; not quiet within the bound → exit 1, nothing stopped, no pause in mode empty
  RD-3  F13 replay: after the start, paused start:queue-non-empty with the count at the cap 100 → resume
        --reset-consecutive --reason start:queue-non-empty → running, no alert (DAEMON-RESTART-CAP-RESET-1)
  RD-4  a start: pause below the cap → resume --reason <it>; the resume landing on max-consecutive → the reset step
  RD-5  still not running after the reset → one alert (kind restart-stall, keyed on the new pid) with the command, exit 3
  RD-6  a George-only stop after the start, or a pause that is not this restart's → never resumed; alerted, exit 3
  RD-7  mode pause: already paused → refused (rule #19), nothing else; otherwise pause → wait for no batch → restart
        → resume its own operator pause → running
  RD-8  the old pid will not stop → abort, its own pause resumed, the start script never run
  RD-9  --plan is read-only (status reads only); the real Io's commands name queue_daemon.py and the start script
"""
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT))
import restart_daemon as rd  # noqa: E402
import queue_daemon  # noqa: E402


@pytest.fixture(autouse=True)
def no_real_world(monkeypatch):
    def boom(*a, **k):
        raise AssertionError("a test reached the real world: %r" % (a,))
    monkeypatch.setattr(subprocess, "run", boom)
    monkeypatch.setattr(os, "kill", boom)


class FakeIo:
    def __init__(self, st=None, after_start=None, busy_polls=0, stubborn=False, reset_works=True):
        self.st = {"daemon_status": "running", "paused_reason": None, "pid": 1, "queue": [], "current_batch": None,
                   "side_batch": None, "consecutive_count": 0, "config": {"max_consecutive": 100}}
        self.st.update(st or {})
        self.after_start = after_start or {"daemon_status": "running", "paused_reason": None}
        self.busy_polls, self.stubborn, self.reset_works = busy_polls, stubborn, reset_works
        self.calls, self.pushes, self.alive_pids, self.t = [], [], {1}, 0.0
        self.cap_on_resume = False
        self.orch_dir = ROOT

    def status(self):
        self.calls.append(("status",))
        if self.busy_polls > 0:
            self.busy_polls -= 1
            return {**self.st, "current_batch": {"file": "x.md"}}
        return dict(self.st)

    def status_line(self):
        return "daemon_status=%s paused_reason=%s | pid %s alive" % (self.st["daemon_status"],
                                                                     self.st["paused_reason"] or "-", self.st["pid"])

    def cli(self, *args):
        self.calls.append(("cli",) + args)
        s = self.st
        if args == ("pause",):
            s.update(daemon_status="paused", paused_reason="operator")
            return 0, "pause → paused"
        if args[0] == "resume":
            reset = "--reset-consecutive" in args
            reason = args[args.index("--reason") + 1] if "--reason" in args else None
            if s["daemon_status"] != "paused" or (reason and reason != s["paused_reason"]):
                return 1, "not that pause"
            if reset:
                if self.reset_works:
                    s.update(daemon_status="running", paused_reason=None, consecutive_count=0)
                return 0, "resume --reset-consecutive → %s" % s["daemon_status"]
            if self.cap_on_resume or s["consecutive_count"] >= s["config"]["max_consecutive"]:
                s.update(paused_reason="max-consecutive:%d" % s["config"]["max_consecutive"],
                         consecutive_count=s["config"]["max_consecutive"])
                return 1, "resume refused — max-consecutive:100 still reached; use `resume --reset-consecutive`"
            s.update(daemon_status="running", paused_reason=None)
            return 0, "resume → running"
        return 2, "usage"

    def alive(self, pid):
        return pid in self.alive_pids

    def term(self, pid):
        self.calls.append(("term", pid))
        if not self.stubborn:
            self.alive_pids.discard(pid)

    def start(self):
        self.calls.append(("start",))
        self.alive_pids.add(2)
        self.st.update(pid=2, **self.after_start)
        return 0, "daemon started: 2"

    def push(self, text, key):
        self.pushes.append((text, key))
        return "owner alert pushed"

    def sleep(self, s):
        self.t += s

    def now(self):
        self.t += 1
        return self.t


def run(io, mode="empty", wait=100):
    lines = []
    return rd.Restart(io, mode, wait_max_s=wait, poll_s=5, say=lines.append).run(), lines


def cli_calls(io):
    return [c[1:] for c in io.calls if c[0] == "cli"]


def test_rd1_quiet_restart_running():
    io = FakeIo()
    rc, lines = run(io)
    assert rc == rd.EXIT_RUNNING and ("term", 1) in io.calls and ("start",) in io.calls
    assert cli_calls(io) == [] and io.pushes == []
    assert any("new daemon pid 2: running" in l for l in lines), lines


def test_rd2_waits_then_bounded():
    io = FakeIo(busy_polls=3)
    assert run(io)[0] == rd.EXIT_RUNNING and sum(1 for c in io.calls if c == ("status",)) >= 4
    io = FakeIo(st={"queue": ["00x.md"]})
    rc, lines = run(io, wait=30)
    assert rc == rd.EXIT_NOT_RESTARTED and not any(c[0] in ("term", "start") for c in io.calls)
    assert cli_calls(io) == [] and "nothing stopped" in lines[-1]


def test_rd3_f13_cap_reset_is_gemmas_step():
    io = FakeIo(after_start={"daemon_status": "paused", "paused_reason": "start:queue-non-empty",
                             "consecutive_count": 100})
    rc, lines = run(io)
    assert rc == rd.EXIT_RUNNING and io.pushes == []
    assert cli_calls(io) == [("resume", "--reset-consecutive", "--reason", "start:queue-non-empty")]
    assert any("Gemma's step, rule #6 / D-S7CORE71-04 rule A" in l for l in lines)


def test_rd4_resume_then_reset_when_the_resume_hits_the_cap():
    io = FakeIo(after_start={"daemon_status": "paused", "paused_reason": "start:queue-non-empty",
                             "consecutive_count": 3})
    assert run(io)[0] == rd.EXIT_RUNNING and cli_calls(io) == [("resume", "--reason", "start:queue-non-empty")]
    io = FakeIo(after_start={"daemon_status": "paused", "paused_reason": "start:queue-non-empty",
                             "consecutive_count": 3})
    io.cap_on_resume = True                         # the bare resume lands on the cap: max-consecutive:100, refused
    rc, _ = run(io)
    assert rc == rd.EXIT_RUNNING
    assert cli_calls(io) == [("resume", "--reason", "start:queue-non-empty"),
                             ("resume", "--reset-consecutive", "--reason", "max-consecutive:100")]


def test_rd5_still_not_running_alerts_once():
    io = FakeIo(after_start={"daemon_status": "paused", "paused_reason": "max-consecutive:100",
                             "consecutive_count": 100}, reset_works=False)
    rc, _ = run(io)
    assert rc == rd.EXIT_STALLED and len(io.pushes) == 1
    text, key = io.pushes[0]
    assert key == "restart-stall:2" and "not running after the daemon restart (pid 1 -> 2)" in text
    assert "resume --reset-consecutive --reason max-consecutive:100" in text, text


def test_rd6_george_stop_and_foreign_pause_never_resumed():
    stop = queue_daemon.OWNER_STOP_PREFIXES[0][0] + "00x.md"
    io = FakeIo(after_start={"daemon_status": "paused", "paused_reason": stop})
    rc, lines = run(io)
    assert rc == rd.EXIT_STALLED and cli_calls(io) == [] and len(io.pushes) == 1
    assert "owner-resume" in io.pushes[0][0] and any("a stop only George lifts" in l for l in lines)
    io = FakeIo(after_start={"daemon_status": "paused", "paused_reason": "operator"})
    rc, lines = run(io)
    assert rc == rd.EXIT_STALLED and cli_calls(io) == [] and any("not this restart's pause" in l for l in lines)


def test_rd7_mode_pause():
    io = FakeIo(st={"daemon_status": "paused", "paused_reason": "operator"})
    rc, lines = run(io, mode="pause")
    assert rc == rd.EXIT_NOT_RESTARTED and cli_calls(io) == [] and not any(c[0] == "term" for c in io.calls)
    io = FakeIo(st={"queue": ["00a.md"]}, busy_polls=2, after_start={"daemon_status": "paused",
                                                                    "paused_reason": "operator"})
    rc, _ = run(io, mode="pause")
    assert rc == rd.EXIT_RUNNING
    assert cli_calls(io) == [("pause",), ("resume", "--reason", "operator")]


def test_rd8_stubborn_pid_aborts():
    io = FakeIo(st={"queue": ["00a.md"]}, stubborn=True)
    rc, _ = run(io, mode="pause")
    assert rc == rd.EXIT_NOT_RESTARTED and ("start",) not in io.calls
    assert cli_calls(io) == [("pause",), ("resume", "--reason", "operator")]


def test_rd9_plan_is_read_only_and_real_io_commands(monkeypatch):
    io = FakeIo()
    lines = []
    assert rd.Restart(io, say=lines.append).plan() == 0
    assert {c[0] for c in io.calls} == {"status"} and "read-only, nothing changed" in lines[0]
    seen = []
    monkeypatch.setattr(subprocess, "run", lambda argv, **k: seen.append((argv, k.get("cwd"))) or
                        subprocess.CompletedProcess(argv, 0, "daemon started: 9\n", ""))
    monkeypatch.setenv(rd.START_VAR, "/tmp/start-fake.sh")
    real = rd.Io(ROOT)
    real.cli("status", "--json")
    real.start()
    assert seen[0][0][1:] == ["queue_daemon.py", "status", "--json"] and seen[0][1] == ROOT
    assert seen[1][0] == ["bash", "/tmp/start-fake.sh"]
