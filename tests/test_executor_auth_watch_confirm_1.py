"""[AUTH-WATCH-CONFIRM-1] [AUTH-ALERT-WORDING-1] [AUTH-WATCH-TRANSIENT-COUNT-1] — S7-CORE-83 Lane B, Kanban rows of
briefs/00000exa1-orch-executor-auth-watch-bundle-1.md.

On 2026-12-12 18:06, 12-13 18:27 and 12-13 21:00 one `claude auth status` reading did not answer in 30 s; the watch
pushed "login FAILED" at once and the next reading CLEARED it. Now:
  WC  a reading with no verdict (kind "environment") is read once more, confirm_s later, before any alert; still no
      verdict ⇒ alerted as before; a pass ⇒ not alerted, one line; kind "auth" ⇒ alerted at the first reading, no
      re-read; a standing alert of the same kind ⇒ "standing", no re-read; EXECUTOR_AUTH_WATCH_CONFIRM_S=0 ⇒ no re-read
  AW  the push reads "login FAILED" only for kind "auth"; a check with no verdict reads "login could NOT BE CHECKED"
  TC  each reading the re-read answered is kept in state/executor-auth-transient.json (24 h); the 3rd inside 24 h is
      alerted and pushed once per 24 h; older ones drop; a junk file reads as empty
No test runs the real `claude` (the probe is passed in) or really sleeps (sleep is passed in). ORCH_DIR is tmp_path.
"""
import json
import sys
import types
from datetime import datetime, timedelta
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import executor_auth  # noqa: E402
import queue_daemon  # noqa: E402

pytestmark = pytest.mark.executor_auth

T0 = datetime(2026, 12, 13, 18, 27, 6)
OK = executor_auth.AuthProbe(True, "ok", "logged in", None)
EXPIRED = executor_auth.AuthProbe(False, "auth", "the executor's login expired at 2026-12-13T23:32:11Z", None)
HUNG = executor_auth.AuthProbe(False, "environment", "`claude auth status` did not answer in 30 s", None)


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
    monkeypatch.delenv("EXECUTOR_AUTH_WATCH_CONFIRM_S", raising=False)
    slack, pushed = [], []
    monkeypatch.setattr(queue_daemon, "notify_slack", lambda text: slack.append(text) or "Slack not configured — not sent")
    monkeypatch.setattr(queue_daemon, "owner_push", lambda kind, text, key=None: pushed.append((kind, text, key)) or "ok")
    return types.SimpleNamespace(dir=orch, pushed=pushed, slack=slack, alert=orch / "state" / "executor-auth-alert.json",
                                 transient=orch / "state" / "executor-auth-transient.json")


def seq(*answers):
    """A probe that answers each reading in turn; .n counts readings."""
    it = iter(answers)

    def _p():
        _p.n += 1
        a = next(it)
        if isinstance(a, BaseException):
            raise a
        return a
    _p.n = 0
    return _p


class Sleeps(list):
    def __call__(self, s):
        self.append(s)


# ═══ WC · AUTH-WATCH-CONFIRM-1 ═══
class TestWCConfirm:
    def test_wc1_no_verdict_then_a_pass_is_not_alerted_and_says_so(self, orch, capsys):
        p, sl = seq(HUNG, OK), Sleeps()
        assert queue_daemon.auth_watch_tick(probe=p, now=T0, sleep=sl) == ("ok", None)
        assert p.n == 2 and sl == [120]
        assert not orch.alert.exists() and orch.pushed == [] and orch.slack == []
        [line] = [l for l in capsys.readouterr().out.splitlines() if "executor-auth watch" in l]
        assert line == ("[QUEUE] 🛡 executor-auth watch: no verdict at 2026-12-13T18:27:06 (`claude auth status` did "
                        "not answer in 30 s); the re-read 120 s later answered — logged in; not alerted "
                        "(1 such reading(s) in 24 h)")

    def test_wc2_no_verdict_twice_is_alerted_as_before(self, orch):
        p, sl = seq(HUNG, HUNG), Sleeps()
        what, alert = queue_daemon.auth_watch_tick(probe=p, now=T0, sleep=sl)
        assert what == "alerted" and alert["kind"] == "environment" and alert["detail"] == HUNG.detail
        assert p.n == 2 and sl == [120] and len(orch.pushed) == 1 and len(orch.slack) == 1
        assert json.loads(orch.alert.read_text())["first_at"] == "2026-12-13T18:27:06"
        assert not orch.transient.exists()

    def test_wc3_a_refused_login_is_alerted_at_the_first_reading(self, orch):
        p, sl = seq(EXPIRED), Sleeps()
        what, alert = queue_daemon.auth_watch_tick(probe=p, now=T0, sleep=sl)
        assert what == "alerted" and alert["kind"] == "auth" and p.n == 1 and sl == [] and len(orch.pushed) == 1

    def test_wc4_a_probe_that_raises_twice_is_an_environment_alert(self, orch):
        p, sl = seq(RuntimeError("no fork"), RuntimeError("no fork")), Sleeps()
        what, alert = queue_daemon.auth_watch_tick(probe=p, now=T0, sleep=sl)
        assert what == "alerted" and alert["kind"] == "environment" and "no fork" in alert["detail"] and p.n == 2

    def test_wc5_a_standing_alert_of_the_same_kind_is_not_re_read(self, orch):
        queue_daemon.auth_watch_tick(probe=seq(HUNG, HUNG), now=T0, sleep=Sleeps())
        p, sl = seq(HUNG), Sleeps()
        what, _ = queue_daemon.auth_watch_tick(probe=p, now=T0 + timedelta(minutes=5), sleep=sl)
        assert what == "standing" and p.n == 1 and sl == [] and len(orch.pushed) == 1

    def test_wc6_a_pass_on_the_re_read_clears_a_standing_auth_alert(self, orch):
        queue_daemon.auth_watch_tick(probe=seq(EXPIRED), now=T0, sleep=Sleeps())
        assert queue_daemon.auth_watch_tick(probe=seq(HUNG, OK), now=T0 + timedelta(minutes=5),
                                            sleep=Sleeps()) == ("cleared", None)
        assert not orch.alert.exists()

    @pytest.mark.parametrize("env,expect", [("0", None), ("45", 45), (" 45 ", 45), ("junk", 120), ("-5", 120),
                                            ("", 120)])
    def test_wc7_the_wait_reads_the_environment_and_0_means_no_re_read(self, orch, monkeypatch, env, expect):
        monkeypatch.setenv("EXECUTOR_AUTH_WATCH_CONFIRM_S", env)
        p, sl = seq(HUNG, OK), Sleeps()
        what, _ = queue_daemon.auth_watch_tick(probe=p, now=T0, sleep=sl)
        if expect is None:
            assert what == "alerted" and p.n == 1 and sl == []
        else:
            assert what == "ok" and p.n == 2 and sl == [expect]

    def test_wc8_an_explicit_confirm_s_wins(self, orch, monkeypatch):
        monkeypatch.setenv("EXECUTOR_AUTH_WATCH_CONFIRM_S", "45")
        sl = Sleeps()
        queue_daemon.auth_watch_tick(probe=seq(HUNG, OK), now=T0, sleep=sl, confirm_s=7)
        assert sl == [7]

    def test_wc10_no_sleep_given_uses_the_daemons_time_sleep(self, orch, monkeypatch):
        slept = []
        monkeypatch.setattr(queue_daemon, "time", types.SimpleNamespace(sleep=slept.append))
        assert queue_daemon.auth_watch_tick(probe=seq(HUNG, OK), now=T0) == ("ok", None)
        assert slept == [120]

    def test_wc9_the_start_line_names_the_re_read(self, orch, capsys):
        d = types.SimpleNamespace(status="running")
        t = queue_daemon.start_auth_watch(d, every_s=300, tick=lambda: None, first_s=3600)
        try:
            assert "a reading with no verdict after one re-read 120s later" in capsys.readouterr().out
        finally:
            queue_daemon.stop_auth_watch(d)
            t.join(timeout=5)


# ═══ AW · AUTH-ALERT-WORDING-1 ═══
class TestAWWording:
    def test_aw1_auth_reads_login_failed(self):
        a = {"kind": "auth", "first_at": "t", "detail": "d", "fix": executor_auth.AUTH_FIX}
        assert "Spectricom executor login FAILED at t — d." in queue_daemon.auth_alert_text(a)

    @pytest.mark.parametrize("kind", ["environment", None, "weird"])
    def test_aw2_no_verdict_reads_could_not_be_checked_never_failed(self, kind):
        a = {"kind": kind, "first_at": "t", "detail": "d", "fix": executor_auth.ENV_FIX}
        text = queue_daemon.auth_alert_text(a)
        assert "Spectricom executor login could NOT BE CHECKED at t — d." in text and "FAILED" not in text
        assert executor_auth.ENV_FIX in text

    def test_aw3_the_pushed_text_of_a_confirmed_no_verdict(self, orch):
        queue_daemon.auth_watch_tick(probe=seq(HUNG, HUNG), now=T0, sleep=Sleeps())
        [(kind, text, key)] = orch.pushed
        assert kind == "executor-auth" and "could NOT BE CHECKED" in text and "FAILED" not in text
        assert orch.slack == [text]


# ═══ TC · AUTH-WATCH-TRANSIENT-COUNT-1 ═══
class TestTCTransient:
    def tick_ok_after_hung(self, at):
        return queue_daemon.auth_watch_tick(probe=seq(HUNG, OK), now=at, sleep=Sleeps())

    def test_tc1_each_answered_re_read_is_kept(self, orch):
        self.tick_ok_after_hung(T0)
        rec = json.loads(orch.transient.read_text())
        assert rec == {"seen": [{"at": "2026-12-13T18:27:06", "detail": HUNG.detail}], "alerted_at": None}

    def test_tc2_the_third_inside_24h_is_alerted_and_pushed_once(self, orch):
        assert self.tick_ok_after_hung(T0) == ("ok", None)
        assert self.tick_ok_after_hung(T0 + timedelta(hours=2, minutes=33)) == ("ok", None)
        what, alert = self.tick_ok_after_hung(T0 + timedelta(hours=5))
        assert what == "alerted" and alert["kind"] == "environment"
        assert alert["detail"].startswith("`claude auth status` had no verdict 3 times in 24 h (last at "
                                          "2026-12-13T23:27:06: ")
        assert len(orch.pushed) == 1 and "could NOT BE CHECKED" in orch.pushed[0][1]
        assert json.loads(orch.transient.read_text())["alerted_at"] == "2026-12-13T23:27:06"

    def test_tc3_after_the_flap_alert_clears_a_fourth_is_not_pushed_again_inside_24h(self, orch):
        for h in (0, 1, 2):
            self.tick_ok_after_hung(T0 + timedelta(hours=h))
        assert queue_daemon.auth_watch_tick(probe=seq(OK), now=T0 + timedelta(hours=3)) == ("cleared", None)
        assert self.tick_ok_after_hung(T0 + timedelta(hours=4)) == ("ok", None)
        assert len(orch.pushed) == 1

    def test_tc4_readings_older_than_24h_drop(self, orch):
        self.tick_ok_after_hung(T0)
        self.tick_ok_after_hung(T0 + timedelta(hours=1))
        assert self.tick_ok_after_hung(T0 + timedelta(hours=24, minutes=30)) == ("ok", None)
        assert [s["at"] for s in json.loads(orch.transient.read_text())["seen"]] == ["2026-12-13T19:27:06",
                                                                                   "2026-12-14T18:57:06"]
        assert orch.pushed == []

    @pytest.mark.parametrize("junk", ["", "not json", "[1, 2]", '{"seen": "x", "alerted_at": 5}',
                                      '{"seen": [{"at": "bad"}, 3]}'])
    def test_tc5_a_junk_file_reads_as_empty_and_never_raises(self, orch, junk):
        orch.transient.write_text(junk)
        assert self.tick_ok_after_hung(T0) == ("ok", None)
        assert len(json.loads(orch.transient.read_text())["seen"]) == 1

    def test_tc6_a_confirmed_no_verdict_is_not_counted(self, orch):
        queue_daemon.auth_watch_tick(probe=seq(HUNG, HUNG), now=T0, sleep=Sleeps())
        assert not orch.transient.exists()
