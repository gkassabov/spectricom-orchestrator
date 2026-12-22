# filename: tests/test_outage_push_1.py
"""[OUTAGE-PUSH-1] S7-CORE-93 Lane OE8 (dream DR-2026-12-22-3; Kanban 2248): 2026-12-22 01:58 to 08:41 the queue was dead,
the nightly was missed, ms1 died in its gate, and nobody was told. tmp_path only: no route, no toast, no Slack.
  OP-1  replay: a beat 7 h old from another boot, queue running before → one outage alert (shown, not record only) naming
        the gap, the dead route and the missed nightly, "not sent" for the phone, and the queue fires again
  OP-2  a pause George or a safety stop set before the outage is NEVER lifted: it stays, under its own name and time,
        nothing fires, with an empty queue too; a plain `resume` still does not lift the safety one
  OP-3  every other reason not to resume leaves the queue paused start:queue-non-empty, said in the alert
  OP-4  a pause request no daemon read counts as George's pause
  OP-5  a gap under 30 min, no beat, or OUTAGE_PUSH=off: the start is as before, and no outage alert
  OP-6  a short gap with a dead route: a route-died alert, shown; the missed nightly is record only again under =off
  OP-7  the beat: nothing before the loop runs; then status, pause, boot; =off removes a beat left behind
"""
import json
import sys
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import owner_alert  # noqa: E402
import queue_daemon as qd  # noqa: E402
from tests.test_control_scope import Daemon  # noqa: E402

SAFETY = ("safety-red:0000000ab-x", "two-product-reds:a+b", "executor-auth:expired", "stop-on-failure:0000000ab-x.md",
          "safety-red:demotion-self-merge:r:abc")


def ago(minutes):
    return (datetime.now() - timedelta(minutes=minutes)).isoformat(timespec="seconds")


class Outage(Daemon):
    def __init__(self, tmp_path, monkeypatch):
        super().__init__(tmp_path, monkeypatch)
        self.toasts = []
        monkeypatch.setattr(owner_alert, "show_toast", lambda t, b: self.toasts.append((t, b)) or "desktop toast shown")
        for v in ("OWNER_ALERT", "OWNER_ALERT_TOAST", "OWNER_ALERT_DIR", "OUTAGE_PUSH", "ORCH_NIGHTLY_MISSED"):
            monkeypatch.delenv(v, raising=False)
        monkeypatch.setattr(qd, "boot_id", lambda: "boot-now")

    def before(self, status="running", reason=None, gap=420, boot="boot-old", beat_status=None, **state):
        """What the last daemon left: queue-state.json and its last heartbeat."""
        at = ago(gap)
        s = {"daemon_status": status, "paused_reason": reason, "paused_at": at if reason else None, "control_ack": 0,
             "consecutive_count": 0, "config": {"cooldown_seconds": 0}}
        s.update(state)
        self.state_file.write_text(json.dumps(s))
        self.d._load_state()
        self.d.prior_beat = {"at": at, "boot_id": boot, "daemon_status": beat_status or status, "paused_reason": reason}
        return at

    def run(self, sleeps=1):
        self.stop_after(sleeps)
        self.d.run_loop()

    def dead(self, stem="ms1"):
        self.monkeypatch.setattr(self.d, "_clear_stale_markers", lambda: [("m", {"repo": "r", "batch_id": stem})])

    def alerts(self, kind=None):
        rs = [json.loads(p.read_text()) for p in sorted((self.orch / "state" / "owner-alerts").glob("*.json"))]
        return [r for r in rs if kind is None or r["kind"] == kind]


@pytest.fixture
def o(tmp_path, monkeypatch):
    return Outage(tmp_path, monkeypatch)


def nightly(o):
    cfg = yaml.safe_load(qd.REPOS_CONFIG.read_text())
    cfg["repos"]["r"]["full_gate_nightly"] = (datetime.now() - timedelta(minutes=5)).strftime("%H:%M")
    qd.REPOS_CONFIG.write_text(yaml.safe_dump(cfg))
    o.d.full_gate = {"r": {"ran_day": "2026-01-01"}}
    o.d._run_full_gate = lambda repo, hhmm: 0


def test_op1_told_once_and_running_again(o, capsys):
    if datetime.now().hour == 0 and datetime.now().minute < 6:
        pytest.skip("the window would be yesterday's")
    o.brief("00-ms1")
    o.before()
    o.dead()
    nightly(o)
    o.run(2)
    assert o.fired == ["00-ms1.md"], capsys.readouterr().out
    [a] = o.alerts("outage")
    assert "(7 h 0 min)" in a["text"] and "Died on the way: ms1 (r)" in a["text"] and "Nightly missed: r " in a["text"]
    assert "running again by itself" in a["text"] and "Phone: Slack not configured" in a["text"]
    assert a["toast"] == "desktop toast shown" and len(o.toasts) == 1, "one alert for the whole outage"
    assert {r["toast"] for r in o.alerts() if r["kind"] != "outage"} == {"named in the outage alert"}
    assert {r["kind"] for r in o.alerts()} == {"outage", "route-died", "nightly-missed"}


@pytest.mark.parametrize("queued", [True, False])
@pytest.mark.parametrize("reason", ("operator",) + SAFETY)
def test_op2_an_owner_pause_or_a_safety_stop_is_never_lifted(o, reason, queued):
    if queued:
        o.brief("00-x")
    at = o.before("paused", reason)
    o.run(3)
    assert o.fired == [] and {s for s in o.sleeps} == {("paused", reason)}
    assert o.d.paused_reason == reason and o.d.paused_at == at
    [a] = o.alerts("outage")
    assert f"paused ({reason})" in a["text"] and "running again" not in a["text"]
    if reason != "operator":
        o.sleeps.clear()
        o.d.status = "paused"
        rc, said = o.issue("resume")
        assert rc != 0 and "a stop only George" in said, "the command line refuses it"
        qd.control_file().write_text(json.dumps({"id": 99, "action": "resume", "issued_status": "paused",
                                                 "issued_paused_reason": reason}))
        o.d._poll_control()                       # and the daemon refuses a request written past it
        assert o.d.status == "paused" and "a stop only George" in o.d.control_result


def test_op2_a_stale_running_beat_does_not_outvote_the_saved_pause(o):
    o.brief("00-x")
    o.before("paused", "safety-red:0000000ab-x", beat_status="running")
    o.d.prior_beat["paused_reason"] = None
    o.run(2)
    assert o.fired == [] and o.d.paused_reason == "safety-red:0000000ab-x"


def test_op2_start_running_does_not_lift_it_either(o):
    o.brief("00-x")
    o.before("paused", "two-product-reds:a+b")
    o.d.start_running = True
    o.run(2)
    assert o.fired == [] and o.d.paused_reason == "two-product-reds:a+b"


def _kill(o):
    (o.orch / "KILL").write_text("{}")


def _stop(o):
    (o.orch / "STOP").write_text("")


def _again(o):
    o.dead()
    (o.orch / "state" / "outage-last.json").write_text(json.dumps({"died": ["ms1"]}))


CASES = {
    "other pause": (dict(status="paused", reason="stop-on-failure:00-y.md"), None, "the queue was paused"),
    "start pause": (dict(status="paused", reason="start:queue-non-empty"), None, "the queue was paused"),
    "stopped": (dict(status="stopped"), None, "the queue was stopped"),
    "beat paused": (dict(beat_status="paused"), None, "last heartbeat says paused"),
    "same boot": (dict(boot="boot-now"), None, "the machine did not restart"),
    "no boot id": (dict(boot=""), None, "the machine did not restart"),
    "KILL": ({}, _kill, "KILL is set"),
    "STOP": ({}, _stop, "a STOP marker is present"),
    "red main": (dict(red_on_main={"repo": "r"}), None, "main is red"),
    "last red": (dict(failed=[{"finished_at": "2026-12-22T01:00:00"}],
                      completed=[{"finished_at": "2026-12-21T01:00:00"}]), None, "the last route ended red"),
    "cap": (dict(consecutive_count=10 ** 6), None, "at its cap"),
    "died twice": ({}, _again, "ms1 also died in the outage before"),
}


@pytest.mark.parametrize("name", sorted(CASES))
def test_op3_not_resumed(o, name):
    kw, act, want = CASES[name]
    o.brief("00-x")
    o.before(**kw)
    if act:
        act(o)
    o.run(2)
    assert o.fired == [] and o.d.paused_reason == "start:queue-non-empty", name
    [a] = o.alerts("outage")
    assert want in a["text"] and "not resumed by itself" in a["text"] and "queue_daemon.py resume" in a["text"]


def test_op3_a_dead_routes_dirty_tree_holds(o, monkeypatch):
    o.brief("00-x")
    o.before()
    monkeypatch.setattr(o.d, "_recover_dead_routes", lambda: "start:dirty-tree:r")
    o.run(2)
    assert o.fired == [] and o.d.paused_reason == "start:dirty-tree:r"
    assert "a dead route's tree needs a look" in o.alerts("outage")[0]["text"]


def test_op4_an_unread_pause_request_is_a_pause(o):
    o.brief("00-x")
    o.before()
    qd.control_file().write_text(json.dumps({"id": 7, "action": "pause"}))
    o.run(2)
    assert o.fired == [] and o.d.paused_reason == "operator"


@pytest.mark.parametrize("how", ["short", "no beat", "off"])
def test_op5_as_before(o, how, monkeypatch):
    o.brief("00-x")
    o.before("paused", "operator", gap=29 if how == "short" else 420)
    if how == "no beat":
        o.d.prior_beat = None
    if how == "off":
        monkeypatch.setenv("OUTAGE_PUSH", "off")
    o.run(1)
    assert o.fired == [] and o.d.paused_reason == "start:queue-non-empty" and o.alerts("outage") == []


def test_op6_route_died_is_shown(o, monkeypatch):
    o.before(gap=2)
    o.dead()
    o.run(1)
    [a] = o.alerts("route-died")
    assert "ms1 (r) died" in a["text"] and a["toast"] == "desktop toast shown" and o.alerts("outage") == []
    for k in ("outage", "nightly-missed", "route-died"):
        assert k in owner_alert.KINDS and not owner_alert.record_only(k)
    monkeypatch.setenv("OUTAGE_PUSH", "off")
    assert owner_alert.record_only("nightly-missed") and owner_alert.OUTAGE_VAR == qd.OUTAGE_VAR


def test_op7_the_beat(o, monkeypatch):
    f = qd.heartbeat_file()
    qd.beat(o.d)
    assert not f.exists(), "a command-line process never beats"
    f.write_text(json.dumps({"at": "x", "pid": 1}))
    o.d.is_daemon, o.d.status, o.d.paused_reason = True, "paused", "operator"
    stop = threading.Event()
    t = qd.start_heartbeat(o.d, every_s=0.01, stop=stop)
    assert o.d.prior_beat == {"at": "x", "pid": 1}, "the old beat is read before the first new one"
    for _ in range(300):
        got = qd._read_json(f)
        if got.get("boot_id"):
            break
        time.sleep(0.01)
    qd.stop_heartbeat(o.d)
    t.join(5)
    assert (got["daemon_status"], got["paused_reason"], got["boot_id"]) == ("paused", "operator", "boot-now")
    monkeypatch.setenv("OUTAGE_PUSH", "off")
    assert qd.start_heartbeat(o.d) is None and not f.exists()
