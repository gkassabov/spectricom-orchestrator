# filename: tests/test_queue_take_ack_wait_1.py
"""[APPLY-PAUSE-ACK-WAIT-1] Kanban 1305 — rule -16 (a) (D-S7CORE76-16): one shared helper (scripts/queue_take.py +
scripts/queue_take.sh) takes the queue: request the pause, wait until paused AND no route live — bounded by the live
route's remaining wall, never a fixed 15 s — withdraw its own request on its own timeout, resume only its own pause.

  Q1 a pause requested while a live route ends after 40 s → take waits and returns 0 (queue_daemon's own `pause`
     gives up at 15 s on the same state: request_control rc 1).
  Q2 the bound is the live route's remaining wall (+ margin), the idle wait with no route live, never 15 s.
  Q3 on its own timeout no pending pause is left: the control request becomes `withdrawn`, and a daemon that reads it
     afterwards does not pause; the token is gone.
  Q4 a resume before the ACK is refused (no token; a requested-not-acknowledged token; the shell's qt_release before
     qt_take); resume uses the exact paused_reason and lifts only our pause — a later pause, or one that was not ours,
     is left as it is.
Every path is under tmp_path (queue_daemon.ORCH_DIR / QUEUE_STATE patched, as tests/test_queue_pause.py does); the
"daemon" is a function the fake clock drives. No test reads, pauses or signals the live daemon.
"""
import json
import os
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
import queue_daemon  # noqa: E402
import queue_take  # noqa: E402


class FakeDaemon:
    """queue-state.json under tmp_path, a live route that returns at `route_ends` (fake seconds); after it returns
    the daemon applies the control request once, by id, as _poll_control does (pause → paused operator)."""

    def __init__(self, tmp_path, monkeypatch, route_ends=40.0, wall_left=600.0, status="running"):
        self.orch = tmp_path / "orch"
        (self.orch / "state").mkdir(parents=True)
        self.state_file = tmp_path / "queue-state.json"
        monkeypatch.setattr(queue_daemon, "ORCH_DIR", self.orch)
        monkeypatch.setattr(queue_daemon, "QUEUE_STATE", self.state_file)
        self.t, self.route_ends = 0.0, route_ends
        started = datetime.now() - timedelta(seconds=3000)
        self.st = {"pid": os.getpid(), "daemon_status": status, "paused_reason": None, "paused_at": None,
                   "control_ack": 0, "control_result": None,
                   "current_batch": {"file": "0000009999-x-1.md", "started_at": started.isoformat(),
                                     "wall": {"seconds": 3000 + wall_left}} if route_ends is not None else None}
        self.save()

    def save(self):
        queue_daemon._write_json_atomic(self.state_file, self.st)

    def clock(self):
        return self.t

    def poll(self):
        req = queue_daemon._read_json(queue_daemon.control_file())
        rid = req.get("id")
        if isinstance(rid, int) and rid > self.st["control_ack"]:
            if req.get("action") == "pause":
                self.st.update(daemon_status="paused", paused_reason="operator", paused_at=datetime.now().isoformat())
                result = "pause → paused (operator)"
            elif req.get("action") == "resume" and self.st["daemon_status"] == "paused" \
                    and req.get("reason") == self.st["paused_reason"]:
                self.st.update(daemon_status="running", paused_reason=None, paused_at=None)
                result = "resume → running"
            else:
                result = f"unknown action {req.get('action')!r} — ignored"
            self.st.update(control_ack=rid, control_result=result)
            self.save()

    def sleep(self, s):
        self.t += s
        if self.route_ends is not None and self.t >= self.route_ends and self.st["current_batch"]:
            self.st["current_batch"] = None
            self.save()
        if not self.st["current_batch"]:
            self.poll()


@pytest.fixture
def token(tmp_path):
    return tmp_path / "take.token"


def test_Q1_a_route_that_ends_after_40s_is_waited_for_and_the_queue_taken(tmp_path, monkeypatch, token):
    d = FakeDaemon(tmp_path, monkeypatch, route_ends=40.0)
    rc, msg = queue_daemon.request_control("pause", wait_s=0.05, poll_s=0.01)
    assert rc == 1 and "no acknowledgement" in msg          # today's own pause path gives up while the route runs
    queue_daemon.control_file().unlink()                    # (that request is not this test's subject)
    assert queue_take.take(token, poll_s=5.0, clock=d.clock, sleep=d.sleep) == 0
    assert d.t >= 40.0 > queue_daemon.CONTROL_ACK_WAIT_S
    tok = json.loads(token.read_text())
    assert tok["state"] == "taken" and tok["owned"] and tok["paused_reason"] == "operator"
    assert d.st["daemon_status"] == "paused" and d.st["current_batch"] is None


def test_Q2_the_bound_is_the_routes_remaining_wall_never_15s():
    now = datetime(2026, 12, 8, 22, 0, 0)
    live = {"current_batch": {"file": "b.md", "started_at": (now - timedelta(seconds=1000)).isoformat(),
                              "wall": {"seconds": 9360}}}
    assert queue_take.bound_s(live, now) == 9360 - 1000 + queue_take.MARGIN_S
    assert queue_take.bound_s({"current_batch": None}, now) == queue_take.IDLE_WAIT_S
    assert queue_take.bound_s({"current_batch": {"file": "b.md"}}, now) == queue_take.NO_WALL_WAIT_S
    assert min(queue_take.IDLE_WAIT_S, queue_take.MARGIN_S) > queue_daemon.CONTROL_ACK_WAIT_S


def test_Q3_on_its_own_timeout_no_pending_pause_is_left(tmp_path, monkeypatch, token):
    d = FakeDaemon(tmp_path, monkeypatch, route_ends=500.0)
    assert queue_take.take(token, max_wait_s=60.0, poll_s=5.0, clock=d.clock, sleep=d.sleep) == 1
    req = queue_daemon._read_json(queue_daemon.control_file())
    assert req["action"] == "withdrawn" and req["id"] == 1
    assert not token.exists()
    d.sleep(1000.0)                                         # the route returns; the daemon reads the control file
    assert d.st["daemon_status"] == "running" and d.st["control_ack"] == 1
    assert "ignored" in d.st["control_result"]


def test_Q4_a_resume_before_the_ack_is_refused(tmp_path, monkeypatch, token):
    d = FakeDaemon(tmp_path, monkeypatch, route_ends=500.0)
    assert queue_take.release(token) == 3                   # no token
    token.write_text(json.dumps({"state": "requested", "owned": True, "rid": 1}))
    assert queue_take.release(token) == 3                   # requested, not acknowledged
    assert d.st["daemon_status"] == "running" and not queue_daemon.control_file().exists()
    r = subprocess.run(["bash", "-c", "source scripts/queue_take.sh; qt_release"], cwd=ROOT, capture_output=True,
                       text=True, timeout=30)
    assert r.returncode == 3 and "RESUME REFUSED" in r.stderr


def test_Q4_resume_lifts_only_our_pause_with_its_exact_reason(tmp_path, monkeypatch, token):
    d = FakeDaemon(tmp_path, monkeypatch, route_ends=10.0)
    assert queue_take.take(token, poll_s=5.0, clock=d.clock, sleep=d.sleep) == 0
    d.st.update(paused_at=(datetime.now() + timedelta(seconds=5)).isoformat())   # a later pause, not ours
    d.save()
    assert queue_take.release(token) == 3 and d.st["daemon_status"] == "paused"
    d.st.update(paused_at=json.loads(token.read_text())["paused_at"])            # our own pause again
    d.save()
    monkeypatch.setattr(queue_take.qd, "request_control", _resume_through(d))
    assert queue_take.release(token) == 0
    assert d.st["daemon_status"] == "running" and not token.exists()
    assert queue_daemon._read_json(queue_daemon.control_file())["reason"] == "operator"


def test_Q4_a_pause_that_was_not_ours_is_left_as_it_is(tmp_path, monkeypatch, token):
    d = FakeDaemon(tmp_path, monkeypatch, route_ends=None, status="paused")
    d.st.update(paused_reason="safety-red:x", paused_at=datetime.now().isoformat())
    d.save()
    assert queue_take.take(token, poll_s=5.0, clock=d.clock, sleep=d.sleep) == 0
    assert not queue_daemon.control_file().exists()         # no pause requested
    assert queue_take.release(token) == 0
    assert d.st["daemon_status"] == "paused" and d.st["paused_reason"] == "safety-red:x"
    assert not queue_daemon.control_file().exists()         # no resume requested


def test_Q5_the_shell_half_parses():
    for f in ("scripts/queue_take.sh", "scripts/owner_flow.sh"):
        assert subprocess.run(["bash", "-n", f], cwd=ROOT).returncode == 0, f


def _resume_through(d):
    real = queue_daemon.request_control

    def rc(action, **kw):
        kw.update(wait_s=0.0, poll_s=0.01)
        out = real(action, **kw)
        d.poll()
        st = queue_daemon.read_persisted_state()
        return (0, "acknowledged") if st.get("daemon_status") == "running" else out
    return rc
