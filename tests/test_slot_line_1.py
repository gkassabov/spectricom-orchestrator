"""The line for the one test slot — scripts/heavy_leg.py `wait_in_line`, `line` (S7-CORE-95 Lane OC 2026-12-23; L-931).

  S1 (RED)     work queued: a SAFETY brief's leg that came last runs first, then the others in the order they came
  S2 (RED)     a leg that waits for a gate does not hold heavy.lock; it starts when the gate ends, not before
  S3 (RED)     a gate that begins between the leg's look and its lock: the lock goes back, the leg starts only after the gate
  S4 (RED)     with work queued, the files of dead legs and of legs silent for ten minutes are cleared; a silent one holds
               nobody back; a leg whose file is gone writes it again
  S5 (RED)     `line`: who holds the slot, since when, who is next, how many; free / nobody; a running gate is said
  S6 (RED)     which leg is a safety leg: its lane's brief has exactly seven leading zeros, the daemon's own rule; parked stays
  S7 (control) HEAVY_LEG_LINE=off: the old wait, the lock held while a gate runs
  S8 (RED)     a gate's own run (--gate-call) waits for no lane leg while the gate runs
  S9 (RED in part) policy refuse, the end of the gate wait and the end of the lock wait: the old exits, nothing run, no file left
  S10 (RED)    the lane runner sends a leg into the line instead of waiting for the gate outside it
Tmp locks, queues and states only; never the daemon's state, the live queue or the live heavy.lock."""
import argparse
import fcntl
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
HL = ROOT / "scripts" / "heavy_leg.py"
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT))
import heavy_leg  # noqa: E402
from tests.stranger_lock import Stranger  # noqa: E402

GATING = "Firing Toni\n🧾 Pre-merge gate on orch-mp-1: 3 file(s)\n"


@pytest.fixture(autouse=True)
def _plain_env(monkeypatch):
    for v in ("HEAVY_LEG_LINE", "HEAVY_LEG_ORPHAN", "HEAVY_LOCK", "HEAVY_LEG_SIDE_LANE"):
        monkeypatch.delenv(v, raising=False)


def lab(tmp: Path, gate=False, queued=True) -> None:
    (tmp / "queue").mkdir(exist_ok=True)
    if queued:
        (tmp / "queue" / "00x.md").write_text("#!queue repo=orchestrator\n")
    set_gate(tmp, gate)


def set_gate(tmp: Path, on: bool) -> None:
    (tmp / "orch.log").write_text(GATING if on else GATING + "🏁 FINAL STATUS: passed\n")
    (tmp / "queue-state.json").write_text(json.dumps({"current_batch": {"file": "00x.md", "log_file": str(tmp / "orch.log")}}))


def lane(tmp: Path, name: str, brief: str = "00a-x.md") -> Path:
    d = tmp / ("lane-" + name)
    (d / "legs").mkdir(parents=True, exist_ok=True)
    (d / "route.json").write_text(json.dumps({"brief": brief}))
    return d / "legs" / "pins.state"


def start(tmp: Path, state: Path, name: str, *extra, sleep="0.4", wait="40", env=None):
    code = "import time; open(%r,'a').write(%r + '\\n'); time.sleep(%s)" % (str(tmp / "order.txt"), name, sleep)
    return subprocess.Popen([sys.executable, str(HL), "run", "--state", str(state), "--lock", str(tmp / "heavy.lock"),
                             "--lock-wait", wait, "--queue-state", str(tmp / "queue-state.json"), "--queue-dir", str(tmp / "queue"),
                             "--poll", "0.05", "--gate-poll", "0.1", "--watch-every", "0.2", *extra, "--", sys.executable, "-c", code],
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env={**os.environ, **(env or {})})


def until(pred, s=20.0, what=""):
    end = time.monotonic() + s
    while time.monotonic() < end:
        if pred():
            return
        time.sleep(0.05)
    raise AssertionError("never: " + what)


def st(state: Path) -> dict:
    try:
        return json.loads(state.read_text())
    except (OSError, ValueError):
        return {}


def files(tmp: Path) -> list:
    return sorted(p.name for p in heavy_leg.waiters_dir(tmp / "heavy.lock").glob("*"))


def hold(tmp: Path) -> int:
    fd = os.open(str(tmp / "heavy.lock"), os.O_RDWR | os.O_CREAT, 0o644)
    fcntl.flock(fd, fcntl.LOCK_EX)
    return fd


def free(tmp: Path) -> bool:
    fd = os.open(str(tmp / "heavy.lock"), os.O_RDWR | os.O_CREAT, 0o644)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except BlockingIOError:
        return False
    finally:
        os.close(fd)


# ── S1 ─────────────────────────────────────────────────────────────────────────────────────────────────────────────────
def test_s1_safety_first_then_by_arrival_with_work_queued(tmp_path):
    lab(tmp_path)
    other = Stranger(tmp_path / "heavy.lock")
    ps = []
    for i, (name, brief) in enumerate([("A", "00a-x.md"), ("B", "00000b-x.md"), ("C", "00c-x.md"), ("S", "0000000s-x.md")]):
        ps.append(start(tmp_path, lane(tmp_path, name, brief), name))
        until(lambda: len(heavy_leg.read_waiters(tmp_path / "heavy.lock")) == i + 1, what="%s in line" % name)
    other.free()
    outs = [p.communicate(timeout=60)[0] for p in ps]
    assert [p.returncode for p in ps] == [0] * 4, outs
    assert (tmp_path / "order.txt").read_text().split() == ["S", "A", "B", "C"]
    assert files(tmp_path) == []
    assert "priority safety" in outs[3] and "priority normal" in outs[0]


# ── S2 ─────────────────────────────────────────────────────────────────────────────────────────────────────────────────
def test_s2_a_leg_that_waits_for_a_gate_leaves_the_lock_free(tmp_path):
    lab(tmp_path, gate=True)
    state = lane(tmp_path, "A")
    p = start(tmp_path, state, "A")
    until(lambda: st(state).get("state") == "waiting-gate", what="waiting for the gate")
    for _ in range(10):
        assert free(tmp_path), "heavy.lock is held by a leg that only waits"
        time.sleep(0.05)
    assert len(heavy_leg.read_waiters(tmp_path / "heavy.lock")) == 1, "it keeps its place in line"
    assert not (tmp_path / "order.txt").exists()
    set_gate(tmp_path, False)
    out, _ = p.communicate(timeout=30)
    assert p.returncode == 0 and (tmp_path / "order.txt").read_text().split() == ["A"], out
    assert "gate phase over after" in out


# ── S3 ─────────────────────────────────────────────────────────────────────────────────────────────────────────────────
def ns(tmp: Path, **over):
    d = dict(gate_call=None, config=str(tmp / "none.yaml"), queue_dir=str(tmp / "queue"), queue_state=str(tmp / "q.json"),
             gate_poll=0.05, poll=0.02, lock_wait=5.0)
    return argparse.Namespace(**{**d, **over})


def test_s3_a_gate_that_begins_before_the_start_gives_the_lock_back(tmp_path, monkeypatch):
    lab(tmp_path)
    lock, seen = tmp_path / "heavy.lock", []
    script = iter(["executor", "gate", "gate", "gate", "executor", "executor"])     # look, under the lock, gate …, look, under it

    def phase(_):
        held = not free(tmp_path)
        seen.append((next(script), held))
        return seen[-1][0], "x"
    monkeypatch.setattr(heavy_leg, "daemon_phase", phase)
    monkeypatch.setattr(heavy_leg, "slot_line", lambda *a: "")
    s = {}
    fd, rc = heavy_leg.wait_in_line(ns(tmp_path), lock, {"pid": os.getpid(), "priority": "normal", "since": 1.0}, tmp_path / "s.json", s)
    assert fd is not None and rc is None
    os.close(fd)
    assert seen == [("executor", False), ("gate", True), ("gate", False), ("gate", False), ("executor", False), ("executor", True)]
    assert files(tmp_path) == []


# ── S4 ─────────────────────────────────────────────────────────────────────────────────────────────────────────────────
def test_s4_dead_and_silent_waiters_are_cleared_with_work_queued(tmp_path):
    lab(tmp_path)
    d = heavy_leg.waiters_dir(tmp_path / "heavy.lock")
    d.mkdir()
    gone = subprocess.Popen([sys.executable, "-c", "pass"])
    gone.wait()
    alive = os.getppid()                                    # a live process that is no leg: a pid used again
    (d / ("%d.json" % gone.pid)).write_text(json.dumps({"pid": gone.pid, "priority": "refill", "since": 0}))
    (d / ("%d.json" % alive)).write_text(json.dumps({"pid": alive, "priority": "safety", "since": 0, "line": 1}))
    os.utime(d / ("%d.json" % alive), (time.time() - heavy_leg.GONE_S - 5,) * 2)
    p = start(tmp_path, lane(tmp_path, "A"), "A")
    out, _ = p.communicate(timeout=30)
    assert p.returncode == 0, out
    assert files(tmp_path) == []


def test_s4_a_silent_waiter_holds_nobody_back_and_a_lost_file_is_written_again(tmp_path, monkeypatch):
    lab(tmp_path)
    lock = tmp_path / "heavy.lock"
    d = heavy_leg.waiters_dir(lock)
    d.mkdir()
    f = d / ("%d.json" % os.getppid())
    f.write_text(json.dumps({"pid": os.getppid(), "priority": "safety", "since": 0, "line": 1}))
    assert len(heavy_leg.read_waiters(lock)) == 1
    os.utime(f, (time.time() - heavy_leg.SILENT_S - 5,) * 2)
    assert heavy_leg.read_waiters(lock) == [] and f.exists()
    monkeypatch.setattr(heavy_leg, "BEAT_S", 0)
    monkeypatch.setattr(heavy_leg, "slot_line", lambda *a: "")
    fd, mine, n = hold(tmp_path), d / ("%d.json" % os.getpid()), []

    def wanted():
        n.append(mine.exists())
        if len(n) == 3:
            mine.unlink()
        if len(n) == 8:
            os.close(fd)
        return True
    got, rc = heavy_leg.wait_in_line(ns(tmp_path), lock, {"pid": os.getpid(), "priority": "normal", "since": 1.0}, tmp_path / "s.json", {}, wanted)
    assert rc is None and got is not None
    os.close(got)
    assert n[:3] == [True] * 3 and n[4], n
    assert not mine.exists()


# ── S5 ─────────────────────────────────────────────────────────────────────────────────────────────────────────────────
def said(tmp: Path) -> str:
    r = subprocess.run([sys.executable, str(HL), "line", "--lock", str(tmp / "heavy.lock"), "--queue-state",
                        str(tmp / "queue-state.json"), "--queue-dir", str(tmp / "queue")], capture_output=True, text=True, timeout=30)
    assert r.returncode == 0 and r.stdout.count("\n") == 1, r
    return r.stdout.strip()


def test_s5_one_line_says_who_holds_the_slot_and_who_is_next(tmp_path):
    lab(tmp_path)
    assert said(tmp_path) == "test slot: free · nobody in line"
    a, b, s = lane(tmp_path, "A"), lane(tmp_path, "B"), lane(tmp_path, "S", "0000000s-x.md")
    pa = start(tmp_path, a, "A", sleep="9")
    until(lambda: st(a).get("state") == "running", what="A runs")
    pb = start(tmp_path, b, "B")
    until(lambda: len(heavy_leg.read_waiters(tmp_path / "heavy.lock")) == 1, what="B in line")
    ps = start(tmp_path, s, "S")
    until(lambda: len(heavy_leg.read_waiters(tmp_path / "heavy.lock")) == 2, what="S in line")
    line = said(tmp_path)
    print("[S5]", line)
    assert re.fullmatch(r"test slot: A pins since \d\d:\d\d ET \(running\) · next: S pins \(safety, in line since \d\d:\d\d ET\) "
                        r"· 2 in line", line), line
    set_gate(tmp_path, True)
    assert said(tmp_path).endswith(" · no leg starts before the gate ends (00x.md in its pre-merge gate)")
    set_gate(tmp_path, False)
    for p in (pa, pb, ps):
        p.communicate(timeout=60)
    assert (tmp_path / "order.txt").read_text().split() == ["A", "S", "B"]
    assert any("in line, 1 before this leg — test slot: A pins" in x or "in line, 0 before this leg — test slot: A pins" in x
               for x in st(b)["lines"]), st(b)


# ── S6 ─────────────────────────────────────────────────────────────────────────────────────────────────────────────────
def test_s6_a_safety_leg_is_named_by_its_lanes_brief(tmp_path):
    import queue_daemon
    assert heavy_leg.SAFETY_BRIEF.pattern == queue_daemon.SAFETY_TIER.pattern
    for brief, want in (("0000000da2-x.md", "safety"), ("00000od1-x.md", "normal"), ("00000000x.md", "normal"), ("", "normal")):
        state = lane(tmp_path, "A", brief)
        assert heavy_leg.line_priority("normal", state) == want, brief
        assert heavy_leg.line_priority("normal", state.parent.parent / "all.state") == want, brief
    state = lane(tmp_path, "A", "0000000da2-x.md")
    assert heavy_leg.line_priority("refill", state) == "safety" and heavy_leg.line_priority("parked", state) == "parked"
    assert heavy_leg.line_priority("safety", lane(tmp_path, "B")) == "safety"
    (state.parent.parent / "route.json").write_text("not json")
    assert heavy_leg.line_priority("normal", state) == "normal"


@pytest.mark.parametrize("empty", [True, False])
def test_s6_the_order(empty):
    w = [dict(pid=i, line=1, priority=p, expect_min=e, since=t) for i, (p, e, t) in enumerate(
        [("normal", 1, 1), ("safety", 30, 5), ("refill", 9, 3), ("safety", 5, 6), ("refill", 2, 4), ("parked", 1, 2)])]
    got = [x["pid"] for x in sorted(w, key=lambda x: heavy_leg.line_key(x, empty))]
    assert got == ([1, 3, 4, 2, 0, 5] if empty else [1, 3, 0, 5, 2, 4])
    assert [x["pid"] for x in heavy_leg.ahead(w[got[2]], w, empty)] == got[:2]


# ── S7 ─────────────────────────────────────────────────────────────────────────────────────────────────────────────────
def test_s7_off_is_the_old_wait(tmp_path):
    lab(tmp_path, gate=True)
    state = lane(tmp_path, "S", "0000000s-x.md")
    p = start(tmp_path, state, "S", env={"HEAVY_LEG_LINE": "off"})
    until(lambda: st(state).get("state") == "waiting-gate", what="waiting for the gate")
    assert not free(tmp_path) and st(state)["priority"] == "normal"
    set_gate(tmp_path, False)
    out, _ = p.communicate(timeout=40)
    assert p.returncode == 0, out


# ── S8 ─────────────────────────────────────────────────────────────────────────────────────────────────────────────────
def test_s8_a_gates_own_run_waits_for_no_lane_leg(tmp_path):
    lab(tmp_path, gate=True)
    state = lane(tmp_path, "S", "0000000s-x.md")
    p = start(tmp_path, state, "S")
    until(lambda: st(state).get("state") == "waiting-gate", what="the lane leg waits for the gate")
    g = start(tmp_path, tmp_path / "g.state", "G", "--gate-call", "route-gate", wait="10")
    out, _ = g.communicate(timeout=30)
    assert g.returncode == 0, out
    set_gate(tmp_path, False)
    p.communicate(timeout=30)
    assert (tmp_path / "order.txt").read_text().split() == ["G", "S"]


# ── S9 ─────────────────────────────────────────────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("gate, cfg, wait, rc, words", [
    (True, "heavy_leg: {gate_phase: refuse}\n", "40", 7, "REFUSED — GATE PHASE: the daemon is in a gate"),
    (True, "heavy_leg: {gate_phase_wait_s: 1}\n", "0.2", 7, "REFUSED — GATE PHASE: still in a gate after 1s"),
    (False, "heavy_leg: {}\n", "0.6", 4, "not taken within 0s; nothing run")])
def test_s9_the_old_exits(tmp_path, gate, cfg, wait, rc, words):
    lab(tmp_path, gate=gate)
    (tmp_path / "c.yaml").write_text(cfg)
    other = Stranger(tmp_path / "heavy.lock")
    p = start(tmp_path, lane(tmp_path, "A"), "A", "--config", str(tmp_path / "c.yaml"), wait=wait)
    out, _ = p.communicate(timeout=30)
    other.free()
    assert p.returncode == rc and words in out, out
    assert not (tmp_path / "order.txt").exists() and files(tmp_path) == []


# ── S10 ────────────────────────────────────────────────────────────────────────────────────────────────────────────────
def test_s10_the_lane_runner_waits_for_a_gate_in_the_line(tmp_path):
    t = (ROOT / "scripts" / "lane_templates" / "legrun.sh.tmpl").read_text()
    assert "$H gate" not in t and '$H run --state "$O/$N.state"' in t
    assert "heavy_leg.py line" in (ROOT / "scripts" / "lane_card.md").read_text()
