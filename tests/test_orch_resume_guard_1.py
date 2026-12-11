# filename: tests/test_orch_resume_guard_1.py
"""ORCH-RESUME-GUARD-1 — `resume` no longer lifts a pause only George lifts (RA-3, George 2026-11-28 10:13 ET
"yes on ra 1-8"; RM-OPS-34 v0-3 OA-11 step 1; VERIFY-RM-OPS-34-v0-3 N-2 / m-1).

Before: `resume` bare, or with --reason naming the pause exactly, lifted ANY pause (`_resume_expired`:
`ok = (named if named else ipr) == now`); only a free-text --reason was refused on safety-red: / executor-auth:.
  R1  the daemon half: every George-only class × every resume form (bare, exact, free text, --reset-consecutive)
      stays paused; the result names the rule and the owner-resume command
  R2  the CLI half: `resume` (bare / exact) of a George-only pause exits 3, says why and writes nothing
  O1  `owner-resume --reason <exact> --by George --words "<his words>"` lifts it; who and his words go to the daemon
      log and queue-state.json `owner_resumes` (kept across a reload; a daemon-owned key)
  O2  owner-resume refuses: not George, no words, the placeholder, a pause not named exactly, a pause issued after
      the request, a pause that is not George's, a daemon not paused — nothing lifted
  N1  operator and mechanical pauses are lifted by `resume` as before (negative controls)
  N2  the pause notice of a George-only stop names owner-resume, its last word the pause; other pauses unchanged
Every path is under tmp_path (tests.test_control_scope.Daemon): no live queue, state or control file.
"""

import json
import shlex
from datetime import datetime, timedelta

import pytest

import queue_daemon
from tests.test_control_scope import Daemon

RULE = "ORCH-RESUME-GUARD-1 (RA-3)"
AUTH = ("executor-auth:0000pr-x.md — Toni's login has expired or been refused; only George can fix it: run claude, "
        "then /login, then resume")
# [RECHECK-RED-RESUME-1] E-5 (George 2026-12-10 21:54 ET "e1-6 : ALIGN", D-S7CORE79-09): recheck-red: moved from
# GEORGE_STOPS to LIFTABLE — Gemma lifts it again with a plain `resume` (D-S7CORE53-08).
GEORGE_STOPS = ["two-product-reds:701-a.md,702-b.md", "safety-red:0000000729-s.md",
                "safety-red:demotion-self-merge:clinical-mp:c1a435c7ab12", AUTH,
                "stop-on-failure:0000000sf2-item9-safety-fallback-owner-1.md"]
LIFTABLE = ["operator", "start:queue-non-empty", "stop-on-failure:791-a.md", "red-on-main:1288r-l-omega3-partner-1.md",
            "refused-unmovable:x.md", "executor-check:x.md", "stop-on-failure:00000000x-eight-zeros.md",
            "recheck-red:701-a-recheck.md"]
WORDS = "resume yes FUCKING YES"


@pytest.fixture
def daemon(tmp_path, monkeypatch):
    return Daemon(tmp_path, monkeypatch)


def _paused(daemon, reason, ago_s=60):
    d = daemon.d
    d.is_daemon = True
    d.status, d.paused_reason = "paused", reason
    d.paused_at = (datetime.now() - timedelta(seconds=ago_s)).isoformat()
    d._save_state()                                     # pid = this process: alive, so the CLI half will ask
    return d


def _write(reason=None, action="resume", reset=False, issued=None, requested_at=None, **extra):
    f = queue_daemon.control_file()
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps({"id": 1, "action": action, "reset_consecutive": reset, "reason": reason,
                             "issued_status": "paused", "issued_paused_reason": issued,
                             "issued_current_batch": None,
                             "requested_at": requested_at or datetime.now().isoformat(), **extra}))


def _forms(pause):
    return [dict(reason=None), dict(reason=pause), dict(reason="George go 2026-12-10: go resume"),
            dict(reason=pause, reset=True), dict(reason=None, reset=True)]


# ── R1 · the daemon half ─────────────────────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("pause", GEORGE_STOPS)
@pytest.mark.parametrize("form", range(5))
def test_R1_no_resume_form_lifts_a_george_stop(daemon, pause, form):
    d = _paused(daemon, pause)
    _write(issued=pause, **_forms(pause)[form])
    d._poll_control()
    assert (d.status, d.paused_reason) == ("paused", pause)
    assert d.control_ack == 1 and d.control_result.startswith(f"resume refused — {RULE}: the pause {pause} is ")
    cmd = d.control_result.split("George lifts it with: ", 1)[1]
    argv = shlex.split(cmd.split(" && ", 1)[1])
    assert argv[:5] == ["python3", "queue_daemon.py", "owner-resume", "--by", "George"]
    assert argv[-2:] == ["--reason", pause]


def test_R1_the_refusal_is_in_the_daemon_log(daemon, capsys):
    d = _paused(daemon, "two-product-reds:701-a.md,702-b.md")
    _write(issued=d.paused_reason, reason=d.paused_reason)
    d._poll_control()
    out = capsys.readouterr().out
    assert f"[QUEUE] control request 1: resume refused — {RULE}" in out and "owner-resume --by George" in out


# ── R2 · the CLI half ────────────────────────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("pause", GEORGE_STOPS)
@pytest.mark.parametrize("exact", [False, True])
def test_R2_the_cli_refuses_bare_and_exact_resume_and_writes_nothing(daemon, pause, exact):
    _paused(daemon, pause)
    rc, msg = queue_daemon.request_control("resume", reason=pause if exact else None, wait_s=0, poll_s=0.001)
    assert rc == 3 and msg.startswith(f"⛔ resume refused — {RULE}: the pause {pause} is ")
    assert ("--reason " + pause if exact else "(bare)") in msg
    assert f"owner-resume --by George --words \"<his words>\" --reason {shlex.quote(pause)}" in msg
    assert not queue_daemon.control_file().exists()


def test_R2_main_resume_exits_3_with_the_rule_and_the_command(daemon, capsys):
    _paused(daemon, "safety-red:0000000729-s.md")
    assert queue_daemon.main(["resume"]) == 3
    out = capsys.readouterr().out
    assert RULE in out and "owner-resume --by George" in out and not queue_daemon.control_file().exists()


# ── O1 · owner-resume lifts it and records who and why ───────────────────────────────────────────────────────────
@pytest.mark.parametrize("pause", GEORGE_STOPS)
def test_O1_owner_resume_lifts_and_records_his_words(daemon, pause, capsys):
    d = _paused(daemon, pause)
    rc, _ = queue_daemon.request_control("owner-resume", reason=pause, owner={"by": "George", "words": WORDS},
                                         wait_s=0, poll_s=0.001)
    assert rc == 1                                       # written; the ack comes at the next poll
    req = json.loads(queue_daemon.control_file().read_text())
    assert (req["action"], req["reason"], req["by"], req["words"]) == ("owner-resume", pause, "George", WORDS)
    d._poll_control()
    assert d.status == "running" and d.paused_reason is None
    assert d.control_result == f"owner-resume → running — {pause} lifted by George: \"{WORDS}\""
    rec = json.loads(queue_daemon.QUEUE_STATE.read_text())["owner_resumes"][-1]
    assert (rec["pause"], rec["by"], rec["words"], rec["id"]) == (pause, "George", WORDS, 1)
    assert rec["stop"] == queue_daemon.owner_stop(pause) and rec["applied_at"]
    assert f"[QUEUE] 🔓 owner-resume ({RULE}): {pause} lifted by George — \"{WORDS}\" (request 1)" in \
        capsys.readouterr().out


def test_O1_main_owner_resume_carries_reason_by_and_words(daemon, monkeypatch):
    seen = []
    monkeypatch.setattr(queue_daemon, "request_control", lambda action, **kw: seen.append((action, kw)) or (0, "ok"))
    assert queue_daemon.main(["owner-resume", "--by", "George", "--words", "  go   resume ", "--reason", AUTH]) == 0
    assert seen == [("owner-resume", {"reason": AUTH, "owner": {"by": "George", "words": "go resume"}})]


def test_O1_the_record_survives_a_restart_and_is_daemon_owned(daemon):
    d = _paused(daemon, "two-product-reds:701-a.md,702-b.md")   # [RECHECK-RED-RESUME-1] was recheck-red: (E-5)
    _write(action="owner-resume", reason=d.paused_reason, by="George", words=WORDS)
    d._poll_control()
    assert "owner_resumes" in queue_daemon.DAEMON_OWNED_KEYS
    again = queue_daemon.QueueDaemon()
    assert again.owner_resumes[-1]["words"] == WORDS and again.owner_resumes[-1]["by"] == "George"


# ── O2 · owner-resume refuses everything else ────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("argv", [
    ["--reason", "safety-red:x", "--by", "Gemma", "--words", "go"],
    ["--reason", "safety-red:x", "--by", "george", "--words", "go"],
    ["--reason", "safety-red:x", "--by", "George"],
    ["--reason", "safety-red:x", "--by", "George", "--words", "   "],
    ["--reason", "safety-red:x", "--by", "George", "--words", "<his words>"],
    ["--reason", "safety-red:x", "--reason", "safety-red:x", "--by", "George", "--words", "go"],
    ["--reason", "", "--by", "George", "--words", "go"],
    ["--by", "George", "--words", "go"], ["--help"], []])
def test_O2_owner_resume_usage_is_refused_and_writes_nothing(daemon, argv, capsys):
    _paused(daemon, "safety-red:x")
    assert queue_daemon.main(["owner-resume", *argv]) == 2
    assert capsys.readouterr().err.startswith("Usage: python3 queue_daemon.py owner-resume --reason")
    assert not queue_daemon.control_file().exists() and daemon.d.status == "paused"


def test_O2_the_cli_refuses_a_reason_not_named_exactly(daemon):
    _paused(daemon, "two-product-reds:701-a.md,702-b.md")
    rc, msg = queue_daemon.request_control("owner-resume", reason="two-product-reds:701-a.md",
                                           owner={"by": "George", "words": WORDS}, wait_s=0)
    assert rc == 3 and "does not name the pause standing now" in msg and not queue_daemon.control_file().exists()


def test_O2_the_cli_refuses_a_pause_that_is_not_georges(daemon):
    _paused(daemon, "operator")
    rc, msg = queue_daemon.request_control("owner-resume", reason="operator",
                                           owner={"by": "George", "words": WORDS}, wait_s=0)
    assert rc == 3 and "is not a George-only stop" in msg and "queue_daemon.py resume --reason operator" in msg
    assert not queue_daemon.control_file().exists()


@pytest.mark.parametrize("req, says", [
    (dict(by="Gemma", words=WORDS), "needs --by George"),
    (dict(by="George", words=""), "needs --by George"),
    (dict(by="George", words="<his words>"), "needs --by George"),
    (dict(by="George", words=WORDS, reason="safety-red:other.md"), "expired — it names"),
    (dict(by="George", words=WORDS, requested_at="2020-01-01T00:00:00"), "issued before the pause"),
])
def test_O2_the_daemon_half_lifts_nothing_else(daemon, req, says):
    d = _paused(daemon, "safety-red:0000000729-s.md")
    _write(action="owner-resume", **{"reason": d.paused_reason, **req})
    d._poll_control()
    assert (d.status, d.paused_reason) == ("paused", "safety-red:0000000729-s.md") and says in d.control_result
    assert d.owner_resumes == []


def test_O2_the_daemon_half_refuses_a_pause_that_is_not_georges(daemon):
    d = _paused(daemon, "stop-on-failure:791-a.md")
    _write(action="owner-resume", reason=d.paused_reason, by="George", words=WORDS)
    d._poll_control()
    assert d.status == "paused" and "is not a George-only stop" in d.control_result
    assert "queue_daemon.py resume --reason stop-on-failure:791-a.md" in d.control_result


# ── N1 · operator and mechanical pauses: resume as before ────────────────────────────────────────────────────────
@pytest.mark.parametrize("pause", LIFTABLE)
@pytest.mark.parametrize("exact", [False, True])
def test_N1_resume_still_lifts_operator_and_mechanical_pauses(daemon, pause, exact):
    d = _paused(daemon, pause)
    rc, _ = queue_daemon.request_control("resume", reason=pause if exact else None, wait_s=0, poll_s=0.001)
    assert rc == 1 and queue_daemon.control_file().exists()
    d._poll_control()
    assert d.status == "running" and d.control_result == "resume → running"


def test_N1_max_consecutive_with_reset_still_resumes(daemon):
    d = _paused(daemon, "max-consecutive:100")
    d.consecutive_count = 100
    _write(issued="max-consecutive:100", reason="max-consecutive:100", reset=True)
    d._poll_control()
    assert d.status == "running" and d.consecutive_count == 0


# ── N2 · the pause notice names the command that lifts it ────────────────────────────────────────────────────────
@pytest.mark.parametrize("pause", GEORGE_STOPS)
def test_N2_a_george_stop_notice_names_owner_resume(daemon, pause):
    d = daemon.d
    d.is_daemon = True
    d._mark_paused(pause, say=False)
    cmd = json.loads(queue_daemon.pause_notice_file().read_text())["resume"]
    assert " owner-resume --by George --words \"<his words>\" --reason " in cmd
    assert shlex.split(cmd)[-1] == pause


@pytest.mark.parametrize("pause", LIFTABLE)
def test_N2_other_notices_are_unchanged(pause):
    assert queue_daemon.resume_command(pause).endswith(f"python3 queue_daemon.py resume --reason {shlex.quote(pause)}")


def test_S1_the_rule_names_its_classes():
    assert queue_daemon.OWNER_STOP_RULE == RULE
    assert [p for p, _ in queue_daemon.OWNER_STOP_PREFIXES] == ["two-product-reds:", "safety-red:",
                                                                "executor-auth:"]   # [RECHECK-RED-RESUME-1] E-5
    assert queue_daemon.owner_stop("stop-on-failure:0000000sf2-x.md") == "a SAFETY-tier red (D-S7CORE55-50)"
    assert queue_daemon.owner_stop("stop-on-failure:000000nd1-x.md") is None       # L/HRT tier, 6 zeros
    assert [p for p in LIFTABLE if queue_daemon.owner_stop(p)] == []
    assert [p for p in GEORGE_STOPS if not queue_daemon.owner_stop(p)] == []
