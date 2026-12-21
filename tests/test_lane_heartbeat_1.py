# filename: tests/test_lane_heartbeat_1.py
"""[LANE-HEARTBEAT-1] S7-CORE-92 Lane OE5 (dream DR-2026-12-20-5; D-S7CORE91-07 E-3; L-907, L-908). tmp_path session
folders, a stand-in census, alerts written under tmp_path; no real lane, board or desktop.
  LH-1  a lane whose last line is recent is running: one line, no census read, no alert
  LH-2  no log line and no leg / finish file for N minutes: silent, one lane-silent alert, never pushed twice
  LH-3  an old log line but a fresh leg file: running
  LH-4  ended forms (DONE, "Lane X — DONE", "Lane X done", STOPPED, stand down, lane.json done) are not silent
  LH-5  an empty slot ≥ gap minutes with work: the lane-gap line and one lane-gap alert
  LH-6  no work, work not measured, under the gap, or a STOP marker: no gap alert; "not measured" is never 0
  LH-7  lane-silent and lane-gap are record-only kinds
  LH-8  tick_status --lanes prints the lane-gap line second and keeps its exit code; without it one line as before
  LH-9  LANE_HEARTBEAT=off, a missing folder or a failure is said, never raised
"""
import json
import os
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT))
import owner_alert  # noqa: E402
import tick_status  # noqa: E402

lane_heartbeat = pytest.importorskip("lane_heartbeat") if (ROOT / "scripts" / "lane_heartbeat.py").exists() else None
NOW = datetime(2026, 12, 21, 13, 0, 0)


@pytest.fixture(autouse=True)
def _on(monkeypatch):
    monkeypatch.delenv("LANE_HEARTBEAT", raising=False)
    assert lane_heartbeat is not None, "scripts/lane_heartbeat.py is missing"


def lane(tmp, name, mins, words):
    d = tmp / "s" / ("lane-" + name)
    d.mkdir(parents=True)
    (d / "lane-log.md").write_text("- %s EST — %s\n" % ((NOW - timedelta(minutes=mins)).strftime("%Y-%m-%d %H:%M:%S"), words))
    return d


def beat(tmp, n=3, **kw):
    calls = []
    r = lane_heartbeat.beat(tmp / "s", tmp / "orch", now=NOW,
                            census=lambda o: calls.append(o) or ((n, None) if n is not None else (None, "exit 2")), **kw)
    return r, calls


def alerts(tmp):
    return sorted((tmp / "orch").rglob("*lane-*.json"))


def test_lh1_running(tmp_path):
    lane(tmp_path, "A", 5, "measuring")
    r, calls = beat(tmp_path)
    assert r["running"] == ["lane-A"] and not r["alerts"] and not calls
    assert lane_heartbeat.line(r) == "lane-gap: 1 of 1 lane(s) running (lane-A)"


def test_lh2_silent_one_alert(tmp_path):
    lane(tmp_path, "A", 50, "pinset running")
    kw = dict(now=NOW, census=lambda o: (0, None))
    first = lane_heartbeat.tick_line(tmp_path / "s", tmp_path / "orch", **kw)
    again = lane_heartbeat.tick_line(tmp_path / "s", tmp_path / "orch", **kw)
    assert "silent: lane-A 50 min" in first and "already pushed" in again
    assert len(alerts(tmp_path)) == 1
    rec = json.loads(alerts(tmp_path)[0].read_text())
    assert rec["kind"] == "lane-silent" and "pinset running" in rec["text"]


def test_lh3_a_long_leg_is_alive(tmp_path):
    d = lane(tmp_path, "A", 90, "dry starting")
    (d / "legs").mkdir()
    f = d / "legs" / "pinset.log"
    f.write_text("x")
    t = (NOW - timedelta(minutes=2)).timestamp()
    os.utime(f, (t, t))
    assert beat(tmp_path)[0]["running"] == ["lane-A"]


@pytest.mark.parametrize("words", ["DONE: route x enqueued", "Lane A — DONE: route x", "Lane A done: x", "STOPPED: refused",
                                   "STOP: finish dry 1 rc=1", "Lane A — stand down, no route"])
def test_lh4_ended_forms(tmp_path, words):
    lane(tmp_path, "A", 300, words)
    r, _ = beat(tmp_path, n=0)
    assert not r["silent"] and not r["alerts"] and r["last"] == "lane-A"


def test_lh4_lane_json_done(tmp_path):
    d = lane(tmp_path, "A", 300, "x")
    (d / "lane.json").write_text(json.dumps({"status": "done"}))
    assert not beat(tmp_path)[0]["silent"]


def test_lh5_gap_alert(tmp_path):
    lane(tmp_path, "A", 200, "DONE: x")
    lane(tmp_path, "B", 40, "DONE: y")
    r, _ = beat(tmp_path)
    assert lane_heartbeat.line(r) == ("lane-gap: 0 of 1 lane(s) running · 40 min since lane-B ended or went silent · "
                                      "authorable 3")
    assert [a[0] for a in r["alerts"]] == ["lane-gap"]


@pytest.mark.parametrize("n, mins, stop, words", [(0, 40, False, "authorable 0"), (None, 40, False, "not measured (exit 2)"),
                                                  (3, 5, False, "authorable 3"), (3, 40, True, "STOP marker present")])
def test_lh6_no_gap_alert(tmp_path, n, mins, stop, words):
    lane(tmp_path, "A", mins, "DONE: x")
    if stop:
        (tmp_path / "s" / "STOP").write_text("")
    r, _ = beat(tmp_path, n=n)
    assert not r["alerts"] and words in lane_heartbeat.line(r)


def test_lh7_record_only():
    assert {"lane-silent", "lane-gap"} <= owner_alert.RECORD_ONLY_KINDS & set(owner_alert.KINDS)


def test_lh8_tick_status(tmp_path, monkeypatch):
    st = {"daemon_status": "paused", "paused_reason": "operator", "pid": 5}
    run = lambda cmd, **kw: subprocess.CompletedProcess(cmd, 0, json.dumps(st), "")  # noqa: E731
    monkeypatch.setattr(lane_heartbeat, "tick_line", lambda s, o: "lane-gap: seen %s" % s.name)
    out = []
    assert tick_status.main(["--lanes", str(tmp_path)], run=run, alive=lambda p: True, out=out.append) == 1
    assert len(out) == 2 and out[1] == "lane-gap: seen %s" % tmp_path.name
    out = []
    assert tick_status.main([], run=run, alive=lambda p: True, out=out.append) == 1 and len(out) == 1


def test_lh9_off_missing_failure(tmp_path, monkeypatch):
    assert "not measured (no folder" in lane_heartbeat.tick_line(tmp_path / "none", tmp_path)
    lane(tmp_path, "A", 50, "DONE: x")

    def boom(o):
        raise RuntimeError("x")
    assert "not measured (RuntimeError" in lane_heartbeat.tick_line(tmp_path / "s", tmp_path, now=NOW, census=boom)
    monkeypatch.setenv("LANE_HEARTBEAT", "off")
    assert "LANE_HEARTBEAT=off" in lane_heartbeat.tick_line(tmp_path / "s", tmp_path)
