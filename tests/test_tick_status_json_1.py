"""[TICK-STATUS-JSON-1] the tick's one queue read — S7-CORE-88 Lane OR3; weekly retro 12-11→12-18 §6 fix 4 / §13
STATUS-TRUTH; L-855 (the 09:02 max-consecutive:100 pause misread at the 09:13 tick), L-810; RA-3 (new read-only check).

  TS-1  running + a live recorded pid ⇒ exit 0, `tick-status: RUNNING`
  TS-2  paused, any reason (the L-855 max-consecutive:100, an owner-only SAFETY stop, operator) ⇒ exit 1, reason named
  TS-3  daemon_status running but the recorded pid dead ⇒ exit 2 NOT RUNNING (never RUNNING)
  TS-4  stopped / missing / unknown daemon_status, or no pid recorded ⇒ exit 2
  TS-5  the status not read — non-zero exit, timeout, no JSON, a JSON list ⇒ exit 2 NOT READ (never a pass)
  TS-6  the one command run is `python3 queue_daemon.py status --json` in --orch (a sub-command always, L-856); a human
        line before the JSON is skipped, never read
  TS-7  --json prints the verdict object; its exit matches the line's
"""
import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import tick_status as ts  # noqa: E402


class Run:
    """A stand-in for subprocess.run: records the call, answers with the given stdout / rc / exception."""

    def __init__(self, st=None, rc=0, stdout=None, exc=None):
        self.calls, self.rc, self.exc = [], rc, exc
        self.stdout = stdout if stdout is not None else (json.dumps(st) if st is not None else "")

    def __call__(self, cmd, **kw):
        self.calls.append((cmd, kw))
        if self.exc:
            raise self.exc
        return subprocess.CompletedProcess(cmd, self.rc, self.stdout, "boom" if self.rc else "")


def go(st=None, alive=lambda p: True, argv=None, **kw):
    out = []
    run = Run(st, **kw)
    rc = ts.main(argv or [], run=run, alive=alive, out=out.append)
    return rc, out[0], run


def test_ts1_running_live_pid_is_0():
    rc, line, _ = go({"daemon_status": "running", "paused_reason": None, "pid": 2047909,
                      "current_batch": {"file": "00rmv1-member-vitals-free-text-line-1.md"}})
    assert rc == 0
    assert line.startswith("tick-status: RUNNING — daemon_status=running paused_reason=None pid=2047909 (alive)")
    assert "current=00rmv1-member-vitals-free-text-line-1.md" in line


@pytest.mark.parametrize("reason", ["max-consecutive:100", "safety-red:0000000c31g", "operator"])
def test_ts2_any_pause_is_1_and_named(reason):
    rc, line, _ = go({"daemon_status": "paused", "paused_reason": reason, "pid": 2047909, "current_batch": None})
    assert rc == 1
    assert line.startswith(f"tick-status: PAUSED — daemon_status=paused paused_reason={reason} ")


def test_ts3_running_but_pid_dead_is_2():
    rc, line, _ = go({"daemon_status": "running", "pid": 3776195}, alive=lambda p: False)
    assert rc == 2 and line.startswith("tick-status: NOT RUNNING") and "(DEAD)" in line and "not alive" in line


@pytest.mark.parametrize("st", [{"daemon_status": "stopped", "pid": 5}, {"pid": 5}, {"daemon_status": "weird", "pid": 5},
                                {"daemon_status": "running"}, {"daemon_status": "running", "pid": None}])
def test_ts4_stopped_missing_unknown_or_no_pid_is_2(st):
    rc, line, _ = go(st)
    assert rc == 2 and line.startswith("tick-status: NOT RUNNING")


@pytest.mark.parametrize("kw,why", [({"rc": 3, "stdout": "{}"}, "exit 3"),
                                    ({"exc": subprocess.TimeoutExpired("x", 1)}, "timed out"),
                                    ({"stdout": "Queue: running (human line only)"}, "no JSON"),
                                    ({"stdout": "[1, 2]"}, "printed no JSON")])
def test_ts5_status_not_read_is_2(kw, why):
    rc, line, _ = go(**kw)
    assert rc == 2 and line.startswith("tick-status: NOT READ") and why in line


def test_ts6_runs_status_json_only_and_skips_a_human_line(tmp_path):
    st = {"daemon_status": "paused", "paused_reason": "max-consecutive:100", "pid": 7}
    rc, line, run = go(argv=["--orch", str(tmp_path)], stdout="⚠ a warning line\n" + json.dumps(st))
    assert rc == 1 and "paused_reason=max-consecutive:100" in line
    (cmd, kw), = run.calls
    assert cmd[1:] == ["queue_daemon.py", "status", "--json"] and kw["cwd"] == str(tmp_path)


def test_ts7_json_output():
    rc, out, _ = go({"daemon_status": "paused", "paused_reason": "operator", "pid": 7}, argv=["--json"])
    v = json.loads(out)
    assert rc == 1 == v["exit"] and v["verdict"] == "PAUSED" and v["paused_reason"] == "operator"
    assert v["pid_alive"] is True
