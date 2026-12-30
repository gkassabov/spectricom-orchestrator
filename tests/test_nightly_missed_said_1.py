# filename: tests/test_nightly_missed_said_1.py
"""[NIGHTLY-MISSED-SAID-1] S7-CORE-102 Lane WV108 (Kanban 2849; DR-2026-12-30-1; George 2026-12-30 10:47 ET "all recs"): three nights
without a full test were said by nobody, because the daemon had not started again, it had slept. tmp_path only, no gate runs.
  MS-1  a start after the window: the alert leads with the nights missed, the last PASS, its commit and age (1, 3 nights; none on record)
  MS-2  a sleep: two signs of life more than 30 min apart; the missed window is said once for it, with the sleep's times; a gap in the
        loop alone (a build ran) is no sleep, nor is one with ORCH_NIGHTLY_MISSED=off anything to say
  MS-3  the replay of 12-30: awake 10:20:39, the clock steps back at 10:22:02; the test begins at 10:30:39, ten minutes after the wake
  MS-4  a late test waits on two facts only: a step of the clock, or a wake or boot of the machine, in the last ten minutes. A daemon
        only started anew, a test late behind a build, one on its time, an old step: no wait. Ten minutes at most, also when the clock
        never rests; then again the next day. The switch
  MS-5  while it waits no build of its repo is fired, a build of another repo is; then the full test runs before the build
  MS-6  the result file holds when it was due and how late it began; without a time, or an unreadable one, nothing
  MS-7  status line 1: how old each last full test is, beside the line that was there
  MS-8  the daemon hands the time it was due to the gate
"""
import json
import sys
from datetime import datetime, timedelta
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import orchestrator  # noqa: E402
import queue_daemon as qd  # noqa: E402
from test_nightly_missed_1 import HIST, Night  # noqa: E402

RAN = {"ran_day": "2026-12-27", "last": {"at": "2026-12-27T03:37:08", "outcome": "PASS", "sha": "8324989"}}
RESULT = {"repo": "clinical-mp", "sha": "8324989ce052dc68de9b015dacf6b183a6309d0c", "outcome": "PASS",
          "finished_at": "2026-12-27T03:37:08.784214", "history": []}


@pytest.fixture
def night(tmp_path, monkeypatch):
    monkeypatch.delenv("OUTAGE_PUSH", raising=False)
    monkeypatch.setattr(qd, "machine_booted_at", lambda: datetime(2026, 12, 20, 8, 0), raising=False)
    monkeypatch.setattr(qd, "suspended_s", lambda: 0.0, raising=False)
    n = Night(tmp_path, monkeypatch)
    n.d = n.fresh(dict(RAN))
    result(n, RESULT)
    return n


def result(n, d):
    (n.orch / "state" / "full-gate-clinical-mp.json").write_text(json.dumps(d))


def step(n, *at):
    n.now = datetime(2026, 12, 30, *at)
    return n.d._full_gate_step()


def steps(n, *ats):
    (n.orch / "state" / "clock-steps.json").write_text(json.dumps(
        [{"at": datetime(2026, 12, 30, *a).isoformat(timespec="milliseconds"), "back_s": 12.795, "pid": 1} for a in ats]))


# ── MS-1 ────────────────────────────────────────────────────────────────────────────────────────────────────────────
def test_ms1_three_nights_after_a_start(night, capsys):
    step(night, 10, 20)
    [a] = night.alerts()
    assert a["text"].startswith("nightly test missed 3 nights, last PASS 8324989c, 3 d 6 h old. full-gate clinical-mp: MISSED 2026-12-30"), a["text"]
    assert "no daemon was running at the window" in a["text"] and "3 nights" in capsys.readouterr().out


def test_ms1_one_night_and_the_pass_from_the_history(night):
    result(night, {**RESULT, "outcome": "NEW FAILURES", "sha": "f" * 40, "finished_at": "2026-12-29T03:00:00", "history": [
        {"at": "2026-12-27T03:00:00", "sha": "a" * 40, "outcome": "PASS"}, {"at": "2026-12-28T03:00:00", "sha": "b" * 40, "outcome": "PASS"},
        {"at": "2026-12-28T09:00:00", "sha": "c" * 40, "outcome": "BLOCKED"}]})
    night.d = night.fresh({"ran_day": "2026-12-29", "last": {"at": "2026-12-29T03:00:00", "outcome": "NEW FAILURES"}})
    step(night, 9, 0)
    [a] = night.alerts()
    assert a["text"].startswith("nightly test missed 1 night, last PASS bbbbbbbb, 2 d 6 h old. "), a["text"]


def test_ms1_no_pass_on_record(night):
    (night.orch / "state" / "full-gate-clinical-mp.json").unlink()
    step(night, 9, 0)
    assert "last PASS none on record. " in night.alerts()[0]["text"]


# ── MS-2 ────────────────────────────────────────────────────────────────────────────────────────────────────────────
def awake_daemon(n):
    """A daemon that has run since 12-27 and whose heart beat last at 18:59 that day."""
    n.now = datetime(2026, 12, 27, 18, 58)
    n.d.full_gate["clinical-mp"] = dict(RAN)
    assert n.d._full_gate_step() is False and n.alerts() == []
    qd.beat(n.d, datetime(2026, 12, 27, 18, 59))


@pytest.mark.parametrize("beat_first", [True, False])
def test_ms2_a_sleep_is_seen_and_said_once(night, beat_first, capsys):
    awake_daemon(night)
    if beat_first:
        qd.beat(night.d, datetime(2026, 12, 30, 10, 20))
    assert step(night, 10, 20, 5) is False
    qd.beat(night.d, datetime(2026, 12, 30, 10, 20, 40))
    step(night, 10, 21)
    out = capsys.readouterr().out
    assert out.count("MISSED 2026-12-30 02:30") == 1 and "the machine slept through the window (12-27 18:59 to 12-30 10:20)" in out, out
    [a] = night.alerts()
    assert a["text"].startswith("nightly test missed 3 nights, last PASS 8324989c, 3 d 6 h old. "), a["text"]


def test_ms2_a_long_build_is_no_sleep(night, capsys):
    awake_daemon(night)
    for m in range(0, 60 * 14):                       # the heart beats on while the loop is in a build
        qd.beat(night.d, datetime(2026, 12, 27, 19, 0) + timedelta(minutes=m))
    night.now = datetime(2026, 12, 28, 8, 59)
    assert night.d._full_gate_step() is True          # late by a build: it goes at once
    assert "slept" not in capsys.readouterr().out and night.alerts() == []


def test_ms2_the_switch_says_nothing(night, monkeypatch, capsys):
    awake_daemon(night)
    monkeypatch.setenv(qd.NIGHTLY_MISSED_VAR, "off")
    assert step(night, 10, 20) is True and night.alerts() == [] and "MISSED" not in capsys.readouterr().out


# ── MS-3, MS-4, MS-5 ────────────────────────────────────────────────────────────────────────────────────────────────
LATE = "full-gate clinical-mp: due at 02:30, not run now — late — it waits for a clock at rest ("


def test_ms3_the_replay_of_12_30(night, capsys):
    awake_daemon(night)
    assert step(night, 10, 20, 39) is False and night.events == [] and night.d._late_waits == {"clinical-mp"}
    steps(night, (10, 22, 2))
    assert step(night, 10, 23) is False and step(night, 10, 30, 38) is False and night.events == []
    assert step(night, 10, 30, 39) is True and len(night.events) == 1 and night.d._late_waits == set()
    out = capsys.readouterr().out
    assert out.count(LATE) == 1 and "the machine woke at 10:20:39), until 10:30:39 at the latest; no build of clinical-mp goes first" in out, out


def test_ms4_a_daemon_only_started_anew_does_not_wait(night, capsys):
    assert step(night, 9, 10) is True and len(night.events) == 1
    assert "MISSED 2026-12-30 02:30" in (out := capsys.readouterr().out) and "clock at rest" not in out


def test_ms4_late_behind_a_build_it_goes_at_once(night):
    awake_daemon(night)
    for m in range(0, 60 * 14):                       # the heart beats on while the loop is in a build
        qd.beat(night.d, datetime(2026, 12, 27, 19, 0) + timedelta(minutes=m))
    night.now = datetime(2026, 12, 28, 8, 59)
    assert night.d._full_gate_step() is True and night.d._late_waits == set()


@pytest.mark.parametrize("boot, ran_at", [((9, 5), (9, 15)), ((8, 59, 59), (9, 10))])
def test_ms4_after_a_boot_it_waits_ten_minutes_at_most(night, monkeypatch, boot, ran_at):
    monkeypatch.setattr(qd, "machine_booted_at", lambda: datetime(2026, 12, 30, *boot))
    assert step(night, 9, 10) is (ran_at == (9, 10))
    if ran_at == (9, 10):
        return
    assert step(night, 9, 14, 59) is False and step(night, *ran_at) is True


def test_ms4_a_short_sleep_is_a_wake_too(night, monkeypatch, capsys):
    qd.beat(night.d, datetime(2026, 12, 30, 2, 20))
    night.d.full_gate["clinical-mp"] = {**RAN, "ran_day": "2026-12-29"}
    monkeypatch.setattr(qd, "suspended_s", lambda: 840.0)        # suspended for 14 minutes, less than an outage
    assert step(night, 2, 35) is False and step(night, 2, 44, 59) is False and step(night, 2, 45) is True
    assert "the machine is awake again: last sign of life 12-30 02:20, now 12-30 02:35" in capsys.readouterr().out


def test_ms4_a_suspension_no_gap_shows(night, monkeypatch):
    qd.beat(night.d, datetime(2026, 12, 30, 2, 29))
    monkeypatch.setattr(qd, "suspended_s", lambda: 60.0)
    assert step(night, 2, 32) is False and "the machine woke at 02:32:00" in night.d.full_gate["clinical-mp"]["deferred"]


def test_ms4_a_step_alone_holds_it(night):
    steps(night, (9, 5))
    assert step(night, 9, 10) is False and step(night, 9, 14, 59) is False and step(night, 9, 15) is True


def test_ms4_on_its_time_it_waits_for_nothing(night):
    steps(night, (2, 29, 30))
    assert step(night, 2, 25) is False and step(night, 2, 30) is True


def test_ms4_an_old_step_holds_nothing(night):
    steps(night, (2, 40))
    assert step(night, 2, 50) is True


def test_ms4_a_clock_that_never_rests_holds_it_ten_minutes_and_no_longer(night):
    for m in range(0, 10):
        steps(night, (9, m))
        assert step(night, 9, m, 30) is False, m
    steps(night, (9, 10, 25))
    assert step(night, 9, 10, 30) is True and len(night.events) == 1
    night.now = datetime(2026, 12, 31, 2, 40)                    # the next day's test has ten minutes of its own
    (night.orch / "state" / "clock-steps.json").write_text(json.dumps([{"at": "2026-12-31T02:39:00.000", "back_s": 1.0}]))
    assert night.d._full_gate_step() is False


def test_ms4_a_damaged_list_of_steps_holds_nothing(night):
    (night.orch / "state" / "clock-steps.json").write_text('[{"at": "soon", "back_s": 1}]')
    assert step(night, 9, 0) is True


def test_ms4_the_switch(night, monkeypatch):
    monkeypatch.setenv(qd.NIGHTLY_MISSED_VAR, "off")
    steps(night, (9, 5))
    assert step(night, 9, 10) is True


@pytest.mark.parametrize("repo", ["clinical-mp", "orchestrator"])
def test_ms5_no_build_of_its_repo_goes_in_front_while_it_waits(night, monkeypatch, tmp_path, repo):
    """The loop itself: the test is late, the clock has just stepped. Each pause of the loop is a minute of the night's clock."""
    qd.QUEUE_DIR.mkdir(parents=True, exist_ok=True)
    for name in ("QUEUE_DONE", "QUEUE_FAILED"):
        monkeypatch.setattr(qd, name, qd.QUEUE_DIR / name[6:].lower())
    cfg = qd.REPOS_CONFIG.read_text()
    qd.REPOS_CONFIG.write_text(cfg + "  orchestrator: {project_dir: %s}\n" % tmp_path)
    (qd.QUEUE_DIR / "300-x.md").write_text("#!queue repo=%s\n\n# 300\n" % repo)
    steps(night, (9, 5))
    night.now, night.d.start_running, night.d.is_daemon = datetime(2026, 12, 30, 9, 6), True, False

    def route(cmd, batch_name, log_path):
        night.events.append((batch_name, night.now))
        Path(log_path).write_text("route output\n")
        return 0
    monkeypatch.setattr(night.d, "_run_route", route)

    def sleep(s):
        night.now += timedelta(minutes=1)
        if len(night.events) >= 2 or night.now > datetime(2026, 12, 30, 9, 40):
            night.d.status = "stopped"
    monkeypatch.setattr(qd, "time", __import__("types").SimpleNamespace(sleep=sleep))
    night.d.run_loop()
    first = [e[0] for e in night.events]
    assert first == (["clinical-mp", "300-x.md"] if repo == "clinical-mp" else ["300-x.md", "clinical-mp"]), night.events
    assert next(at for what, at in night.events if what == "clinical-mp") == datetime(2026, 12, 30, 9, 15)


def test_ms5_paused_it_is_deferred_as_before(night, capsys):
    night.d.status, night.d.paused_reason = "paused", "operator"
    assert step(night, 9, 0) is False and "not run now — daemon paused (operator)" in capsys.readouterr().out


# ── MS-6 ────────────────────────────────────────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("due, want", [
    ("2026-12-30T02:30:00", {"due_at": "2026-12-30T02:30:00", "began_late_min": 470}), (None, {}), ("", {}), ("soon", {}),
    ("2026-12-30T10:20:39", {"due_at": "2026-12-30T10:20:39", "began_late_min": 0}),
    ("2026-12-30T11:00:00", {"due_at": "2026-12-30T11:00:00", "began_late_min": 0})])
def test_ms6_due_and_how_late(due, want):
    assert orchestrator._full_gate_due(due, datetime(2026, 12, 30, 10, 20, 39, 319064)) == want


def test_ms6_the_state_file_and_the_command_take_it():
    src = Path(orchestrator.__file__).read_text(encoding="utf-8")
    assert "**_full_gate_due(due, started)," in src and 'fgp.add_argument("--due"' in src
    assert '**({"due": a.due} if a.due and a.trigger == "nightly" else {})' in src


# ── MS-7 ────────────────────────────────────────────────────────────────────────────────────────────────────────────
def test_ms7_the_status_line(night, capsys, monkeypatch):
    now = datetime(2026, 12, 30, 11, 26)
    assert qd.last_full_test_line({"clinical-mp": {"at": "2026-12-27T03:37:08"}, "x": {"outcome": None}}, now) == \
        "🌙 last full test: clinical-mp 3 d 7 h ago"
    assert qd.last_full_test_line({"x": {"outcome": None}}, now) == "" == qd.last_full_test_line({}, now)
    assert [qd.age_words(a, now) for a in ("2026-12-30T11:25:00", "2026-12-30T06:14:00", "2026-12-31T00:00:00", None, "x")] == \
        ["1 min", "5 h 12 min", "age unknown", "age unknown", "age unknown"]
    qd.QUEUE_STATE.write_text(json.dumps({"daemon_status": "running", "pid": 1}))
    assert qd.main(["status"]) == 0
    first = capsys.readouterr().out.splitlines()[0]
    assert "(nightly 02:30) | 🌙 last full test: clinical-mp " in first and first.count("full-gate clinical-mp: PASS") == 1, first


# ── MS-8 ────────────────────────────────────────────────────────────────────────────────────────────────────────────
def test_ms8_the_gate_is_told_when_it_was_due(night, monkeypatch, tmp_path):
    (night.orch / "orchestrator.py").write_text("import sys\nprint('argv:', ' '.join(sys.argv[1:]))\n")
    d = qd.QueueDaemon()
    d._run_full_gate("clinical-mp", "02:30")
    [log] = (tmp_path / "logs").glob("**/full-gate-*.log")
    today = datetime.now().date().isoformat()
    assert f"--trigger nightly --log-file {log} --due {today}T02:30:00" in log.read_text()


def test_hist_is_the_one_of_the_older_file():
    assert HIST["ran_day"] == "2026-12-14"
