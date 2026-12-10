# filename: tests/test_rollback_check_report_only_1.py
"""ROLLBACK-CHECK-REPORT-ONLY-1 — a new check on the pilot's rollback path reports until it has been green once.

LESSONS L-746 second half (George 2026-12-09 19:18 ET "Yes to P1–P5"): 1280's T1 steps 6–9 gated the pilot rollback
before they had ever run → 7 rollbacks in 9 h 35 m. `pilot_refresh.py run`: when the post-switch T1 journey FAILS and
its first failing step has never passed on any T1 run (no PASS for it in any t1-*.json report in the work dir), the
pilot keeps the new build, the refresh records PASS with `report_only` and says so — no rollback. Every other red
rolls back as before. Everything runs in the tmp lab of test_pilot_refresh_1 (fake host, fake units, no live pilot).

  RO-1  first FAIL step never green → no rollback: exit 0, pilot on the new sha, last PASS + report_only + detail
  RO-2  first FAIL step green in an older report → ROLLED BACK, as before
  RO-3  a FAIL with no per-step result (the R-17 shape) and an ERROR → ROLLED BACK, as before
  RO-4  PILOT_T1_REPORT_ONLY=off → ROLLED BACK
  RO-5  green_steps reads PASS steps across reports; FAIL / SKIPPED / unreadable reports add nothing
"""
import json

from tests.test_pilot_refresh_1 import NEW, OLD, FakeHost, lab, pr, run, state  # noqa: F401  (lab is a fixture)

STEPS = ["twin", "request", "booking", "intake", "rooming", "visit", "sign", "baseline", "release", "ack"]


def t1(fail_at=None, outcome=None):
    steps = []
    for i, name in enumerate(STEPS):
        if fail_at is None or i < STEPS.index(fail_at):
            steps.append({"name": name, "outcome": "PASS"})
        elif name == fail_at:
            steps.append({"name": name, "outcome": "FAIL", "error": "x"})
        else:
            steps.append({"name": name, "outcome": "SKIPPED"})
    passed = sum(s["outcome"] == "PASS" for s in steps)
    return {"outcome": outcome or ("PASS" if fail_at is None else "FAIL"), "passed": passed, "total": len(STEPS),
            "steps": steps, "summary": f"T1 {'PASS' if fail_at is None else 'FAIL'} {passed}/10 steps (stub)"}


def report(lab, stamp, result):
    d = lab["orch"] / "state" / "pilot-refresh"
    d.mkdir(parents=True, exist_ok=True)
    (d / f"t1-{stamp}.json").write_text(json.dumps(result))


def stub(monkeypatch, result):
    monkeypatch.setattr(pr, "post_switch_checks", lambda cfg, host, sha, args, log: result)


def test_ro1_a_never_green_step_reports_and_does_not_roll_back(lab, monkeypatch):
    monkeypatch.delenv(pr.REPORT_ONLY_ENV, raising=False)
    report(lab, "20261208-010000", t1(fail_at="release"))          # release has failed before, never passed
    stub(monkeypatch, t1(fail_at="release"))
    h = FakeHost(lab)
    assert run(lab, h, "run") == 0
    assert pr.current_sha(lab["cfg"]) == NEW and h.serves == NEW
    last = state(lab)["last"]
    assert last["outcome"] == "PASS" and last["report_only"] == "release" and last["t1"]["outcome"] == "FAIL"
    assert "report-only: T1 step release FAIL has never been green" in last["detail"]


def test_ro2_a_step_green_before_rolls_back(lab, monkeypatch):
    monkeypatch.delenv(pr.REPORT_ONLY_ENV, raising=False)
    report(lab, "20261209-020600", t1())                             # 10/10 once
    stub(monkeypatch, t1(fail_at="release"))
    h = FakeHost(lab)
    assert run(lab, h, "run") == 1
    assert pr.current_sha(lab["cfg"]) == OLD and state(lab)["last"]["outcome"] == "ROLLED BACK"
    assert "report_only" not in state(lab)["last"]


def test_ro3_no_steps_or_an_error_rolls_back(lab, monkeypatch):
    monkeypatch.delenv(pr.REPORT_ONLY_ENV, raising=False)
    for result in ({"outcome": "FAIL", "summary": "T1 FAIL 3/10 steps (stub)"}, t1(fail_at="twin", outcome="ERROR")):
        stub(monkeypatch, result)
        h = FakeHost(lab)
        assert run(lab, h, "run") == 1, result
        assert pr.current_sha(lab["cfg"]) == OLD and state(lab)["last"]["outcome"] == "ROLLED BACK"


def test_ro4_the_switch_off_rolls_back(lab, monkeypatch):
    monkeypatch.setenv(pr.REPORT_ONLY_ENV, "off")
    stub(monkeypatch, t1(fail_at="release"))
    assert run(lab, FakeHost(lab), "run") == 1 and state(lab)["last"]["outcome"] == "ROLLED BACK"


def test_ro5_green_steps_reads_only_passes(lab):
    report(lab, "20261208-010000", t1(fail_at="sign"))
    report(lab, "20261208-020000", {"steps": [{"name": "ack", "outcome": "SKIPPED"}, "junk", {"outcome": "PASS"}]})
    (lab["orch"] / "state" / "pilot-refresh" / "t1-20261208-030000.json").write_text("{not json")
    assert pr.green_steps() == set(STEPS[:STEPS.index("sign")])
    assert pr.report_only_step(t1(fail_at="sign")) == "sign"
    assert pr.report_only_step(t1(fail_at="visit")) is None and pr.report_only_step(t1()) is None
