"""[RESTART-DEAD-PID-START-1] + [RESTART-START-HOLD-KEEP-1] S7-CORE-85 Lane ORCH: 2026-12-15 a WSL reboot at 02:20 killed
queue-daemon pid 431302; at 09:10 scripts/restart_daemon.py read the stale status (daemon_status=running, pid 431302
DEAD), said "no live daemon pid in the status (431302); nothing stopped", exited 1 and started nothing. RA-3 (George
2026-11-28 10:13 ET "yes on ra 1-8": a change that only adds a check). Run only against a fake daemon (FakeIo): no test
starts, stops, pauses or resumes a real daemon — subprocess and os.kill raise for the whole file.
  DP-1  12-15 replay: stale "running" status, recorded pid dead, queue empty → start at once, no stop, no pause, no
        wait, exit 0
  DP-2  dead pid with work queued: the new daemon's start:queue-non-empty pause is resumed → running
  DP-3  mode pause with a dead pid: no `pause` sent (no daemon to read it), start, exit 0
  DP-4  no pid recorded at all (None / 0 / True) → treated as no daemon: start
  DP-5  the daemon dies while the script waits for the window → started, never sent SIGTERM
  DP-6  --plan with a dead pid: read-only, says it would start one
  DP-7  a live pid still takes the old path (stop, then start) — negative control
  SH-1  after the start, paused start:dirty-tree:<repo> or start:route-branch:<repo> (a dead route's repo) → never
        resumed, one restart-stall alert, exit 3
  SH-2  START_QUEUED is queue_daemon.START_PAUSED_REASON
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
    def __init__(self, st=None, after_start=None, dead=True, die_after_polls=None, busy_polls=0):
        self.st = {"daemon_status": "running", "paused_reason": None, "pid": 431302, "queue": [],
                   "current_batch": None, "side_batch": None, "consecutive_count": 0,
                   "config": {"max_consecutive": 100}}
        self.st.update(st or {})
        self.after_start = after_start or {"daemon_status": "running", "paused_reason": None}
        self.alive_pids = set() if dead else {self.st["pid"]}
        self.die_after_polls, self.busy_polls = die_after_polls, busy_polls
        self.calls, self.pushes, self.t, self.polls = [], [], 0.0, 0
        self.orch_dir = ROOT

    def status(self):
        self.calls.append(("status",))
        self.polls += 1
        if self.die_after_polls is not None and self.polls > self.die_after_polls:
            self.alive_pids.discard(431302)
        if self.busy_polls > 0:
            self.busy_polls -= 1
            return {**self.st, "current_batch": {"file": "x.md"}}
        return dict(self.st)

    def status_line(self):
        return "daemon_status=%s paused_reason=%s | pid %s" % (self.st["daemon_status"],
                                                               self.st["paused_reason"] or "-", self.st["pid"])

    def cli(self, *args):
        self.calls.append(("cli",) + args)
        s = self.st
        if args == ("pause",):
            s.update(daemon_status="paused", paused_reason="operator")
            return 0, "pause → paused"
        if args[0] == "resume":
            reason = args[args.index("--reason") + 1] if "--reason" in args else None
            if s["daemon_status"] != "paused" or (reason and reason != s["paused_reason"]):
                return 1, "not that pause"
            s.update(daemon_status="running", paused_reason=None)
            return 0, "resume → running"
        return 2, "usage"

    def alive(self, pid):
        return pid in self.alive_pids

    def term(self, pid):
        self.calls.append(("term", pid))
        self.alive_pids.discard(pid)

    def start(self):
        self.calls.append(("start",))
        self.alive_pids.add(3153)
        self.st.update(pid=3153, **self.after_start)
        return 0, "daemon started: 3153"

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


def test_dp1_reboot_replay_starts_at_once():
    io = FakeIo()
    rc, lines = run(io)
    assert rc == rd.EXIT_RUNNING, lines
    assert ("start",) in io.calls and not any(c[0] == "term" for c in io.calls)
    assert cli_calls(io) == [] and io.pushes == []
    assert any("no daemon runs: the status records pid 431302, not alive" in l for l in lines), lines
    assert any("new daemon pid 3153: running" in l for l in lines), lines
    assert not any("nothing stopped" in l for l in lines)


def test_dp2_dead_pid_with_queued_work_resumes_the_start_pause():
    io = FakeIo(st={"queue": ["00a.md", "00b.md"]},
                after_start={"daemon_status": "paused", "paused_reason": "start:queue-non-empty"})
    rc, _ = run(io, wait=10)
    assert rc == rd.EXIT_RUNNING
    assert cli_calls(io) == [("resume", "--reason", "start:queue-non-empty")]


def test_dp3_mode_pause_sends_no_pause_to_a_dead_daemon():
    io = FakeIo()
    rc, _ = run(io, mode="pause")
    assert rc == rd.EXIT_RUNNING and ("pause",) not in cli_calls(io) and ("start",) in io.calls


@pytest.mark.parametrize("pid", [None, 0, True, "431302"])
def test_dp4_no_usable_pid_is_no_daemon(pid):
    io = FakeIo(st={"pid": pid})
    rc, lines = run(io)
    assert rc == rd.EXIT_RUNNING and ("start",) in io.calls and not any(c[0] == "term" for c in io.calls)


def test_dp5_dies_while_waiting_is_started_never_signalled():
    io = FakeIo(dead=False, busy_polls=5, die_after_polls=2)
    rc, lines = run(io)
    assert rc == rd.EXIT_RUNNING and ("start",) in io.calls
    assert not any(c[0] == "term" for c in io.calls)
    assert any("is no longer alive — nothing to stop; starting one" in l for l in lines), lines


def test_dp6_plan_with_a_dead_pid_is_read_only():
    io = FakeIo()
    lines = []
    assert rd.Restart(io, say=lines.append).plan() == 0
    assert {c[0] for c in io.calls} == {"status"}
    assert "not alive — no daemon runs; would start one at once" in lines[0], lines


def test_dp7_negative_control_a_live_pid_is_stopped_then_started():
    io = FakeIo(dead=False)
    rc, _ = run(io)
    assert rc == rd.EXIT_RUNNING
    kinds = [c[0] for c in io.calls if c[0] in ("term", "start")]
    assert kinds == ["term", "start"]


@pytest.mark.parametrize("hold", ["start:dirty-tree:clinical-mp", "start:route-branch:clinical-mp"])
def test_sh1_a_dead_routes_start_hold_is_never_resumed(hold):
    io = FakeIo(after_start={"daemon_status": "paused", "paused_reason": hold})
    rc, lines = run(io)
    assert rc == rd.EXIT_STALLED and cli_calls(io) == []
    assert len(io.pushes) == 1 and io.pushes[0][1] == "restart-stall:3153"
    assert any("a hold the daemon set over a dead route's repo" in l for l in lines), lines


def test_sh2_start_queued_is_the_daemons_start_pause():
    assert rd.START_QUEUED == queue_daemon.START_PAUSED_REASON
