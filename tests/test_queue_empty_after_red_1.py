# filename: tests/test_queue_empty_after_red_1.py
"""[QUEUE-EMPTY-AFTER-RED-1] S7-CORE-102 Lane WV108 (Kanban 2850; DR-2026-12-27-5; George 2026-12-30 10:47 ET "all recs"): a build ended red,
the queue lay empty and the next cleared brief sat in a lane; nobody was told. tmp_path only: no route, no toast.
  ER-1  a red is one line in state/main-session-alerts.log at once, and one record-only alert; a pass writes nothing
  ER-2  a red that another alert tells already (set aside as a safety red, out of time, a stop only George lifts) gets the line alone
  ER-3  ten minutes empty with a cleared brief: "QUEUE EMPTY n min after <route> red", every ten minutes; one alert at a time, a new one
        after it was acknowledged
  ER-4  nothing cleared: nothing said; what counts as cleared (the hash of the GO is the patch's, no NOFULL, not in the queue, not old)
        and a READY file written after the red
  ER-5  it ends when something is queued, builds or was built since
  ER-6  ORCH_EMPTY_AFTER_RED=off; a folder that cannot be read, a push that raises: the loop goes on
  ER-7  the kinds are known and record only; the loop asks
"""
import hashlib
import json
import os
import sys
import types
from datetime import datetime, timedelta
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import owner_alert  # noqa: E402
import queue_daemon as qd  # noqa: E402
from test_safety_red_park_1 import Q, RWQ1, RWQ1_REC  # noqa: E402

RED_AT = datetime(2026, 12, 27, 6, 59)
STEM = "0000000bq1-next-bundle-1"


@pytest.fixture
def q(tmp_path, monkeypatch):
    monkeypatch.delenv("ORCH_EMPTY_AFTER_RED", raising=False)
    return Q(tmp_path, monkeypatch)


def lines(q):
    f = q.orch / "state" / "main-session-alerts.log"
    return f.read_text().splitlines() if f.exists() else []


# ── ER-1, ER-2 ──────────────────────────────────────────────────────────────────────────────────────────────────────
def test_er1_a_red_is_told_at_once(q):
    q.brief("00a-first", ["src/a.ts"])
    q.brief("00b-next", ["src/b.ts"])
    q.script["00a-first.md"] = ("failed", "FAIL(product)", "unit gate: FAIL(product) — src/a.test.ts newly failing")
    d = q.run()
    assert q.fired == ["00a-first.md", "00b-next.md"] and d.paused_reason is None
    [line] = lines(q)
    assert "BUILD RED: 00a-first (exit 1, 0 min, product); the queue goes on, 1 queued; log " in line, line
    [a] = q.alerts()
    assert a["kind"] == "build-red" and a["toast"] == owner_alert.RECORD_ONLY_TOAST and a["text"] in line


def test_er1_a_stop_is_named(q):
    q.brief("00a-first", ["src/a.ts"])
    q.script["00a-first.md"] = ("failed", None, "something else")
    d = q.run()
    assert d.paused_reason == "stop-on-failure:00a-first.md"
    assert "(exit 1, 0 min, other); the queue is paused (stop-on-failure:00a-first.md); log " in lines(q)[0]


def test_er1_a_pass_writes_nothing(q):
    q.brief("00a-first", ["src/a.ts"])
    q.run()
    assert q.fired == ["00a-first.md"] and lines(q) == [] and q.alerts() == []


def test_er2_one_alert_for_one_red(q):
    q.brief(RWQ1, ["docs/portal-read-map.md"])
    q.script[RWQ1] = RWQ1_REC
    q.run()
    assert [a["kind"] for a in q.alerts()] == ["safety-parked"] and len(lines(q)) == 1


def test_er2_a_stop_only_george_lifts(q):
    q.d.full_gate = {}
    q.d._tell_red({"file": "0000000x-s.md", "exit_code": 1, "red": "product", "safety_park": "a safety scan failed"}, "safety-red:0000000x-s.md")
    q.d._tell_red({"file": "00t.md", "exit_code": 1, "red": qd.RED_TIMEOUT}, None)
    assert len(lines(q)) == 2 and q.alerts() == []


# ── ER-3 to ER-5 ────────────────────────────────────────────────────────────────────────────────────────────────────
def entry(stem, at):
    return {"file": f"{stem}.md", "exit_code": 1, "finished_at": at.isoformat(), "started_at": at.isoformat()}


@pytest.fixture
def e(q):
    """An empty queue after a red at 06:59, and a lane with a cleared brief."""
    q.d.failed, q.d.completed = [entry("0000000bl1-x", RED_AT)], [entry("0000000bk1-y", RED_AT - timedelta(hours=1))]
    q.lane = lane(q, "lane-BQ1", STEM)
    return q


def lane(q, name, stem, go=True, session="s7corex"):
    d = q.tmp / "_eos" / session / name
    d.mkdir(parents=True)
    (d / "own.patch").write_text(f"diff of {stem}\n")
    (d / "route.json").write_text(json.dumps({"brief": f"{stem}.md", "patch": str(d / "own.patch")}))
    if go:
        (d / "GOSHA").write_text(hashlib.sha256((d / "own.patch").read_bytes()).hexdigest() + "\n")
    return d


def at(q, minutes):
    q.d._empty_after_red_step(RED_AT + timedelta(minutes=minutes))
    return lines(q)


def test_er3_every_ten_minutes(e):
    assert at(e, 9) == []
    [one] = at(e, 10)
    assert one == f"2026-12-27T07:09:00 QUEUE EMPTY 10 min after 0000000bl1-x red — lane-BQ1: {STEM} is cleared"
    assert len(at(e, 11)) == 1 and len(at(e, 19)) == 1 and len(at(e, 20)) == 2 and len(at(e, 47)) == 3
    assert "QUEUE EMPTY 47 min after" in lines(e)[-1]
    [a] = e.alerts()
    assert a["kind"] == "queue-empty" and a["text"].startswith("QUEUE EMPTY 10 min")
    assert owner_alert.ack([a["id"]], "test") and len(at(e, 50)) == 4
    assert [x["text"][:18] for x in e.alerts()] == ["QUEUE EMPTY 50 min"]


def test_er3_it_counts_from_when_the_queue_ran_empty(e):
    e.d.idle_since = (RED_AT + timedelta(minutes=30)).isoformat(timespec="seconds")
    assert at(e, 39) == [] and "QUEUE EMPTY 10 min after" in at(e, 40)[0]


@pytest.mark.parametrize("harm", ["no go", "another hash", "NOFULL", "queued", "done", "parked", "old", "no patch", "damaged"])
def test_er4_not_cleared(e, harm):
    d = e.lane
    if harm == "no go":
        (d / "GOSHA").unlink()
    elif harm == "another hash":
        (d / "own.patch").write_text("another cut\n")
    elif harm == "NOFULL":
        (d / "NOFULL").write_text("")
    elif harm in ("done", "parked"):
        tray = e.queue / ("done" if harm == "done" else "held/parked")
        tray.mkdir(parents=True, exist_ok=True)
        (tray / f"{STEM}.md").write_text("x")
    elif harm == "queued":
        e.brief(STEM)
    elif harm == "old":
        os.utime(d / "GOSHA", (1, 1))
    elif harm == "no patch":
        (d / "own.patch").unlink()
    else:
        (d / "route.json").write_text("{")
    assert at(e, 25) == [] and e.alerts() == []


def test_er4_a_mend_written_after_the_red(e):
    (e.lane / "GOSHA").unlink()
    old, new = e.lane / "READY-A.md", e.lane / "READY-BL1R.md"
    for f, t in ((old, RED_AT - timedelta(minutes=5)), (new, RED_AT + timedelta(minutes=5))):
        f.write_text("x")
        os.utime(f, (t.timestamp(), t.timestamp()))
    [line] = at(e, 12)
    assert line.endswith("red — lane-BQ1: READY-BL1R.md, written after the red"), line


def test_er4_many_are_counted(e):
    for i in range(8):
        lane(e, f"lane-Z{i}", f"0000000z{i}-x")
    assert at(e, 10)[0].endswith("(+3 more)")


@pytest.mark.parametrize("what", ["queued", "building", "side", "built since", "stopped since", "no red"])
def test_er5_it_ends_when_something_moves(e, what):
    later = [entry("00new", RED_AT + timedelta(minutes=3))]
    if what == "queued":
        e.brief("00other")
    elif what == "building":
        e.d.current_batch = {"file": "00other.md"}
    elif what == "side":
        e.d.side_batch = {"file": "00other.md"}
    elif what == "built since":
        e.d.completed += later
    elif what == "stopped since":
        e.d.stopped += later
    else:
        e.d.failed = []
    assert at(e, 30) == []


# ── ER-6, ER-7 ──────────────────────────────────────────────────────────────────────────────────────────────────────
def test_er6_the_switch(e, monkeypatch):
    monkeypatch.setenv("ORCH_EMPTY_AFTER_RED", "OFF")
    e.d._tell_red(entry("00a", RED_AT), None)
    assert at(e, 30) == [] and e.alerts() == []


def test_er6_nothing_takes_the_loop_down(e, monkeypatch, capsys):
    monkeypatch.setattr(qd, "ready_in_lanes", lambda at: 1 / 0)
    assert at(e, 10) == [] and "not looked at (ZeroDivisionError" in capsys.readouterr().out
    monkeypatch.setattr(qd, "owner_push", lambda *a, **k: 1 / 0)
    e.d._tell_red({**entry("00a", RED_AT), "red": "product"}, None)
    assert "the red was not told (ZeroDivisionError" in capsys.readouterr().out


def test_er6_the_file_does_not_grow_for_ever(e):
    for i in range(qd.MAIN_ALERTS_KEEP + 150):
        qd.tell_main_session(f"line {i}\nwith a break")
    got = lines(e)
    assert qd.MAIN_ALERTS_KEEP <= len(got) <= qd.MAIN_ALERTS_KEEP + 100 and got[-1].endswith(f"line {qd.MAIN_ALERTS_KEEP + 149} with a break")


def test_er7_the_kinds_and_the_loop(e, monkeypatch):
    for k in (qd.BUILD_RED_KIND, qd.QUEUE_EMPTY_KIND):
        assert k in owner_alert.KINDS and k in owner_alert.RECORD_ONLY_KINDS
    asked = []
    monkeypatch.setattr(e.d, "_empty_after_red_step", lambda now=None: asked.append(1), raising=False)
    monkeypatch.setattr(qd, "time", types.SimpleNamespace(sleep=lambda s: setattr(e.d, "status", "stopped")))
    e.run()
    assert asked
