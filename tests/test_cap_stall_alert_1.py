"""[CAP-STALL-ALERT-1] S7-CORE-83 Lane B (RA-3: only adds a check). A queue held by the consecutive cap reaches Gemma
at once as one record-only owner alert (kind gemma-step, no desktop toast); the count is never reset by it.

Evidence: 2026-12-14 01:06:41 a rule #12 restart loaded consecutive_count 100, paused start:queue-non-empty, and the
restart script's bare `resume` was refused ("max-consecutive:100 still reached") — the queue sat 19 min, nobody told.
CS-1 record-only kind · CS-2/3/4 refused resume (CAP-STALL-REFUSED-1) · CS-5/6 start (CAP-STALL-START-1) ·
CS-7 max-consecutive: notice · CS-8/9 status (CAP-STALL-STATUS-1).
"""
import json
import sys
from datetime import datetime, timedelta
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import owner_alert  # noqa: E402
import queue_daemon  # noqa: E402
from tests.test_control_scope import Daemon  # noqa: E402

RESET = "python3 queue_daemon.py resume --reset-consecutive"


def records(orch: Path, kind=None):
    out = [json.loads(p.read_text()) for p in sorted((orch / "state" / "owner-alerts").glob("*.json"))]
    return [r for r in out if kind is None or r["kind"] == kind]


@pytest.fixture
def toasts(monkeypatch):
    shown = []
    monkeypatch.setattr(owner_alert, "show_toast", lambda title, body: shown.append((title, body)) or "desktop toast shown")
    for var in ("OWNER_ALERT", "OWNER_ALERT_TOAST", "OWNER_ALERT_DIR", "ORCH_CAP_ALERT"):
        monkeypatch.delenv(var, raising=False)
    return shown


@pytest.fixture
def daemon(tmp_path, monkeypatch, toasts):
    w = Daemon(tmp_path, monkeypatch)
    w.toasts = toasts
    w.d.config["max_consecutive"] = 100
    return w


def held(w, reason="start:queue-non-empty", count=100):
    d = w.d
    d.is_daemon = True
    d.status, d.paused_reason = "paused", reason
    d.paused_at = (datetime.now() - timedelta(seconds=60)).isoformat()
    d.consecutive_count = count
    d._save_state()
    return d


class TestCS1RecordOnlyKind:
    def test_CS1_a_gemma_step_is_recorded_and_never_toasted(self, tmp_path, toasts):
        said = owner_alert.push("gemma-step", "queue held", key="k", orch_dir=tmp_path)
        [r] = records(tmp_path)
        assert r["kind"] == "gemma-step" and r["state"] == "pending" and "Gemma's step" in r["title"]
        assert r["toast"] == owner_alert.RECORD_ONLY_TOAST and toasts == [] and owner_alert.RECORD_ONLY_TOAST in said
        owner_alert.push("owner-stop", "x", key="k2", orch_dir=tmp_path)    # a George-only stop is still toasted
        assert len(toasts) == 1


class TestCS2RefusedResume:
    def test_CS2_a_bare_resume_refused_at_the_cap_pushes_one_alert_and_resets_nothing(self, daemon, capsys):
        d = held(daemon)
        daemon.issue("resume")
        d._poll_control()
        assert "still reached" in d.control_result and (d.status, d.consecutive_count) == ("paused", 100)
        [r] = records(daemon.orch, "gemma-step")
        assert "start:queue-non-empty" in r["text"] and "100" in r["text"] and RESET in r["text"]
        assert "not George's" in r["text"] and daemon.toasts == []
        assert "🔔 gemma-step alert (the consecutive cap)" in capsys.readouterr().out
        daemon.issue("resume")                       # the same pause refused again: still one alert
        d._poll_control()
        assert len(records(daemon.orch, "gemma-step")) == 1 and d.consecutive_count == 100

    def test_CS3_off_pushes_nothing_and_the_refusal_stands(self, daemon, monkeypatch):
        monkeypatch.setenv("ORCH_CAP_ALERT", "OFF")
        d = held(daemon)
        daemon.issue("resume")
        d._poll_control()
        assert "still reached" in d.control_result and records(daemon.orch) == []

    def test_CS4_the_reset_resume_lifts_it_and_pushes_nothing(self, daemon):
        d = held(daemon)
        daemon.issue("resume", reset_consecutive=True)
        d._poll_control()
        assert (d.status, d.consecutive_count) == ("running", 0) and records(daemon.orch) == []

    def test_CS4b_below_the_cap_a_bare_resume_lifts_it_and_pushes_nothing(self, daemon):
        d = held(daemon, count=99)
        daemon.issue("resume")
        d._poll_control()
        assert d.status == "running" and records(daemon.orch) == []


class TestCS5Start:
    def test_CS5_a_start_that_pauses_at_the_cap_says_so_and_pushes_one_alert(self, daemon, monkeypatch, capsys):
        daemon.brief("00000a-x")
        daemon.d.consecutive_count = 100
        daemon.stop_after(1)
        daemon.d.run_loop()
        assert daemon.fired == [] and daemon.state()["paused_reason"] == "start:queue-non-empty"
        out = capsys.readouterr().out
        assert "consecutive count 100 carried from" in out and "a bare resume will be refused" in out and RESET in out
        [r] = records(daemon.orch, "gemma-step")
        assert "the start read count 100" in r["text"] and daemon.state()["consecutive_count"] == 100
        daemon.issue("resume")                       # the refusal that follows is the same stall: no second alert
        daemon.d._poll_control()
        assert len(records(daemon.orch, "gemma-step")) == 1

    def test_CS6_a_start_below_the_cap_says_nothing(self, daemon, capsys):
        daemon.brief("00000a-x")
        daemon.d.consecutive_count = 7
        daemon.stop_after(1)
        daemon.d.run_loop()
        assert "carried from" not in capsys.readouterr().out and records(daemon.orch) == []

    def test_CS6b_an_empty_queue_start_at_the_cap_warns_then_its_cap_pause_alerts_once(self, daemon, capsys):
        daemon.d.consecutive_count = 100
        daemon.stop_after(1)
        daemon.d.run_loop()                          # queue empty: running at start, then the loop's cap pause
        assert "the loop pauses max-consecutive:100 at once" in capsys.readouterr().out
        assert daemon.state()["paused_reason"] == "max-consecutive:100"
        [r] = records(daemon.orch, "gemma-step")
        assert "the daemon paused at the cap" in r["text"] and daemon.state()["consecutive_count"] == 100


class TestCS7MaxConsecutivePause:
    def test_CS7_the_cap_pause_notice_pushes_a_gemma_step_not_an_owner_stop(self, daemon, capsys):
        d = daemon.d
        d.is_daemon = True
        d.consecutive_count = 100
        d._mark_paused("max-consecutive:100")
        d._send_pause_notice()
        [r] = records(daemon.orch)
        assert r["kind"] == "gemma-step" and "max-consecutive:100" in r["text"] and RESET in r["text"]
        assert "the daemon paused at the cap" in r["text"] and daemon.toasts == []


class TestCS8Status:
    def test_CS8_the_segment(self):
        st = {"daemon_status": "paused", "paused_reason": "start:queue-non-empty", "consecutive_count": 100,
              "config": {"max_consecutive": 100}}
        seg = queue_daemon.cap_stall_line(st)
        assert seg.startswith("⚠ consecutive 100/100: a bare resume is refused — Gemma: ") and seg.endswith(RESET)
        for change in ({"paused_reason": "max-consecutive:100"}, {"daemon_status": "running"},
                       {"consecutive_count": 99}, {"config": {}}):
            assert queue_daemon.cap_stall_line({**st, **change}) == "", change

    def test_CS9_status_line_1_and_json_carry_it(self, daemon, capsys):
        held(daemon)
        capsys.readouterr()
        assert queue_daemon.main(["status"]) == 0
        lines = capsys.readouterr().out.splitlines()
        assert "| ⚠ consecutive 100/100: a bare resume is refused" in lines[0], lines[0]
        assert json.loads("\n".join(lines[1:]))["cap_stall"].startswith("⚠ consecutive 100/100")
