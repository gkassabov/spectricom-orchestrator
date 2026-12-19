"""[DAEMON-SINGLETON-1] one queue daemon — S7-CORE-88 Lane OR3; weekly retro 12-11→12-18 §11 / §13 STATUS-TRUTH;
L-856 (12-18 09:2x a bare `python3 queue_daemon.py` started PID 3776195 beside the unit's 2047909), L-844; RA-3.

  SG-1  a daemon start ([] or --start-running) while another daemon run is alive ⇒ the refusal, naming its pid(s)
  SG-2  this process's own pid is never "another"; no other run ⇒ None (the start goes on)
  SG-3  a CLI call (status, enqueue, pause, resume, stranded, a typo) is never checked — the scan is not even called
  SG-4  ORCH_DAEMON_SINGLETON=off ⇒ None, said once, the scan not called
  SG-5  a scan that raises ⇒ None (the start goes on), said once
  SG-6  the default scan is restart_daemon.scan_daemon_pids over /proc: the unit's shape and a hand-started run count;
        a CLI call, a wrapper shell and a non-python process do not
  SG-7  the check sits at the process entry, before main(); main() itself is unchanged (tests calling main([]) are
        unaffected)
"""
import inspect
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import queue_daemon  # noqa: E402


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    monkeypatch.delenv(queue_daemon.DAEMON_SINGLETON_VAR, raising=False)


class Scan:
    def __init__(self, pids=(), exc=None):
        self.pids, self.exc, self.calls = list(pids), exc, 0

    def __call__(self, proc):
        self.calls += 1
        if self.exc:
            raise self.exc
        return self.pids


@pytest.mark.parametrize("argv", [[], ["--start-running"]])
def test_sg1_start_beside_a_live_daemon_is_refused(argv):
    r = queue_daemon.singleton_refusal(argv, me=3776195, scan=Scan([2047909, 3776195]), warn=lambda s: None)
    assert r is not None and r.startswith("queue daemon NOT started — another queue-daemon run is alive: pid 2047909 ")
    assert "3776195" not in r and "restart_daemon.py --plan" in r and "ORCH_DAEMON_SINGLETON=off" in r


def test_sg2_own_pid_only_or_none_starts():
    assert queue_daemon.singleton_refusal([], me=11, scan=Scan([11])) is None
    assert queue_daemon.singleton_refusal([], me=11, scan=Scan([])) is None


@pytest.mark.parametrize("argv", [["status"], ["status", "--json"], ["enqueue", "x.md"], ["pause"], ["resume"],
                                  ["stranded"], ["--start-running", "x"], ["statsu"]])
def test_sg3_cli_calls_are_never_checked(argv):
    scan = Scan([2047909])
    assert queue_daemon.singleton_refusal(argv, me=1, scan=scan) is None and scan.calls == 0


def test_sg4_off_switch(monkeypatch):
    monkeypatch.setenv(queue_daemon.DAEMON_SINGLETON_VAR, "off")
    said, scan = [], Scan([2047909])
    assert queue_daemon.singleton_refusal([], me=1, scan=scan, warn=said.append) is None
    assert scan.calls == 0 and len(said) == 1 and "ORCH_DAEMON_SINGLETON=off" in said[0]


def test_sg5_scan_failure_starts_anyway_said():
    said = []
    assert queue_daemon.singleton_refusal([], me=1, scan=Scan(exc=OSError("no /proc")), warn=said.append) is None
    assert len(said) == 1 and "did not run (OSError: no /proc)" in said[0] and "starting anyway" in said[0]


def _proc(tmp_path, table):
    for pid, argv in table.items():
        d = tmp_path / str(pid)
        d.mkdir()
        (d / "cmdline").write_bytes(b"\0".join(a.encode() for a in argv) + b"\0")
    (tmp_path / "self").mkdir()
    return tmp_path


def test_sg6_default_scan_reads_proc_in_both_daemon_shapes(tmp_path):
    proc = _proc(tmp_path, {
        2047909: ["/usr/bin/python3", "-u", "/home/gkassa/spectricom-orchestrator/queue_daemon.py"],   # the unit
        3776195: ["python3", "queue_daemon.py"],                                                      # hand-started
        4000001: ["python3", "queue_daemon.py", "status", "--json"],                                  # a CLI call
        4000002: ["bash", "-c", "python3 queue_daemon.py"],                                           # a wrapper shell
        4000003: ["timeout", "60", "python3", "queue_daemon.py"],                                     # not python
    })
    r = queue_daemon.singleton_refusal([], proc=proc, me=1)
    assert r is not None and "pid 2047909, 3776195 " in r
    assert queue_daemon.singleton_refusal([], proc=proc, me=2047909).count("3776195") == 1


def test_sg7_checked_at_process_entry_before_main():
    src = (ROOT / "queue_daemon.py").read_text()
    entry = src[src.index('if __name__ == "__main__":'):]
    assert entry.index("singleton_refusal(sys.argv[1:])") < entry.index("sys.exit(1)") < entry.index(
        "sys.exit(main(sys.argv[1:]))")
    assert "singleton_refusal" not in inspect.getsource(queue_daemon.main)
