"""[RESTART-SYSTEMD-UNIT-1] S7-CORE-85 Lane ORCH4 — the queue daemon's systemd user unit is enabled while a hand-started
daemon runs; the start script's pgrep pattern `python3 -u queue_daemon[.]py` does not match the unit's command line, so a
second daemon could start. RA-3 (a change that only adds a check) + Gemma's quiet-window restart authority.
scripts/restart_daemon.py, run here only against a fake daemon (UnitIo): subprocess and os.kill raise for the whole file.
  RU-1  is_daemon_cmdline: both shapes are daemon runs (hand-started, the unit's absolute path, a flag); a CLI call
        (status / enqueue), another interpreter or another script is not
  RU-2  scan_daemon_pids reads /proc/<pid>/cmdline (a fake /proc): only daemon runs, sorted
  RU-3  unit enabled, the live daemon is a hand-started one → SIGTERM its pid, then `systemctl --user start` (the
        hand-over), never the start script; running → exit 0
  RU-4  unit enabled, the live daemon is the unit's MainPID → `systemctl --user restart`, no SIGTERM, no start; a
        failed restart → exit 1, nothing else
  RU-5  status pid dead but another daemon run is alive → nothing started, exit 1 (never a second daemon)
  RU-6  ORCH_DAEMON_START set wins over the unit; the unit not enabled → the start script as before
  RU-7  --running: the status pid first, then the other runs; exit 0 / 1; --plan names the unit and other runs and
        stays read-only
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


@pytest.fixture(autouse=True)
def no_real_world(monkeypatch):
    def boom(*a, **k):
        raise AssertionError("a test reached the real world: %r" % (a,))
    monkeypatch.setattr(subprocess, "run", boom)
    monkeypatch.setattr(os, "kill", boom)
    monkeypatch.delenv(rd.START_VAR, raising=False)


class UnitIo:
    def __init__(self, pid=1, enabled=True, main_pid=None, others=(), restart_rc=0, alive=None):
        self.st = {"daemon_status": "running", "paused_reason": None, "pid": pid, "queue": [], "current_batch": None,
                   "side_batch": None, "consecutive_count": 0, "config": {"max_consecutive": 100}}
        self.enabled, self.main_pid, self.others, self.restart_rc = enabled, main_pid, list(others), restart_rc
        self.alive_pids = set(alive if alive is not None else [pid, *others])
        self.calls, self.pushes, self.t = [], [], 0.0
        self.orch_dir = ROOT

    def status(self):
        self.calls.append(("status",))
        return dict(self.st)

    def status_line(self):
        return "daemon_status=%s | pid %s" % (self.st["daemon_status"], self.st["pid"])

    def cli(self, *args):
        self.calls.append(("cli",) + args)
        return 0, "ok"

    def alive(self, pid):
        return pid in self.alive_pids

    def term(self, pid):
        self.calls.append(("term", pid))
        self.alive_pids.discard(pid)

    def _new(self):
        self.alive_pids.add(2)
        self.st.update(pid=2, daemon_status="running", paused_reason=None)

    def start(self):
        self.calls.append(("start",))
        self._new()
        return 0, "daemon started: 2"

    def systemctl(self, verb):
        self.calls.append(("systemctl", verb))
        if verb == "restart":
            if self.restart_rc:
                return self.restart_rc, "Failed to restart"
            self.alive_pids.discard(self.st["pid"])
        self._new()
        self.main_pid = 2
        return 0, ""

    def unit_state(self):
        return self.enabled, self.main_pid

    def daemon_pids(self):
        return sorted({self.st["pid"], *self.others} & self.alive_pids)

    def push(self, text, key):
        self.pushes.append((text, key))
        return "owner alert pushed"

    def sleep(self, s):
        self.t += s

    def now(self):
        self.t += 1
        return self.t


def run(io):
    lines = []
    rc = rd.Restart(io, "empty", 100, 1, say=lines.append).run()
    return rc, lines


def kinds(io):
    return [c[0] if c[0] != "systemctl" else "systemctl " + c[1] for c in io.calls if c[0] != "status"]


def test_ru1_cmdline_shapes():
    yes = (["python3", "-u", "queue_daemon.py"],
           ["/usr/bin/python3", "-u", "/home/gkassa/spectricom-orchestrator/queue_daemon.py"],
           ["python3", "-u", "queue_daemon.py", "--start-running"],
           ["python3.12", "queue_daemon.py"])
    no = (["python3", "queue_daemon.py", "status"], ["python3", "queue_daemon.py", "enqueue", "x.md"],
          ["bash", "queue_daemon.py"], ["python3", "-u", "orchestrator.py"], ["python3", "-u"], [])
    assert all(rd.is_daemon_cmdline(a) for a in yes)
    assert not any(rd.is_daemon_cmdline(a) for a in no)


def test_ru2_scan_reads_proc(tmp_path):
    def proc(pid, argv):
        (tmp_path / str(pid)).mkdir()
        (tmp_path / str(pid) / "cmdline").write_bytes(b"\0".join(a.encode() for a in argv) + b"\0")
    proc(40, ["/usr/bin/python3", "-u", "/home/x/spectricom-orchestrator/queue_daemon.py"])
    proc(7, ["python3", "-u", "queue_daemon.py"])
    proc(9, ["python3", "queue_daemon.py", "status", "--json"])
    (tmp_path / "self").mkdir()
    (tmp_path / "55").mkdir()                       # no cmdline (a kernel thread / gone)
    assert rd.scan_daemon_pids(tmp_path) == [7, 40]
    assert rd.scan_daemon_pids(tmp_path / "missing") == []


def test_ru3_hand_started_daemon_is_handed_to_the_unit():
    io = UnitIo(pid=1, enabled=True, main_pid=None)
    rc, lines = run(io)
    assert rc == rd.EXIT_RUNNING
    assert kinds(io) == ["term", "systemctl start"]
    assert any("hand-over" in l for l in lines)


def test_ru4_unit_main_pid_is_restarted_by_systemd():
    io = UnitIo(pid=1, enabled=True, main_pid=1)
    rc, lines = run(io)
    assert rc == rd.EXIT_RUNNING and kinds(io) == ["systemctl restart"]
    bad = UnitIo(pid=1, enabled=True, main_pid=1, restart_rc=1)
    rc, lines = run(bad)
    assert rc == rd.EXIT_NOT_RESTARTED and kinds(bad) == ["systemctl restart"]
    assert 1 in bad.alive_pids


def test_ru5_never_a_second_daemon():
    io = UnitIo(pid=431302, enabled=True, others=[582658], alive=[582658])
    rc, lines = run(io)
    assert rc == rd.EXIT_NOT_RESTARTED and kinds(io) == []
    assert any("never a second daemon" in l and "582658" in l for l in lines)


def test_ru6_start_var_wins_and_unit_off_keeps_the_script(monkeypatch):
    monkeypatch.setenv(rd.START_VAR, "/tmp/start-fake.sh")
    io = UnitIo(pid=1, enabled=True)
    assert run(io)[0] == rd.EXIT_RUNNING and kinds(io) == ["term", "start"]
    monkeypatch.delenv(rd.START_VAR)
    io = UnitIo(pid=1, enabled=False)
    assert run(io)[0] == rd.EXIT_RUNNING and kinds(io) == ["term", "start"]
    monkeypatch.setenv(rd.UNIT_VAR, "off")
    assert rd.Io(ROOT).unit_state() == (False, None)          # no systemctl call (subprocess.run would raise)


def test_ru7_running_and_plan():
    lines = []
    io = UnitIo(pid=5, enabled=True, main_pid=None, others=[8])
    assert rd.Restart(io, say=lines.append).running() == 0
    assert lines[0].startswith("daemon running: 5 8 (status pid 5)") and "enabled, MainPID None" in lines[0]
    lines.clear()
    io = UnitIo(pid=5, enabled=False, alive=[])
    assert rd.Restart(io, say=lines.append).running() == 1 and lines[0].startswith("no daemon running")
    lines.clear()
    io = UnitIo(pid=5, enabled=True, main_pid=5, others=[8])
    assert rd.Restart(io, say=lines.append).plan() == 0
    assert "read-only, nothing changed" in lines[0]
    assert "enabled, MainPID 5" in lines[1] and "status does not name: 8" in lines[1]
    assert "would systemctl --user restart" in lines[1]
    assert kinds(io) == []
