# filename: tests/test_lane_stopped_mark_1.py
"""[LANE-STOPPED-MARK-1] S7-CORE-92 Lane OE6: George stopped lane-LG1 on purpose and every tick called it silent.
  LS-1  a lane folder with a STOPPED file is listed as stopped with its reason: never silent, no alert
  LS-2  without the file the same lane is silent and raises its alert, as before
  LS-3  the slot emptied by a stopped lane: the line says so, no gap alert; an unmarked lane that ended later still does
  LS-4  another silent lane beside a stopped one keeps its own alert
  LS-5  an empty file has "no reason written"; a mark older than a day is left out; the mark wins over DONE
"""
import os
import sys
from datetime import datetime, timedelta
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT))
import lane_heartbeat as lh  # noqa: E402

NOW = datetime(2026, 12, 21, 21, 0, 0)


@pytest.fixture(autouse=True)
def _on(monkeypatch):
    monkeypatch.delenv("LANE_HEARTBEAT", raising=False)


def lane(tmp, name, mins, words="dry 4 starting", stopped=None, reason="George stopped it in the app\n"):
    d = tmp / "s" / ("lane-" + name)
    d.mkdir(parents=True)
    (d / "lane-log.md").write_text("- %s EST — %s\n" % ((NOW - timedelta(minutes=mins)).strftime("%Y-%m-%d %H:%M:%S"), words))
    if stopped is not None:
        (d / "STOPPED").write_text(reason)
        t = (NOW - timedelta(minutes=stopped)).timestamp()
        os.utime(d / "STOPPED", (t, t))


def beat(tmp):
    r = lh.beat(tmp / "s", tmp / "orch", now=NOW, census=lambda o: (3, None))
    return [a[0] for a in r["alerts"]], lh.line(r)


def test_ls1_and_ls3_stopped(tmp_path):
    lane(tmp_path, "LG1", 180, stopped=175)
    assert beat(tmp_path) == ([], "lane-gap: 0 of 1 lane(s) running · 175 min since lane-LG1 was stopped · authorable 3 · "
                                  "lane-LG1 stopped: George stopped it in the app")


def test_ls2_without_the_mark(tmp_path):
    lane(tmp_path, "LG1", 180)
    kinds, line = beat(tmp_path)
    assert kinds == ["lane-silent", "lane-gap"] and line.endswith("· silent: lane-LG1 180 min")


def test_ls3_a_later_end_still_counts(tmp_path):
    lane(tmp_path, "LG1", 180, stopped=175)
    lane(tmp_path, "MB1", 40, "DONE: x")
    kinds, line = beat(tmp_path)
    assert kinds == ["lane-gap"] and "40 min since lane-MB1 ended" in line and "lane-LG1 stopped: George" in line


def test_ls4_another_silent_lane(tmp_path):
    lane(tmp_path, "LG1", 180, stopped=30)
    lane(tmp_path, "MB1", 60)
    kinds, line = beat(tmp_path)
    assert kinds == ["lane-silent"] and "silent: lane-MB1 60 min · lane-LG1 stopped:" in line


def test_ls5_edges(tmp_path):
    lane(tmp_path, "A", 60, stopped=50, reason="")
    lane(tmp_path, "B", 60, "DONE: x", stopped=50)
    lane(tmp_path, "C", 60, stopped=60 * 25)
    _, line = beat(tmp_path)
    assert "lane-A stopped: no reason written" in line and "lane-B stopped:" in line and "lane-C" not in line
