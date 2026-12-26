# filename: tests/test_overlap_dead_leg_1.py
"""[OVERLAP-DEAD-LEG-1 / HEAVY-LEG-STOP-TIME-1 / SHORT-PATH-RESULT-1] S7-CORE-94 Lane ORC: two faults of the day's own routes,
found at their first use (handback of route 00000ol1, Observation; lane SV1's dry run of 01:22 ET).
  DL-1  a leg with no end holds other lanes only while its runner lives: a dead, stopped or gone one ends at its file's last write
  DL-2  a leg older than LEG_MAX_MIN is not alive, whatever its pid says; a brief in queue/failed holds nobody
  DL-3  heavy_leg.py stop writes when the leg ended
  SR-1  a short dry run and the full run after it say what the type check and the route's own tests gave, in words prefire reads as a
        result, also when no older test covers the patch (no source guard runs before the queue: George 2026-12-25 09:57 ET, D-S7CORE98-09)
"""
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_overlap_first_1 import NORMAL, lane, stamp  # noqa: E402
from test_short_path_1 import _on, go, s, w  # noqa: E402,F401
import patch_overlap  # noqa: E402
import prefire  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]


def dead_pid():
    p = subprocess.Popen([sys.executable, "-c", ""])
    p.wait()
    return p.pid


def leg(route, started, written, **state):
    """One .state file with a start and no end, last written `written` minutes ago."""
    f = route.parent / "legs" / "x.state"
    f.write_text(json.dumps({"started": stamp(started), "finished": None, **state}))
    os.utime(f, (time.time() - 60 * written,) * 2)


@pytest.mark.parametrize("state", ["running", "stopped", "gone"])
def test_dl1_a_dead_leg_ends_at_its_last_write(tmp_path, state):
    own, other = lane(tmp_path, "ui1", [NORMAL], [(12, 10)]), lane(tmp_path, "am1", [NORMAL])
    leg(other, 3000, 2990, state=state, pid=dead_pid())
    assert patch_overlap.verdict(own) == ([], "")
    leg(other, 50, 20, state=state, pid=dead_pid())
    assert "00am1.md (30 min of tests)" in patch_overlap.verdict(own)[1]


def test_dl1_a_live_leg_counts_to_now(tmp_path):
    own, other = lane(tmp_path, "ui1", [NORMAL], [(12, 10)]), lane(tmp_path, "am1", [NORMAL])
    leg(other, 50, 49, state="running", pid=os.getpid())
    assert "00am1.md (50 min of tests)" in patch_overlap.verdict(own)[1]


def test_dl2_too_old_and_failed(tmp_path):
    own, other = lane(tmp_path, "ui1", [NORMAL], [(12, 10)]), lane(tmp_path, "am1", [NORMAL])
    leg(other, patch_overlap.LEG_MAX_MIN + 10, patch_overlap.LEG_MAX_MIN, state="running", pid=os.getpid())
    assert patch_overlap.verdict(own) == ([], "")
    leg(other, 50, 49, state="running", pid=os.getpid())
    (tmp_path / "orch" / "queue" / "failed").mkdir(parents=True)
    (tmp_path / "orch" / "queue" / "failed" / "00am1.md").write_text("x")
    assert patch_overlap.verdict(own) == ([], "")


def test_dl3_stop_writes_the_end(tmp_path):
    p = subprocess.Popen(["sleep", "60"], start_new_session=True)
    st = tmp_path / "x.state"
    st.write_text(json.dumps({"pid": p.pid, "pgid": p.pid, "cmd": ["sleep"], "state": "running", "started": stamp(1), "finished": None, "exit": None, "lines": []}))
    try:
        r = subprocess.run([sys.executable, str(ROOT / "scripts" / "heavy_leg.py"), "stop", "--state", str(st)], capture_output=True, text=True, timeout=60)
    finally:
        p.kill()
        p.wait()
    d = json.loads(st.read_text())
    assert r.returncode == 0 and d["state"] == "stopped" and patch_overlap.STAMP.match(d["finished"]), r.stderr


def result_lines(text):
    dry = text.split("## DRY RUN (pasted)\n")[1].split("\n## ")[0]
    return [l for l in dry.splitlines() if "the type check and the route's own new tests ran" in l]


def test_sr1_what_ran_is_a_result(s):  # noqa: F811
    tmp, env, over = s
    assert go(tmp, env, "--dry", **over)[0] == 0
    one, = result_lines((tmp / "work" / "pf" / "00000t3-x.md").read_text())
    assert "ran, no older test (compile exit 0 — 5 passed in 0.1s; red exit 1, as it must — 3 failed in 0.1s; green exit 0 — 5 passed in 0.1s); " in one and prefire._RESULT.search(one)
    assert go(tmp, env, "--no-legs", **over)[0] == 0
    assert result_lines((tmp / "briefs" / "00000t3-x.md").read_text()) == [one]


def test_sr1_none_covers_it(s):  # noqa: F811
    tmp, env, over = s
    env.h["pins"] = (0, "=== b: 0 PIN problem(s), 0 floor problem(s)\n")
    rc, out = go(tmp, env, "--dry", **over)
    assert rc == 0, out
    one, = result_lines((tmp / "work" / "pf" / "00000t3-x.md").read_text())
    assert "ran, no older test (compile exit 0 — 5 passed in 0.1s; " in one and prefire._RESULT.search(one)
