"""[OWNER-STOP-ALERT-1] Kanban 1504 (backlog 1492) — retro 12-04→12-11 §6 (a), E-3 as code, #6 (r), L-769; RA-3.

Every George-only pause reaches George at once, on its own: one record in state/owner-alerts/ (Gemma's tick reads it)
and one desktop toast per event, never batched.
  OA-1  push: one record + one toast; the same key again is not pushed twice; two events are two alerts (alone)
  OA-2  OWNER_ALERT=off ⇒ nothing; OWNER_ALERT_TOAST=off ⇒ the record only; a toast failure leaves the record
  OA-3  the toast: powershell.exe -EncodedCommand (the text never meets a shell; ' doubled); under pytest none is shown
  OA-4  pending / ack: exit 1 while one waits; ack moves it to acked/
  OA-5  the daemon: a two-product-reds / SAFETY / executor-auth pause ⇒ one owner-stop alert at the notice; an
        operator pause ⇒ none
  OA-6  a refused `resume` of a George-only pause ⇒ one refused-resume alert (once per pause)
  OA-7  the executor-auth watch's first failure ⇒ one executor-auth alert
  OA-8  the re-fire cap's refusal (prefire) ⇒ one refire-cap alert per brief
Every path is under tmp_path (queue_daemon.ORCH_DIR patched, as tests/test_control_scope.py does); no real toast.
"""
import base64
import json
import sys
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import executor_auth  # noqa: E402
import owner_alert  # noqa: E402
import prefire  # noqa: E402
import queue_daemon  # noqa: E402
from tests.test_control_scope import Daemon  # noqa: E402


def records(d: Path, kind=None):
    out = [json.loads(p.read_text()) for p in sorted((d / "state" / "owner-alerts").glob("*.json"))]
    return [r for r in out if kind is None or r["kind"] == kind]


@pytest.fixture
def toasts(monkeypatch):
    shown = []
    monkeypatch.setattr(owner_alert, "show_toast", lambda title, body: shown.append((title, body)) or "desktop toast shown")
    monkeypatch.delenv("OWNER_ALERT", raising=False)
    monkeypatch.delenv("OWNER_ALERT_TOAST", raising=False)
    monkeypatch.delenv("OWNER_ALERT_DIR", raising=False)
    return shown


class TestOA1Push:
    def test_one_event_is_one_record_and_one_toast(self, tmp_path, toasts):
        said = owner_alert.push("owner-stop", "Queue PAUSED — two-product-reds:a.md,b.md", key="k1", orch_dir=tmp_path)
        assert "desktop toast shown" in said
        [r] = records(tmp_path)
        assert r["kind"] == "owner-stop" and r["state"] == "pending" and r["toast"] == "desktop toast shown"
        assert r["title"] == "Spectricom: a stop only you can lift" and "two-product-reds" in r["text"]
        assert toasts == [(r["title"], r["text"])]

    def test_the_same_key_is_pushed_once(self, tmp_path, toasts):
        owner_alert.push("owner-stop", "x", key="k1", orch_dir=tmp_path)
        said = owner_alert.push("owner-stop", "x again", key="k1", orch_dir=tmp_path)
        assert said.startswith("owner alert already pushed") and len(records(tmp_path)) == 1 and len(toasts) == 1

    def test_two_events_are_two_alerts_never_batched(self, tmp_path, toasts):
        now = datetime(2026, 12, 11, 12, 0, 0)
        owner_alert.push("owner-stop", "first", key="a", orch_dir=tmp_path, now=now)
        owner_alert.push("refused-resume", "second", key="b", orch_dir=tmp_path, now=now)
        assert [r["text"] for r in records(tmp_path)] == ["first", "second"] and len(toasts) == 2


class TestOA2Switches:
    def test_off_records_and_shows_nothing(self, tmp_path, toasts, monkeypatch):
        monkeypatch.setenv("OWNER_ALERT", "OFF")
        assert owner_alert.push("owner-stop", "x", orch_dir=tmp_path).startswith("owner alert off")
        assert not (tmp_path / "state").exists() and toasts == []

    def test_toast_off_keeps_the_record(self, tmp_path, monkeypatch):
        monkeypatch.setenv("OWNER_ALERT_TOAST", "off")
        owner_alert.push("owner-stop", "x", orch_dir=tmp_path)
        [r] = records(tmp_path)
        assert r["toast"].startswith("toast off (OWNER_ALERT_TOAST=off)")

    def test_a_failed_toast_leaves_the_record(self, tmp_path):
        owner_alert.push("owner-stop", "x", orch_dir=tmp_path, toast=lambda t, b: 1 / 0)
        [r] = records(tmp_path)
        assert r["state"] == "pending"


class TestOA3Toast:
    def test_the_toast_is_an_encoded_command_with_the_text_quoted(self, monkeypatch):
        monkeypatch.delenv("OWNER_ALERT_TOAST", raising=False)
        seen = []

        def runner(argv, **kw):
            seen.append((argv, kw))
            return SimpleNamespace(returncode=0, stdout="", stderr="")
        assert owner_alert.show_toast("T", "it's red; $(rm -rf /)", runner=runner) == "desktop toast shown"
        [(argv, kw)] = seen
        assert argv[0].endswith("powershell.exe") and argv[1:4] == ["-NoProfile", "-NonInteractive", "-EncodedCommand"]
        script = base64.b64decode(argv[4]).decode("utf-16-le")
        assert "'it''s red; $(rm -rf /)'" in script and "ToastText02" in script
        assert kw["timeout"] == owner_alert.TOAST_TIMEOUT_S and "shell" not in kw

    def test_a_failing_toast_says_so(self, monkeypatch):
        monkeypatch.delenv("OWNER_ALERT_TOAST", raising=False)
        bad = owner_alert.show_toast("T", "b", runner=lambda a, **k: SimpleNamespace(returncode=1, stdout="", stderr="no"))
        assert bad.startswith("toast failed (rc 1: no)")
        assert owner_alert.show_toast("T", "b", runner=lambda a, **k: (_ for _ in ()).throw(OSError("interop"))
                                      ).startswith("toast failed (OSError: interop)")

    def test_no_real_toast_under_pytest(self, monkeypatch):
        monkeypatch.delenv("OWNER_ALERT_TOAST", raising=False)
        assert owner_alert.show_toast("T", "b") == "toast not shown (under pytest) — the record stands"


class TestOA4PendingAck:
    def test_pending_exits_1_until_acked(self, tmp_path, toasts, capsys):
        owner_alert.push("owner-stop", "x", key="k", orch_dir=tmp_path)
        assert owner_alert.main(["pending"], orch_dir=tmp_path) == 1
        assert "1 owner alert(s) pending" in capsys.readouterr().out
        assert owner_alert.main(["ack", "--all", "--by", "Gemma"], orch_dir=tmp_path) == 0
        assert owner_alert.main(["pending", "--json"], orch_dir=tmp_path) == 0
        [acked] = [json.loads(p.read_text()) for p in (tmp_path / "state" / "owner-alerts" / "acked").glob("*.json")]
        assert acked["state"] == "acked" and acked["acked_by"] == "Gemma"
        assert owner_alert.push("owner-stop", "x", key="k", orch_dir=tmp_path).startswith("owner alert already pushed")

    def test_usage(self, tmp_path):
        assert owner_alert.main(["ack", "--by", "G"], orch_dir=tmp_path) == 2
        assert owner_alert.main([], orch_dir=tmp_path) == 2


@pytest.fixture
def daemon(tmp_path, monkeypatch, toasts):
    w = Daemon(tmp_path, monkeypatch)
    w.toasts = toasts
    return w


class TestOA5DaemonPause:
    @pytest.mark.parametrize("reason", ["two-product-reds:701-a.md,702-b.md", "safety-red:0000000729-s.md",
                                        "executor-auth:0000pr-x.md — Toni's login has expired",
                                        "stop-on-failure:0000000sf2-item9.md"])
    def test_a_george_only_pause_is_pushed_at_the_notice(self, daemon, reason, capsys):
        d = daemon.d
        d.is_daemon = True
        d._mark_paused(reason)
        d._send_pause_notice()
        [r] = records(daemon.orch, "owner-stop")
        assert reason in r["text"] and "owner-resume --by George" in r["text"] and "a stop only you lift" in r["text"]
        assert "🚨 owner alert (a stop only George lifts)" in capsys.readouterr().out
        d._send_pause_notice()                               # nothing pending: no second alert
        assert len(records(daemon.orch, "owner-stop")) == 1 and len(daemon.toasts) == 1

    @pytest.mark.parametrize("reason", ["operator", "start:queue-non-empty", "stop-on-failure:791-a.md",
                                        "recheck-red:701-a-recheck.md"])
    def test_a_pause_anyone_lifts_is_not(self, daemon, reason):
        d = daemon.d
        d.is_daemon = True
        d._mark_paused(reason)
        d._send_pause_notice()
        assert records(daemon.orch) == [] and daemon.toasts == []


class TestOA6RefusedResume:
    def test_a_refused_resume_is_pushed_once_per_pause(self, daemon):
        d = daemon.d
        d.is_daemon = True
        d.status, d.paused_reason = "paused", "two-product-reds:701-a.md,702-b.md"
        d.paused_at = (datetime.now() - timedelta(seconds=60)).isoformat()
        d._save_state()
        code, msg = daemon.issue("resume")
        assert code == 3 and "nothing written" in msg
        daemon.issue("resume", reason="two-product-reds:701-a.md,702-b.md")
        [r] = records(daemon.orch, "refused-resume")
        assert "two-product-reds:701-a.md,702-b.md" in r["text"] and "owner-resume --by George" in r["text"]

    def test_a_liftable_pause_pushes_nothing(self, daemon):
        d = daemon.d
        d.is_daemon = True
        d.status, d.paused_reason, d.paused_at = "paused", "operator", datetime.now().isoformat()
        d._save_state()
        daemon.issue("resume")
        assert records(daemon.orch) == []


class TestOA7AuthWatch:
    def test_the_first_failure_is_pushed(self, daemon, monkeypatch):
        monkeypatch.setattr(queue_daemon, "notify_slack", lambda text: "Slack not configured — not sent")
        probe = lambda: executor_auth.AuthProbe(False, "auth", "Toni's login has expired", None)   # noqa: E731
        what, _ = queue_daemon.auth_watch_tick(probe=probe, now=datetime(2026, 12, 9, 22, 35))
        assert what == "alerted"
        [r] = records(daemon.orch, "executor-auth")
        assert "login FAILED" in r["text"]
        queue_daemon.auth_watch_tick(probe=probe, now=datetime(2026, 12, 9, 22, 40))   # standing: no second push
        assert len(records(daemon.orch)) == 1


class TestOA8RefireCap:
    def test_the_cap_refusal_is_pushed_once_per_brief(self, tmp_path, toasts, monkeypatch):
        monkeypatch.setattr(prefire, "QUEUE_DIR", tmp_path / "queue")
        monkeypatch.setattr(prefire, "refire_off", lambda: False)
        monkeypatch.setattr(prefire, "failed_attempts",
                            lambda p: {"1700": ["attempt %d" % i for i in range(prefire.REFIRE_CAP)]})
        brief = tmp_path / "1700c-x.md"
        assert prefire.refire_problems(brief)[0].startswith("REFIRE ❌")
        assert prefire.refire_problems(brief)[0].startswith("REFIRE ❌")
        [r] = records(tmp_path, "refire-cap")
        assert r["text"].startswith("1700c-x.md: REFIRE ❌ Kanban row(s) 1700")
