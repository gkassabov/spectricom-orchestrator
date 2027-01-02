"""[EXECUTOR-AUTH-WATCH-1] retro S7-CORE-78 fix 1, George 2026-12-10 15:55 ET "G1-5 Aligned" (G-1).

12-09: Toni's login expired at 22:32 ET while a route ran; nothing said so until the next fire paused the queue at
23:10:39, and the 12-10 02:30 nightly was skipped ("daemon paused"). Now:
  W-1  executor_auth.status_probe: `claude auth status --json` only — never a live `claude -p` call; kinds as probe()
  W-2  auth_watch_tick: the FIRST failure writes state/executor-auth-alert.json, prints one loud line and pushes once
       (notify_slack); the same failure again is "standing" (no second push); a pass clears it; a new kind re-alerts
  W-3  `status` shows a standing alert on line 1 and as executor_auth_alert in --json (None when none)
  W-4  start_auth_watch: readings on a thread beside the loop; EXECUTOR_AUTH_WATCH=off / EXECUTOR_AUTH_PROBE=off ⇒
       none; main() ends it with the loop (a main() whose loop ends at once reads nothing)
  W-5  the nightly full gate runs while paused executor-auth:<brief> (it needs no executor); every other pause still
       defers it; ORCH_NIGHTLY_ON_AUTH_PAUSE=off ⇒ as before
No test runs the real `claude`: executor_auth's subprocess and shutil are replaced, or the probe is passed in.
ORCH_DIR, the queue and the state are tmp_path; the real state/ is never read or written.
"""
import json
import subprocess
import sys
import threading
import types
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import executor_auth  # noqa: E402
import queue_daemon  # noqa: E402

pytestmark = pytest.mark.executor_auth

NOW = datetime(2026, 12, 10, 3, 40, 0, tzinfo=timezone.utc)
OK = executor_auth.AuthProbe(True, "ok", "logged in", None)
EXPIRED = executor_auth.AuthProbe(False, "auth", "the executor's login expired at 2026-12-10T03:32:11Z", None)
NO_CLI = executor_auth.AuthProbe(False, "environment", "the executor's login could not be checked: no CLI", None)


def status_json(logged_in=True, expires=NOW + timedelta(days=29)) -> str:
    return json.dumps({"loggedIn": logged_in, "authMethod": "claude.ai",
                       "loginExpiresAt": expires.strftime("%Y-%m-%dT%H:%M:%S.000Z") if expires else None,
                       "email": "x@example.test", "orgId": "org-test", "subscriptionType": "max"})


class FakeCLI:
    def __init__(self, status=(0, None, ""), which="/fake/bin/claude"):
        self.status = (status[0], status_json() if status[1] is None else status[1], status[2])
        self.which_result, self.calls = which, []

    def _run(self, argv, **kw):
        self.calls.append(list(argv))
        rc, out, err = self.status
        return subprocess.CompletedProcess(argv, rc, out, err)

    def install(self, monkeypatch):
        monkeypatch.setattr(executor_auth, "subprocess", types.SimpleNamespace(
            run=self._run, TimeoutExpired=subprocess.TimeoutExpired))
        monkeypatch.setattr(executor_auth, "shutil", types.SimpleNamespace(which=lambda n, path=None: self.which_result))
        return self


# ═══ W-1 · status_probe ═══
class TestW1StatusProbe:
    def test_logged_in_is_ok_and_makes_no_live_call(self, monkeypatch):
        cli = FakeCLI().install(monkeypatch)
        v = executor_auth.status_probe(env={"PATH": "/x"}, now=NOW)
        assert v.ok and v.kind == "ok", v
        assert cli.calls == [["/fake/bin/claude", "auth", "status", "--json"]], "status only — never `claude -p`"
        assert "x@example.test" not in v.detail and "org-test" not in v.detail

    def test_an_expired_login_is_auth(self, monkeypatch):
        FakeCLI(status=(0, status_json(expires=NOW - timedelta(minutes=8)), "")).install(monkeypatch)
        v = executor_auth.status_probe(env={"PATH": "/x"}, now=NOW)
        assert (v.ok, v.kind) == (False, "auth") and "2026-12-10T03:32:00Z" in v.detail, v

    def test_not_logged_in_is_auth(self, monkeypatch):
        FakeCLI(status=(0, status_json(logged_in=False), "")).install(monkeypatch)
        assert executor_auth.status_probe(env={"PATH": "/x"}, now=NOW).kind == "auth"

    def test_no_cli_or_no_verdict_is_environment(self, monkeypatch):
        FakeCLI(which=None).install(monkeypatch)
        assert executor_auth.status_probe(env={"PATH": "/x"}, now=NOW).kind == "environment"
        FakeCLI(status=(0, "not json", "")).install(monkeypatch)
        assert executor_auth.status_probe(env={"PATH": "/x"}, now=NOW).kind == "environment"


@pytest.fixture
def orch(tmp_path, monkeypatch):
    orch = tmp_path / "orch"
    (orch / "state").mkdir(parents=True)
    queue = orch / "queue"
    cfg = tmp_path / "repos.yaml"
    cfg.write_text(yaml.safe_dump({"repos": {}}))
    for name, val in (("ORCH_DIR", orch), ("QUEUE_DIR", queue), ("QUEUE_DONE", queue / "done"),
                      ("QUEUE_FAILED", queue / "failed"), ("QUEUE_STATE", tmp_path / "queue-state.json"),
                      ("REPOS_CONFIG", cfg), ("LOG_DIR", tmp_path / "logs")):
        monkeypatch.setattr(queue_daemon, name, val)
    monkeypatch.setenv("EXECUTOR_AUTH_WATCH_CONFIRM_S", "0")   # [AUTH-WATCH-CONFIRM-1] these readings as before: no re-read
    pushed = []
    monkeypatch.setattr(queue_daemon, "notify_slack", lambda text: pushed.append(text) or "Slack not configured — not sent")
    return types.SimpleNamespace(dir=orch, pushed=pushed, alert=orch / "state" / "executor-auth-alert.json")


# ═══ W-2 · the first failure is alerted at once, once ═══
class TestW2Tick:
    def test_the_first_failure_writes_the_alert_pushes_and_says_it_loudly(self, orch, capsys):
        what, alert = queue_daemon.auth_watch_tick(probe=lambda: EXPIRED, now=datetime(2026, 12, 9, 22, 35))
        assert what == "alerted"
        on_disk = json.loads(orch.alert.read_text())
        assert on_disk["kind"] == "auth" and on_disk["first_at"] == "2026-12-09T22:35:00"
        assert on_disk["detail"] == EXPIRED.detail and on_disk["fix"] == executor_auth.AUTH_FIX
        assert on_disk["notify"] == "Slack not configured — not sent"
        assert len(orch.pushed) == 1 and EXPIRED.detail in orch.pushed[0] and executor_auth.AUTH_FIX in orch.pushed[0]
        out = capsys.readouterr().out
        assert "🚨🚨 EXECUTOR-AUTH ALERT — first failure 2026-12-09T22:35:00" in out
        assert f"📣 executor-auth alert {orch.alert}" in out

    def test_the_same_failure_again_is_standing_and_not_pushed_twice(self, orch):
        queue_daemon.auth_watch_tick(probe=lambda: EXPIRED, now=datetime(2026, 12, 9, 22, 35))
        what, alert = queue_daemon.auth_watch_tick(probe=lambda: EXPIRED, now=datetime(2026, 12, 9, 22, 40))
        assert what == "standing" and len(orch.pushed) == 1
        on_disk = json.loads(orch.alert.read_text())
        assert (on_disk["first_at"], on_disk["last_seen"]) == ("2026-12-09T22:35:00", "2026-12-09T22:40:00")

    def test_a_pass_clears_it(self, orch, capsys):
        queue_daemon.auth_watch_tick(probe=lambda: EXPIRED)
        assert queue_daemon.auth_watch_tick(probe=lambda: OK) == ("cleared", None)
        assert not orch.alert.exists()
        assert "executor-auth watch: CLEARED" in capsys.readouterr().out
        assert queue_daemon.auth_watch_tick(probe=lambda: OK) == ("ok", None)

    def test_a_new_kind_is_a_new_alert(self, orch):
        queue_daemon.auth_watch_tick(probe=lambda: NO_CLI)
        what, alert = queue_daemon.auth_watch_tick(probe=lambda: EXPIRED)
        assert what == "alerted" and alert["kind"] == "auth" and len(orch.pushed) == 2
        assert json.loads(orch.alert.read_text())["fix"] == executor_auth.AUTH_FIX

    def test_a_probe_that_raises_is_an_environment_alert_never_an_exception(self, orch):
        def boom():
            raise RuntimeError("no fork")
        what, alert = queue_daemon.auth_watch_tick(probe=boom)
        assert what == "alerted" and alert["kind"] == "environment" and "no fork" in alert["detail"]


# ═══ W-3 · `status` shows it ═══
class TestW3Status:
    def test_status_line_and_json_carry_a_standing_alert(self, orch, capsys):
        queue_daemon.auth_watch_tick(probe=lambda: EXPIRED, now=datetime(2026, 12, 9, 22, 35))
        capsys.readouterr()
        assert queue_daemon.main(["status"]) == 0
        line1 = capsys.readouterr().out.splitlines()[0]
        assert "🚨 EXECUTOR-AUTH ALERT since 2026-12-09T22:35:00: " + EXPIRED.detail in line1, line1
        assert queue_daemon.main(["status", "--json"]) == 0
        assert json.loads(capsys.readouterr().out)["executor_auth_alert"]["first_at"] == "2026-12-09T22:35:00"

    def test_no_alert_is_none_and_line_1_says_nothing(self, orch, capsys):
        assert queue_daemon.main(["status"]) == 0
        assert "EXECUTOR-AUTH ALERT" not in capsys.readouterr().out
        assert queue_daemon.main(["status", "--json"]) == 0
        assert json.loads(capsys.readouterr().out)["executor_auth_alert"] is None


# ═══ W-4 · the watch thread ═══
class TestW4Thread:
    def test_it_reads_beside_the_loop_and_stops_when_told(self, orch):
        d = types.SimpleNamespace(status="running")
        seen, two = [], threading.Event()

        def tick():
            seen.append(1)
            if len(seen) >= 2:
                two.set()
        t = queue_daemon.start_auth_watch(d, every_s=0.01, tick=tick, first_s=0.01)
        assert t is not None and t.daemon and t.name == "executor-auth-watch"
        assert two.wait(5), "two readings within 5 s"
        queue_daemon.stop_auth_watch(d)
        t.join(5)
        assert not t.is_alive()

    @pytest.mark.parametrize("var", ["EXECUTOR_AUTH_WATCH", "EXECUTOR_AUTH_PROBE"])
    def test_off_starts_nothing_and_says_so(self, orch, monkeypatch, capsys, var):
        monkeypatch.setenv(var, "OFF")
        assert queue_daemon.start_auth_watch(types.SimpleNamespace(status="running"), tick=lambda: 1 / 0) is None
        assert "executor-auth watch: OFF" in capsys.readouterr().out

    def test_main_starts_it_and_ends_it_with_the_loop(self, orch, monkeypatch):
        seen, started = [], []
        real = queue_daemon.start_auth_watch
        monkeypatch.setattr(queue_daemon, "start_auth_watch",
                            lambda d: started.append(real(d, tick=lambda: seen.append(1))))
        monkeypatch.setattr(queue_daemon.QueueDaemon, "run_loop", lambda self: None)
        assert queue_daemon.main([]) == 0
        t = started[0]
        t.join(5)
        assert not t.is_alive() and seen == [], "the loop ended before the first reading: nothing read"

    def test_the_interval_reads_the_environment(self):
        assert queue_daemon.auth_watch_every({}) == 300
        assert queue_daemon.auth_watch_every({"EXECUTOR_AUTH_WATCH_S": "120"}) == 120
        assert queue_daemon.auth_watch_every({"EXECUTOR_AUTH_WATCH_S": "5"}) == 300, "under 30 s is not taken"


# ═══ W-5 · the nightly runs through an executor-auth pause ═══
class Night:
    def __init__(self, tmp_path, monkeypatch):
        orch = tmp_path / "orch2"
        (orch / "state").mkdir(parents=True)
        cfg = tmp_path / "repos2.yaml"
        cfg.write_text(yaml.safe_dump({"repos": {"cmp": {"project_dir": str(tmp_path), "full_gate_nightly": "02:30"}}}))
        for name, val in (("ORCH_DIR", orch), ("QUEUE_DIR", orch / "queue"), ("QUEUE_STATE", tmp_path / "qs.json"),
                          ("REPOS_CONFIG", cfg), ("LOG_DIR", tmp_path / "logs2")):
            monkeypatch.setattr(queue_daemon, name, val)
        self.now = datetime(2026, 12, 10, 2, 30)
        monkeypatch.setattr(queue_daemon, "FULL_GATE_CLOCK", lambda: self.now)
        monkeypatch.setattr(queue_daemon.admission, "admit", lambda repo, batch=None, **kw: (True, "admitted"))
        self.events = []
        self.d = queue_daemon.QueueDaemon()
        self.d.is_daemon = True
        self.d._run_full_gate = lambda repo, hhmm: self.events.append(repo) or 0

    def paused(self, reason):
        self.d.status, self.d.paused_reason = "paused", reason
        return self.d._full_gate_step()


@pytest.fixture
def night(tmp_path, monkeypatch):
    monkeypatch.delenv("ORCH_NIGHTLY_ON_AUTH_PAUSE", raising=False)
    return Night(tmp_path, monkeypatch)


AUTH_PAUSE = ("executor-auth:0000d3-ten1-safety-sweeps-practice-1d3.md — Toni's login has expired or been refused; "
              "only George can fix it: run claude, then /login, then resume")


class TestW5Nightly:
    def test_paused_on_executor_auth_the_nightly_runs_and_says_why(self, night, capsys):
        assert night.paused(AUTH_PAUSE) is True and night.events == ["cmp"]
        out = capsys.readouterr().out
        assert "full-gate cmp: running through the pause (executor-auth:" in out and "needs no executor" in out
        assert night.d.status == "paused" and night.d.paused_reason == AUTH_PAUSE, "the pause itself stands"

    @pytest.mark.parametrize("reason", ["operator", "executor-check:x.md — BLOCKED(environment)",
                                        "two-product-reds:x.md,y.md", "safety-red:demotion-self-merge:cmp:main"])
    def test_every_other_pause_still_defers_it(self, night, reason):
        assert night.paused(reason) is False and night.events == []

    def test_the_kill_switch_defers_it_as_before(self, night, monkeypatch, capsys):
        monkeypatch.setenv("ORCH_NIGHTLY_ON_AUTH_PAUSE", "off")
        assert night.paused(AUTH_PAUSE) is False and night.events == []
        assert "not run now — daemon paused (executor-auth:" in capsys.readouterr().out
