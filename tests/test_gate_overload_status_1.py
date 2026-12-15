"""[GATE-OVERLOAD-STATUS-1] S7-CORE-85 Lane ORCH3 — how many unit-gate runs were OVERLOADED in the last 24 h, and how
their serial re-runs ended, is on `queue_daemon.py status` line 1 (`status --json`: `overload_runs`) and in qstat.sh,
read from sit-archive/overload-runs.json (written by the gates: GATE-OVERLOAD-CLASSIFY-1 / -RERUN-1). Read-only.
  OS-1  overload_summary / overload_line: route + full-gate runs and re-run results of the last 24 h; older records
        left out; a pending request is said whenever it was recorded; nothing → ''
  OS-2  status line 1 carries the segment; --json `overload_runs`; no file → no segment, zeros in --json
  OS-3  qstat.sh prints one `🏋 OVERLOADED gate runs` line from the file, nothing without it
  OS-4  the file name equals orchestrator's
All on tmp_path; the live archive / state are never read.
"""
import json
import os
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

import queue_daemon  # noqa: E402
from tests.test_clock_step_watch_1 import orch  # noqa: E402,F401  (fixture)

ROOT = Path(__file__).parent.parent


def recs(now):
    t = lambda h: (now - timedelta(hours=h)).isoformat(timespec="seconds")   # noqa: E731
    return [{"at": t(30), "kind": "route", "files": 9},                                       # outside 24 h
            {"at": t(5), "kind": "route", "files": 7, "request": {"used": True, "result": "passed"}},
            {"at": t(4), "kind": "full-gate", "files": 12},
            {"at": t(3), "kind": "rerun", "result": "passed"},
            {"at": t(2), "kind": "route", "files": 8, "request": {"used": False}},
            {"at": t(1), "kind": "rerun", "result": "failed"}]


def test_os1_summary_and_line():
    now = datetime.now()
    s = queue_daemon.overload_summary(recs(now), now=now)
    assert s == {"hours": 24, "overloaded": 3, "route": 2, "full_gate": 1,
                 "reruns": {"passed": 1, "failed": 1, "unmeasurable": 0}, "pending": 1}
    assert queue_daemon.overload_line(s) == ("🏋 overloaded gate runs: 3 in 24 h (re-runs: 1 passed, 1 failed) · "
                                             "1 re-run waiting for its re-check")
    later = queue_daemon.overload_summary(recs(now)[:1], now=now)
    assert later["overloaded"] == 0 and queue_daemon.overload_line(later) == ""
    assert queue_daemon.overload_line(queue_daemon.overload_summary([], now=now)) == ""


def test_os2_status(orch, capsys):
    assert queue_daemon.main(["status"]) == 0
    assert "overloaded gate runs" not in capsys.readouterr().out.splitlines()[0]
    assert queue_daemon.main(["status", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["overload_runs"]["overloaded"] == 0
    (orch / "sit-archive").mkdir()
    (orch / "sit-archive" / queue_daemon.OVERLOAD_RUNS_FILE).write_text(json.dumps(recs(datetime.now())))
    assert queue_daemon.main(["status"]) == 0
    line1 = capsys.readouterr().out.splitlines()[0]
    assert "🏋 overloaded gate runs: 3 in 24 h (re-runs: 1 passed, 1 failed)" in line1, line1
    assert queue_daemon.main(["status", "--json"]) == 0
    got = json.loads(capsys.readouterr().out)["overload_runs"]
    assert got["overloaded"] == 3 and got["pending"] == 1


def _qstat(home: Path) -> str:
    r = subprocess.run(["bash", str(ROOT / "qstat.sh")], capture_output=True, text=True, timeout=60,
                       env={**os.environ, "HOME": str(home)})
    return r.stdout + r.stderr


def test_os3_qstat(tmp_path):
    orch_dir = tmp_path / "spectricom-orchestrator"
    for d in ("state", "queue", "config", "sit-archive"):
        (orch_dir / d).mkdir(parents=True)
    (orch_dir / "config" / "repos.yaml").write_text("repos: {}\n")
    (orch_dir / "queue-state.json").write_text(json.dumps({"daemon_status": "running", "pid": os.getpid()}))
    assert "OVERLOADED gate runs" not in _qstat(tmp_path)
    (orch_dir / "sit-archive" / "overload-runs.json").write_text(json.dumps(recs(datetime.now())))
    assert "🏋 OVERLOADED gate runs | 3 in 24 h | re-runs 1 passed, 1 failed, 0 unmeasurable | 1 waiting" in \
        _qstat(tmp_path)


def test_os4_same_file_as_the_gates():
    import orchestrator
    assert queue_daemon.OVERLOAD_RUNS_FILE == orchestrator.OVERLOAD_RUNS_FILE
    assert queue_daemon.overload_runs_file().name == orchestrator.OVERLOAD_RUNS_FILE
