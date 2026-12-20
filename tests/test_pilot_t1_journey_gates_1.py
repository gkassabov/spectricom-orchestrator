"""[T1-CHECK-REPORT-ONLY-1 · T1-BOOKED-REASON-1 · T1-ADD-PROBLEM-IN-VIEW-1 · T1-SYNTH-PW-EMPTY-FALLBACK-1] the pilot T1
journey's escaped-defect gates (S7-CORE-90 report control C31): two earlier Dr K fixes were re-seen at her T3 12-19 —
SCA-T3-ADD-PROBLEM-OFFSCREEN-1 (F7: an Add's problem landed off-screen) and SCA-RFV-01/-02 (F12: a booked visit's Reason
for visit empty, Dr K typed it) — and no T1 / T2 step looked. Fakes only (the journey test's fake FHIR store, browser,
Host and clock; tmp_path state) — never the live pilot.

  CK-1 a check that has never passed is report-only: its FAIL is recorded (report .json "checks", the .md Checks table,
       one "t1 checks:" log line) and the journey still PASSES 10/10
  CK-2 a check green once (a PASS in an earlier t1-*.json) gates: its FAIL fails the visit, later steps SKIPPED, and
       pilot_refresh rolls back (report_only_step is None: visit has been green)
  CK-3 PILOT_T1_REPORT_ONLY=off: every check gates, with no history
  CK-4 green_checks reads only PASS entries of every t1-*.json; a FAIL or a malformed entry is not green
  BR-1 the booked reason on the Encounter, in the row at Start visit and after the draft → PASS, source Encounter
  BR-2 the reason only on the Appointment → PASS, source Appointment
  BR-3 the row empty after the draft (Dr K's 12-19 F12) → FAIL naming the booked words and "after the whole-note draft"
  BR-4 no reasonCode anywhere → FAIL "the booking carried no reason"
  BR-5 no row (free-text Subjective) but its text holds the reason → PASS
  AP-1 the plain "Add" (not "Add as differential") → the seeded pick → a new block, on screen → PASS; then Undo add
       (Chip actions → chip-kebab-action-undo-add → the block detached), evidence undone
  AP-2 the new block off-screen (0 px seen) → FAIL "off-screen … SCA-T3-ADD-PROBLEM-OFFSCREEN-1 again"; undone all the same
  AP-3 no proposal with an Add → FAIL "no proposed problem"
  AP-4 the search never offers a pick → FAIL within add_wait_s, Escape pressed, no block looked at
  PW-1 an EMPTY SYNTH_PW in the T2 driver unit → the probe script's (source "probe script", unit "empty")
  PW-2 a unit Environment line shlex cannot split → the probe script's (unit "unreadable"), never a crash
  PW-3 a set unit value is used as before (source "unit"); no value is ever in a log line
"""
import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from test_pilot_t1_journey_1 import PW, FakeHost, FakeUi, env, journey, world  # noqa: E402,F401  (env: the fixture)
import pilot_refresh as pr  # noqa: E402
import pilot_t1 as t1  # noqa: E402

REASON = "Wants to join the Longevity programme"      # Brian's booking, Appointment/c6803a2a (Dr K T3 12-19 F12)
RFV_ROW = '[data-testid="subjective-row-reason-for-visit"] textarea'
SUBJ = '[data-testid="section-subjective"]'
ADDS = '[data-testid^="proposed-problem-add-"]'
BLOCKS = '[data-testid^="problem-block-"]'
DRAFT = "Draft whole note from visit notes"


class PageUi(FakeUi):
    """The visit page as the checks read it: the Reason for visit row (before / after the whole-note draft), the
    proposals' Add buttons, the condition search's pick, the problem blocks and the added block's box."""

    def __init__(self, rfv=(REASON, REASON), row=True, subj="", adds=None, pick=True, seen=320, height=320):
        super().__init__()
        self.rfv, self.row, self.subj, self.pick, self.seen, self.height = list(rfv), row, subj, pick, seen, height
        self.adds = [{"testid": "proposed-problem-add-sleep apnea", "text": "Add as differential"},
                     {"testid": "proposed-problem-add-obesity", "text": "Add"}] if adds is None else adds
        self.drafted = self.add_clicked = self.picked = self.undone = False

    def op(self, cmd, timeout=600):
        o, sel = cmd.get("op"), cmd.get("sel") or ""
        if o == "click" and cmd.get("text") == DRAFT:
            self.drafted = True
        if o == "click" and sel.startswith('[data-testid="proposed-problem-add-'):
            self.add_clicked = True
        if o == "click" and "condition-seed-candidate-" in sel and self.add_clicked:
            self.picked = True
        if o == "click" and sel == t1.UNDO_ADD_SEL:
            self.undone = True
        if o != "look":
            return super().op(cmd, timeout)
        self.ops.append(cmd)
        if sel == RFV_ROW:
            return {"n": 1, "items": [{"testid": "", "value": self.rfv[1 if self.drafted else 0]}] if self.row else []}
        if sel == SUBJ:
            return {"n": 1, "items": [{"testid": "section-subjective", "text": self.subj}]}
        if sel == ADDS:
            return {"n": len(self.adds), "items": self.adds}
        if "condition-seed-candidate-" in sel:
            ok = self.pick and self.add_clicked
            return {"n": 1 if ok else 0, "items": [{"testid": "condition-seed-candidate-E66.9"}] if ok else []}
        if sel == BLOCKS:
            have = [{"testid": "problem-block-I10"}]
            if self.picked and not self.undone:
                have += [{"testid": "problem-block-E66.9"}, {"testid": "problem-block-E66.9-plan"}]
            return {"n": len(have), "items": have}
        if sel == '[data-testid="problem-block-E66.9"]':
            return {"n": 1, "items": [{"testid": "problem-block-E66.9", "top": 900 - self.seen if self.seen else 1400,
                                       "height": self.height, "seen": self.seen, "vh": 900}]}
        return {"n": 0, "items": []}


def checks(r):
    return {c["name"]: c for c in r["checks"]}


def with_reason(f, on="Encounter/enc1"):
    f.store[on]["reasonCode"] = [{"text": REASON}]
    return f


# ── CK ─────────────────────────────────────────────────────────────────────────────────────────────────────────

def test_ck1_never_green_is_report_only(env, monkeypatch):
    monkeypatch.delenv(pr.REPORT_ONLY_ENV, raising=False)
    r = journey(env, ui=FakeUi())          # the plain fake answers no `look`: both checks miss
    assert r["outcome"] == "PASS" and r["passed"] == 10, r["steps"]
    c = checks(r)
    assert set(c) == set(t1.CHECK_NAMES)
    assert all(x["outcome"] == "FAIL" and x["gating"] is False and x["step"] == "visit" for x in c.values())
    assert json.loads(Path(r["report"]).with_suffix(".json").read_text())["checks"][0]["name"] == "booked_reason"
    md = Path(r["report"]).read_text()
    assert "## Checks" in md and "| booked_reason | visit | report-only | FAIL |" in md
    assert any(ln.startswith("t1 checks: booked_reason FAIL (report-only)") for ln in env["lines"])
    assert env["lines"][-1] == r["summary"]


def prior_green(name):
    pr.work_dir().mkdir(parents=True, exist_ok=True)
    pr.write_json(pr.work_dir() / "t1-20261201-000000.json", {
        "outcome": "PASS", "steps": [{"name": s, "outcome": "PASS"} for s in t1.STEPS],
        "checks": [{"name": name, "step": "visit", "outcome": "PASS", "gating": False, "evidence": {}}]})


def test_ck2_green_once_gates_and_rolls_back(env, monkeypatch):
    monkeypatch.delenv(pr.REPORT_ONLY_ENV, raising=False)
    prior_green("booked_reason")
    r = journey(env, fhir=with_reason(world()), ui=PageUi(rfv=(REASON, "")))
    visit = r["steps"][t1.STEPS.index("visit")]
    assert r["outcome"] == "FAIL" and visit["outcome"] == "FAIL"
    assert "check booked_reason (green once, it gates)" in visit["error"]
    assert [s["outcome"] for s in r["steps"][t1.STEPS.index("sign"):]] == ["SKIPPED"] * 4
    assert checks(r)["booked_reason"]["gating"] is True
    assert "add_problem_in_view" not in checks(r)     # the step stopped at the gate
    assert pr.report_only_step(r) is None              # visit has been green: the refresh rolls back


def test_ck3_report_only_off_gates_every_check(env, monkeypatch):
    monkeypatch.setenv(pr.REPORT_ONLY_ENV, "off")
    r = journey(env, ui=FakeUi())
    assert r["outcome"] == "FAIL" and "check booked_reason (green once, it gates)" in r["steps"][5]["error"]


def test_ck4_green_checks_reads_only_passes(env):
    pr.work_dir().mkdir(parents=True, exist_ok=True)
    pr.write_json(pr.work_dir() / "t1-a.json", {"checks": [{"name": "booked_reason", "outcome": "FAIL"}, "junk",
                                                           {"outcome": "PASS"}]})
    pr.write_json(pr.work_dir() / "t1-b.json", {"steps": []})
    assert t1.green_checks() == set()
    prior_green("add_problem_in_view")
    assert t1.green_checks() == {"add_problem_in_view"}


# ── BR ─────────────────────────────────────────────────────────────────────────────────────────────────────────

def test_br1_booked_reason_on_the_encounter_passes(env):
    r = journey(env, fhir=with_reason(world()), ui=PageUi())
    c = checks(r)["booked_reason"]
    assert r["outcome"] == "PASS" and c["outcome"] == "PASS", c
    assert c["evidence"]["source"] == "Encounter/enc1" and c["evidence"]["after_draft"] == REASON


def test_br2_reason_only_on_the_appointment_passes(env):
    r = journey(env, fhir=with_reason(world(), on="Appointment/appt1"), ui=PageUi())
    c = checks(r)["booked_reason"]
    assert c["outcome"] == "PASS" and c["evidence"]["source"] == "Appointment/appt1"


def test_br3_row_empty_after_the_draft_fails_naming_it(env):
    r = journey(env, fhir=with_reason(world()), ui=PageUi(rfv=(REASON, "")))
    c = checks(r)["booked_reason"]
    assert r["outcome"] == "PASS" and c["outcome"] == "FAIL" and c["gating"] is False
    assert REASON in c["error"] and "after the whole-note draft" in c["error"]
    assert "as Start visit leaves it" not in c["error"] and "SCA-RFV-01/-02 again" in c["error"]


def test_br4_no_booked_reason_fails_saying_so(env):
    r = journey(env, ui=PageUi())
    c = checks(r)["booked_reason"]
    assert c["outcome"] == "FAIL" and "the booking carried no reason" in c["error"]
    assert "Encounter/enc1 and Appointment/appt1" in c["error"]


def test_br5_free_text_subjective_holding_the_reason_passes(env):
    r = journey(env, fhir=with_reason(world()),
                ui=PageUi(row=False, subj=f"Reason for visit: {REASON.upper()}  HPI: friend's heart attack"))
    assert checks(r)["booked_reason"]["outcome"] == "PASS"


# ── AP ─────────────────────────────────────────────────────────────────────────────────────────────────────────

def test_ap1_add_pick_block_on_screen_passes_then_undone(env):
    ui = PageUi()
    r = journey(env, fhir=with_reason(world()), ui=ui)
    c = checks(r)["add_problem_in_view"]
    assert c["outcome"] == "PASS", c
    ev = c["evidence"]
    assert ev["proposal"] == "obesity" and ev["add"] == "Add" and ev["block"] == "problem-block-E66.9"
    assert ev["picked"] == "condition-seed-candidate-E66.9" and ev["seen_px"] == 320 and ev["undone"] is True
    sels = [o.get("sel") for o in ui.ops if o.get("op") in ("click", "waitsel")]
    i_add = sels.index('[data-testid="proposed-problem-add-obesity"]')
    i_kebab = sels.index('[data-testid="problem-block-E66.9"] button[aria-label="Chip actions"]')
    assert i_add < i_kebab < sels.index(t1.UNDO_ADD_SEL) < sels.index('[data-testid="problem-block-E66.9"]')
    i_draft = next(i for i, o in enumerate(ui.ops) if o.get("text") == DRAFT)
    i_add_op = next(i for i, o in enumerate(ui.ops) if o.get("sel") == '[data-testid="proposed-problem-add-obesity"]')
    i_recon = next(i for i, o in enumerate(ui.ops) if o.get("text") == "Complete reconciliation")
    assert i_draft < i_add_op < i_recon     # after the draft landed, before med rec: the visit went on
    assert r["outcome"] == "PASS"


def test_ap2_block_off_screen_fails_and_is_undone(env):
    ui = PageUi(seen=0)
    r = journey(env, fhir=with_reason(world()), ui=ui)
    c = checks(r)["add_problem_in_view"]
    assert c["outcome"] == "FAIL" and "off-screen: 0 px of 320" in c["error"]
    assert "SCA-T3-ADD-PROBLEM-OFFSCREEN-1 again" in c["error"] and c["evidence"]["undone"] is True and ui.undone
    assert r["outcome"] == "PASS"     # report-only: never green


def test_ap3_no_proposal_fails_saying_so(env):
    r = journey(env, fhir=with_reason(world()), ui=PageUi(adds=[]))
    c = checks(r)["add_problem_in_view"]
    assert c["outcome"] == "FAIL" and "no proposed problem with an Add" in c["error"]


def test_ap4_no_pick_fails_in_time_and_closes_the_search(env):
    ui = PageUi(pick=False)
    r = journey(env, fhir=with_reason(world()), ui=ui)
    c = checks(r)["add_problem_in_view"]
    assert c["outcome"] == "FAIL" and "not seen within 45 s" in c["error"] and "a pick" in c["error"]
    assert [o for o in ui.ops if o.get("op") == "press" and o.get("key") == "Escape"]
    assert not [o for o in ui.ops if o.get("sel") == '[data-testid="problem-block-E66.9"]']


# ── PW ─────────────────────────────────────────────────────────────────────────────────────────────────────────

class UnitHost(FakeHost):
    def __init__(self, env_line):
        super().__init__()
        self.env_line = env_line

    def run(self, argv, cwd=None, env=None, timeout=None, stdout=None):
        if argv[:2] == ["systemctl", "--user"]:
            return subprocess.CompletedProcess(argv, 0, self.env_line, None)
        return super().run(argv, cwd=cwd, env=env, timeout=timeout, stdout=stdout)


def probe(env, value="probe-pw-never-printed"):
    p = env["tmp"] / "probe-start.sh"
    p.write_text(f"#!/bin/bash\nexport SYNTH_PW={value}\n")
    env["cfg"]["synth_pw_fallback"] = str(p)
    return value


def test_pw1_empty_unit_value_falls_back_to_the_probe_script(env):
    want = probe(env)
    h = UnitHost('"PATH=/mnt/c/Program Files/x:/bin" SYNTH_PW=\n')
    assert t1.synth_pw_source(env["cfg"], h) == (want, "probe script", "empty")
    assert t1.synth_pw(env["cfg"], h) == want


def test_pw2_unsplittable_unit_line_falls_back_never_crashes(env):
    want = probe(env)
    assert t1.synth_pw_source(env["cfg"], UnitHost('PATH="/mnt/c/Program Files SYNTH_PW=x\n')) == (
        want, "probe script", "unreadable")


def test_pw3_set_unit_value_is_used_and_never_logged(env):
    probe(env)
    assert t1.synth_pw_source(env["cfg"], FakeHost())[1:] == ("unit", "set")
    r = journey(env)
    assert PW not in "\n".join(env["lines"]) + Path(r["report"]).read_text()
