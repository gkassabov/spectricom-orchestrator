# filename: tests/test_recheck_red_resume_1.py
"""RECHECK-RED-RESUME-1 — E-5 (George 2026-12-10 21:54 ET "e1-6 : ALIGN", D-S7CORE79-09): a red automatic re-check
(recheck-red:) is Gemma's to lift again with a plain `resume` after she confirms the red mechanical / flaky
(D-S7CORE53-08). ORCH-RESUME-GUARD-1 (Kanban 1415, de6fccd) had put it in the George-only class; this undoes that for
recheck-red: ONLY. Both sides:
  RR-1  recheck-red: is not a George stop; every resume form lifts it (bare, exact --reason, free text issued after
        the pause, the CLI half writes the request instead of refusing it); its pause notice names plain `resume`
  RR-2  owner-resume no longer applies to recheck-red: (it is not a George-only stop) — nothing lifted that way
  GG-1  two-product-reds:, safety-red: (incl. the self-merge hold), a SAFETY-tier stop-on-failure: and executor-auth:
        stay George-only: every resume form is refused (daemon half and CLI half), owner-resume lifts them
  GG-2  the George-only class is exactly those (no other prefix dropped with recheck-red:)
Every path is under tmp_path (tests.test_control_scope.Daemon): no live queue, state or control file.
"""

import json
import shlex
from datetime import datetime, timedelta

import pytest

import queue_daemon
from tests.test_control_scope import Daemon

RECHECK = "recheck-red:701-a-recheck.md"
STAY = ["two-product-reds:701-a.md,702-b.md", "safety-red:0000000729-s.md",
        "safety-red:demotion-self-merge:clinical-mp:c1a435c7ab12",
        "executor-auth:0000pr-x.md — Toni's login has expired or been refused; only George can fix it",
        "stop-on-failure:0000000sf2-item9-safety-fallback-owner-1.md"]
WORDS = "e1-6 : ALIGN"


@pytest.fixture
def daemon(tmp_path, monkeypatch):
    return Daemon(tmp_path, monkeypatch)


def _paused(daemon, reason, ago_s=60):
    d = daemon.d
    d.is_daemon = True
    d.status, d.paused_reason = "paused", reason
    d.paused_at = (datetime.now() - timedelta(seconds=ago_s)).isoformat()
    d._save_state()
    return d


def _write(reason=None, action="resume", reset=False, issued=None, requested_at=None, **extra):
    f = queue_daemon.control_file()
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps({"id": 1, "action": action, "reset_consecutive": reset, "reason": reason,
                             "issued_status": "paused", "issued_paused_reason": issued,
                             "issued_current_batch": None,
                             "requested_at": requested_at or datetime.now().isoformat(), **extra}))


# ── RR-1 · recheck-red: is Gemma's again ─────────────────────────────────────────────────────────────────────────
def test_RR1_recheck_red_is_not_a_george_stop():
    assert queue_daemon.owner_stop(RECHECK) is None
    assert "recheck-red:" not in [p for p, _ in queue_daemon.OWNER_STOP_PREFIXES]


@pytest.mark.parametrize("form", [dict(reason=None), dict(reason=RECHECK),
                                  dict(reason="Gemma: confirmed flaky (D-S7CORE53-08) — resume")])
def test_RR1_every_plain_resume_form_lifts_a_recheck_red(daemon, form):
    d = _paused(daemon, RECHECK)
    _write(issued=RECHECK, **form)
    d._poll_control()
    assert (d.status, d.paused_reason) == ("running", None)
    assert d.control_ack == 1 and d.control_result == "resume → running"


@pytest.mark.parametrize("exact", [False, True])
def test_RR1_the_cli_writes_the_resume_instead_of_refusing_it(daemon, exact):
    d = _paused(daemon, RECHECK)
    rc, msg = queue_daemon.request_control("resume", reason=RECHECK if exact else None, wait_s=0, poll_s=0.001)
    assert rc == 1 and "refused" not in msg and queue_daemon.control_file().exists()
    d._poll_control()
    assert d.status == "running"


def test_RR1_main_resume_does_not_exit_3(daemon, monkeypatch):
    _paused(daemon, RECHECK)
    orig = queue_daemon.request_control
    monkeypatch.setattr(queue_daemon, "request_control",
                        lambda action, **kw: orig(action, **{**kw, "wait_s": 0, "poll_s": 0.001}))
    assert queue_daemon.main(["resume", "--reason", RECHECK]) != 3
    assert json.loads(queue_daemon.control_file().read_text())["action"] == "resume"


def test_RR1_the_pause_notice_names_plain_resume(daemon):
    d = daemon.d
    d.is_daemon = True
    d._mark_paused(RECHECK, say=False)
    cmd = json.loads(queue_daemon.pause_notice_file().read_text())["resume"]
    assert "owner-resume" not in cmd
    assert cmd.endswith(f"python3 queue_daemon.py resume --reason {shlex.quote(RECHECK)}")


def test_RR1_a_resume_issued_before_the_recheck_red_still_expires(daemon):
    """The L-45 scope rule is unchanged: a resume aimed at an earlier pause does not lift a later recheck-red."""
    d = _paused(daemon, RECHECK)
    _write(issued="operator", reason=None)
    d._poll_control()
    assert d.status == "paused" and "expired" in d.control_result


# ── RR-2 · owner-resume is not the path for recheck-red: ─────────────────────────────────────────────────────────
def test_RR2_owner_resume_refuses_a_recheck_red_and_names_resume(daemon):
    d = _paused(daemon, RECHECK)
    rc, msg = queue_daemon.request_control("owner-resume", reason=RECHECK, owner={"by": "George", "words": WORDS},
                                           wait_s=0)
    assert rc == 3 and "is not a George-only stop" in msg
    assert f"queue_daemon.py resume --reason {RECHECK}" in msg
    _write(action="owner-resume", reason=RECHECK, by="George", words=WORDS)
    d._poll_control()
    assert d.status == "paused" and "is not a George-only stop" in d.control_result and d.owner_resumes == []


# ── GG-1 · the rest stay George-only ─────────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("pause", STAY)
@pytest.mark.parametrize("form", [dict(reason=None), dict(reason="EXACT"), dict(reason="Gemma: go resume"),
                                  dict(reason="EXACT", reset=True)])
def test_GG1_no_resume_form_lifts_a_george_stop(daemon, pause, form):
    d = _paused(daemon, pause)
    form = {**form, "reason": pause if form["reason"] == "EXACT" else form["reason"]}
    _write(issued=pause, **form)
    d._poll_control()
    assert (d.status, d.paused_reason) == ("paused", pause)
    assert d.control_result.startswith("resume refused — ORCH-RESUME-GUARD-1 (RA-3)")


@pytest.mark.parametrize("pause", STAY)
def test_GG1_the_cli_refuses_and_writes_nothing(daemon, pause):
    _paused(daemon, pause)
    rc, msg = queue_daemon.request_control("resume", reason=pause, wait_s=0, poll_s=0.001)
    assert rc == 3 and "owner-resume --by George" in msg and not queue_daemon.control_file().exists()


@pytest.mark.parametrize("pause", STAY)
def test_GG1_owner_resume_still_lifts_them(daemon, pause):
    d = _paused(daemon, pause)
    _write(action="owner-resume", reason=pause, by="George", words=WORDS)
    d._poll_control()
    assert d.status == "running" and d.owner_resumes[-1]["pause"] == pause


# ── GG-2 · the class is exactly the rest ─────────────────────────────────────────────────────────────────────────
def test_GG2_the_george_only_class_is_exactly_the_rest():
    assert [p for p, _ in queue_daemon.OWNER_STOP_PREFIXES] == ["two-product-reds:", "safety-red:", "executor-auth:"]
    assert [p for p in STAY if not queue_daemon.owner_stop(p)] == []
    assert queue_daemon.owner_stop("stop-on-failure:000000nd1-x.md") is None      # 6 zeros: not SAFETY tier
