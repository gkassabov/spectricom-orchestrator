"""[HEAVY-LOCK-PRIORITY-HOLD-1] Kanban 1018, rules (o) and (n) (D-S7CORE64-06; L-571, L-572) — scripts/heavy_leg.py:
  O1 rank: refill before normal before parked; within refill the shortest expected leg first; dead waiters ignored.
  O2 queue empty: two legs wait on a held heavy.lock, normal first, refill second → on release the refill leg runs first.
  O3 queue empty: a normal leg yields to a live refill waiter (refused at its --lock-wait, nothing run); with work
     queued the same leg takes the free lock at once (first come, first served, as before).
  N1 a parked leg refuses (exit 5, nothing run) while the nightly full gate runs, and inside 02:30–03:15 ET.
  N2 a normal leg in the window runs; a parked leg outside the window, nightly idle, runs.
Tmp dirs only; never the daemon's state, never the live queue or heavy.lock."""
import fcntl
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
HL = ROOT / "scripts" / "heavy_leg.py"
sys.path.insert(0, str(ROOT / "scripts"))
import heavy_leg  # noqa: E402


def qstate(tmp: Path, full=None) -> Path:
    q = tmp / "queue-state.json"
    q.write_text(json.dumps({"current_batch": None, "full_gate_running": full}))
    return q


def qdir(tmp: Path, queued: bool) -> Path:
    d = tmp / "queue"
    d.mkdir(exist_ok=True)
    if queued:
        (d / "000001-x.md").write_text("#!queue repo=orchestrator\n")
    return d


def marker_cmd(tmp: Path, name: str) -> list[str]:
    """A leg that appends its name to order.txt, then holds the lock half a second."""
    return [sys.executable, "-c", "import time; open(%r,'a').write(%r + '\\n'); time.sleep(0.5)" % (str(tmp / "order.txt"), name)]


def args(tmp: Path, state: str, q: Path, queue: Path, *extra, wait="20"):
    return [sys.executable, str(HL), "run", "--state", str(tmp / state), "--lock", str(tmp / "heavy.lock"),
            "--lock-wait", wait, "--queue-state", str(q), "--queue-dir", str(queue), "--poll", "0.05",
            "--watch-every", "0.2", *extra]


def hold_lock(tmp: Path) -> int:
    fd = os.open(str(tmp / "heavy.lock"), os.O_RDWR | os.O_CREAT, 0o644)
    fcntl.flock(fd, fcntl.LOCK_EX)
    return fd


def wait_for_waiters(tmp: Path, n: int) -> None:
    end = time.monotonic() + 10
    while time.monotonic() < end:
        if len(heavy_leg.read_waiters(tmp / "heavy.lock")) >= n:
            return
        time.sleep(0.05)
    raise AssertionError("waiters never registered")


# ── O1 · rank ──────────────────────────────────────────────────────────────────────────────────────────────────────
def test_o1_rank_refill_shortest_first_then_normal_then_parked():
    me = os.getpid()
    ws = [{"pid": me, "priority": "parked", "since": 1}, {"pid": me, "priority": "normal", "since": 2},
          {"pid": me, "priority": "refill", "expect_min": 30, "since": 3},
          {"pid": me, "priority": "refill", "expect_min": 5, "since": 4},
          {"pid": me, "priority": "refill", "since": 0}]
    order = sorted(ws, key=heavy_leg.rank)
    print("[O1]", [(w["priority"], w.get("expect_min")) for w in order])
    assert [(w["priority"], w.get("expect_min")) for w in order] == [
        ("refill", 5), ("refill", 30), ("refill", None), ("normal", None), ("parked", None)]


def test_o1_my_turn_ignores_dead_waiters(tmp_path):
    lock = tmp_path / "heavy.lock"
    d = heavy_leg.waiters_dir(lock)
    d.mkdir()
    dead = subprocess.Popen([sys.executable, "-c", "pass"])
    dead.wait()
    (d / ("%d.json" % dead.pid)).write_text(json.dumps({"pid": dead.pid, "priority": "refill", "since": 0}))
    me = {"pid": os.getpid(), "priority": "normal", "since": 1}
    assert heavy_leg.my_turn(me, heavy_leg.read_waiters(lock))
    assert not (d / ("%d.json" % dead.pid)).exists()


# ── O2 · on release, the refill leg first ─────────────────────────────────────────────────────────────────────────
def test_o2_empty_queue_refill_leg_runs_before_an_earlier_normal_leg(tmp_path):
    q, queue = qstate(tmp_path), qdir(tmp_path, queued=False)
    fd = hold_lock(tmp_path)
    normal = subprocess.Popen(args(tmp_path, "n.json", q, queue, "--priority", "normal", "--", *marker_cmd(tmp_path, "normal")),
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    wait_for_waiters(tmp_path, 1)
    refill = subprocess.Popen(args(tmp_path, "r.json", q, queue, "--priority", "refill", "--expect-min", "8", "--",
                                   *marker_cmd(tmp_path, "refill")), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    wait_for_waiters(tmp_path, 2)
    os.close(fd)
    assert refill.wait(30) == 0 and normal.wait(30) == 0
    order = (tmp_path / "order.txt").read_text().split()
    print("[O2]", order)
    assert order == ["refill", "normal"]
    assert heavy_leg.read_waiters(tmp_path / "heavy.lock") == []


# ── O3 · a normal leg yields only while the queue is empty ────────────────────────────────────────────────────────
@pytest.mark.parametrize("queued, rc, ran", [(False, 4, False), (True, 0, True)])
def test_o3_normal_leg_yields_to_a_live_refill_waiter_only_when_the_queue_is_empty(tmp_path, queued, rc, ran):
    q, queue = qstate(tmp_path), qdir(tmp_path, queued=queued)
    d = heavy_leg.waiters_dir(tmp_path / "heavy.lock")
    d.mkdir()
    (d / ("%d.json" % os.getpid())).write_text(json.dumps({"pid": os.getpid(), "priority": "refill", "since": 0}))
    r = subprocess.run(args(tmp_path, "n.json", q, queue, "--priority", "normal", "--", *marker_cmd(tmp_path, "normal"), wait="1"),
                       capture_output=True, text=True, timeout=30)
    print("[O3 queued=%s]" % queued, r.returncode, r.stdout.strip().splitlines()[-1:])
    assert r.returncode == rc, r.stdout + r.stderr
    assert (tmp_path / "order.txt").exists() is ran


# ── N · the nightly hold ──────────────────────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("full, at", [("2026-11-28 02:30 nightly", "2026-11-28T10:00:00-05:00"),
                                      (None, "2026-11-28T02:45:00-05:00"), (None, "2026-11-28T03:14:00-05:00")])
def test_n1_parked_leg_refused_while_the_nightly_runs_or_in_its_window(tmp_path, full, at):
    q, queue = qstate(tmp_path, full=full), qdir(tmp_path, queued=False)
    r = subprocess.run(args(tmp_path, "p.json", q, queue, "--priority", "parked", "--at", at, "--",
                            *marker_cmd(tmp_path, "parked")), capture_output=True, text=True, timeout=30)
    print("[N1]", r.returncode, r.stdout.strip())
    assert r.returncode == 5, r.stdout + r.stderr
    assert "REFUSED — PARKED LEG HELD" in r.stdout
    assert not (tmp_path / "order.txt").exists()
    assert json.loads((tmp_path / "p.json").read_text())["state"] == "refused"


@pytest.mark.parametrize("priority, at", [("normal", "2026-11-28T02:45:00-05:00"), ("parked", "2026-11-28T03:15:00-05:00"),
                                          ("parked", "2026-11-28T10:00:00-05:00")])
def test_n2_normal_leg_in_the_window_and_parked_leg_outside_it_run(tmp_path, priority, at):
    q, queue = qstate(tmp_path), qdir(tmp_path, queued=False)
    r = subprocess.run(args(tmp_path, "x.json", q, queue, "--priority", priority, "--at", at, "--",
                            *marker_cmd(tmp_path, priority)), capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stdout + r.stderr
    assert (tmp_path / "order.txt").read_text().split() == [priority]


def test_n_window_is_eastern_time():
    from datetime import datetime, timezone
    assert heavy_leg.in_nightly_window(datetime(2026, 11, 28, 7, 40, tzinfo=timezone.utc))        # 02:40 EST
    assert not heavy_leg.in_nightly_window(datetime(2026, 11, 28, 2, 40, tzinfo=timezone.utc))    # 21:40 EST
