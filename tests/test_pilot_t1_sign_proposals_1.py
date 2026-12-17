"""[PILOT-T1-SIGN-PROPOSALS-1] scripts/pilot_t1.py step 6 answers the Sign step's "Proposed, not answered" interstitial.

S7-CORE-86: the refreshes to clinical-mp 776afff3 (16:12 ET 12-16) and 73c9ccdc (18:34 ET) rolled back at T1 sign, 6/10 —
"a final Composition for Encounter/… not found within 60 s". Sign was enabled and pressed; the press opened the Sign
step's interstitial (FinalizePage handleSubmit → pressOutcome 'confirm': 3 proposed problems unanswered in the draft) and
signed nothing. Since clinical-mp f0720a86 (K4 c) a proposal's Dismiss asks a reason (Dismiss → "Reason for dismissing"
→ "Confirm dismiss"), so the AI-line loop's one Dismiss press no longer dismisses one (the 5d7490b6 PASS draft held all 3
in dismissedProposals). Fakes only (the journey test's fake FHIR store, browser, Host and clock) — never the live pilot.

  SP-1 the interstitial names 3 proposals (the fake signs only a press with no interstitial — main's code FAILS here as
       the pilot did: no final Composition) → each Dismiss → reason → Confirm dismiss inside its own row, each dismissal
       read back in the draft by id, the interstitial gone, Sign pressed again, the visit signed: PASS; never Sign anyway
  SP-2 a dismissal that never reaches the draft → sign FAILS on its read-back; Sign is not pressed again
  SP-3 an interstitial with no proposal ("Continue without codes") → sign FAILS naming it; nothing pressed on it
  SP-4 the interstitial still stands after the answers → sign FAILS naming what it names; Sign not pressed again
  SP-5 the interstitial comes back after the second press → sign FAILS; never Sign anyway
  SP-6 no interstitial (the press signs) → one press, no proposal op, no proposals evidence (the J-1 path unchanged)
  SP-7 css_attr escapes a quote and a backslash; note_json reads the draft note, unreadable → {}
  SP-8 the reason leans on the visit transcript's own words (pilot_t1_notes.txt) — a transcript edit that drops them fails
  SP-9 the driver: signstate reads the interstitial, click / fill honour `within`; t2_prompt_check still reads the
       driver's Sign press and now sees "Dismiss" and "Confirm dismiss" among its choices (E-4); "Sign anyway" never is
"""
import base64
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from test_pilot_t1_journey_1 import FakeUi, env, journey, world  # noqa: E402,F401  (env: the fixture)
import pilot_t1 as t1  # noqa: E402

SCRIPTS = HERE.parent / "scripts"
IDS = ["possible sleep apnea", "hyperlipidemia", "obesity"]   # the 73c9ccdc twin's draft (DocumentReference/b20c6267)
SIGN = "Sign and submit →"
WARNING = '[data-testid="sign-icd-warning"]'   # FinalizeBottomBar's interstitial (literal: the fake never reads pilot_t1)
REASON_LABEL = "Reason for dismissing"           # proposal-dismiss-words.json reasonLabel


def set_note(f, proposed, dismissed=()):
    note = {"aiSpans": [{"sectionId": "subjective"}, {"sectionId": "plan"}],
            "plan": [{"anchor": {"code": "I10"}, "content": "<p>Start losartan 25 mg daily; home BP log.</p>"}],
            "proposedProblems": [{"id": i, "label": i, "plan": f"<p>AI text for {i}</p>"} for i in proposed],
            "dismissedProposals": [dict(d) for d in dismissed]}
    data = base64.b64encode(json.dumps(note).encode()).decode()
    f.store["DocumentReference/draft1"]["content"] = [{"attachment": {"contentType": "application/json", "data": data}}]


def row_of(within):
    pre, suf = '[data-testid="sign-proposal-', '"]'
    assert within.startswith(pre) and within.endswith(suf), within
    return within[len(pre):-len(suf)]


class PropUi(FakeUi):
    """FinalizeBottomBar's interstitial: a press on Sign while `open` proposals stand (or `codes`: no diagnosis code)
    shows it and signs nothing; each row's Dismiss opens its reason, Confirm dismiss dismisses (written to the fake
    draft unless `persist` is off); `stays` keeps it up after the answers; `again` brings it back on the second press."""

    def __init__(self, fhir, ids=(), persist=True, stays=False, again=False, codes=False):
        super().__init__()
        self.f, self.open, self.persist, self.stays, self.again, self.codes = fhir, list(ids), persist, stays, again, codes
        self.dismissed, self.reasons, self.opened, self.pressed, self.warning = [], {}, set(), 0, False
        # the final Composition exists only once a press signs (no interstitial), as on the pilot (Encounter/e6bef403)
        self.final = [x for x in fhir.index if x[0] == "Composition" and x[1].get("status") == "final"]
        fhir.index = [x for x in fhir.index if x not in self.final]

    def op(self, cmd, timeout=600):
        o, within = cmd.get("op"), cmd.get("within")
        if o == "signstate":
            self.ops.append(cmd)
            return {"sign": "enabled", "warning": self.warning,
                    "proposals": [{"id": i, "label": i} for i in self.open] if self.warning else [],
                    "force": "Continue without codes" if self.codes else "Sign anyway"}
        if o == "click" and cmd.get("text") == SIGN:
            self.ops.append(cmd)
            self.pressed += 1
            self.warning = self.codes or bool(self.open) or (self.again and self.pressed >= 2)
            if not self.warning:
                self.f.index += [x for x in self.final if x not in self.f.index]
            return {"ok": True}
        if o == "click" and within and cmd.get("text") == "Dismiss":
            self.ops.append(cmd)
            self.opened.add(row_of(within))
            return {"ok": True}
        if o == "fill" and within and cmd.get("label") == REASON_LABEL:
            self.ops.append(cmd)
            assert row_of(within) in self.opened, "the reason box shows only after Dismiss"
            self.reasons[row_of(within)] = cmd["value"]
            return {"ok": True}
        if o == "click" and within and cmd.get("text") == "Confirm dismiss":
            self.ops.append(cmd)
            pid = row_of(within)
            self.open.remove(pid)
            self.dismissed.append({"id": pid, "label": pid, "dismissal": self.reasons[pid]})
            if self.persist:
                set_note(self.f, self.open, self.dismissed)
            if not self.open and not self.stays:
                self.warning = False
            return {"ok": True}
        if o == "waitsel" and cmd.get("sel") == WARNING:
            self.ops.append(cmd)
            return {"error": "TimeoutError: locator.waitFor: Timeout 15000ms exceeded."} if self.warning else {"ok": True}
        return super().op(cmd, timeout)


def idx(ui, pred):
    return [i for i, o in enumerate(ui.ops) if pred(o)]


def forced(ui):
    return [o for o in ui.ops if "force-submit" in str(o.get("sel", "")) or o.get("text") in ("Sign anyway",
                                                                                              "Continue without codes")]


def test_sp1_each_proposal_dismissed_with_a_reason_in_its_row_then_signed(env):
    f = world()
    set_note(f, IDS)
    ui = PropUi(f, IDS)
    r = journey(env, fhir=f, ui=ui)
    assert r["outcome"] == "PASS", r["steps"]
    presses = idx(ui, lambda o: o.get("text") == SIGN)
    assert len(presses) == 2
    for pid in IDS:
        row = f'[data-testid="sign-proposal-{pid}"]'
        d = idx(ui, lambda o: o.get("text") == "Dismiss" and o.get("within") == row)
        fl = idx(ui, lambda o: o.get("op") == "fill" and o.get("within") == row)
        c = idx(ui, lambda o: o.get("text") == "Confirm dismiss" and o.get("within") == row)
        assert len(d) == len(fl) == len(c) == 1 and presses[0] < d[0] < fl[0] < c[0] < presses[1], pid
        assert ui.ops[fl[0]]["value"] == t1.PROPOSAL_DISMISS_REASON and ui.ops[fl[0]]["exact"] is True
    hidden = idx(ui, lambda o: o.get("op") == "waitsel" and o.get("sel") == WARNING
                 and o.get("state") == "hidden")
    assert len(hidden) == 1 and hidden[0] < presses[1]
    ev = r["steps"][t1.STEPS.index("sign")]["evidence"]
    assert ev["proposals"].startswith("3 proposed problem(s) dismissed at the Sign step") and "obesity" in ev["proposals"]
    assert "DocumentReference/draft1" in ev["read"] and ev["signed"] == "Composition/comp1f"
    note = t1.note_json(f.store["DocumentReference/draft1"])
    assert note["proposedProblems"] == [] and {p["dismissal"] for p in note["dismissedProposals"]} == {
        t1.PROPOSAL_DISMISS_REASON}
    assert not forced(ui)


def test_sp2_a_dismissal_that_never_reaches_the_draft_fails_sign(env):
    f = world()
    set_note(f, IDS)
    ui = PropUi(f, IDS, persist=False)
    r = journey(env, fhir=f, ui=ui)
    sign = r["steps"][t1.STEPS.index("sign")]
    assert r["outcome"] == "FAIL" and sign["outcome"] == "FAIL", r["steps"]
    assert sign["error"].startswith("read-back: each answered proposal (possible sleep apnea, hyperlipidemia, obesity) "
                                    "dismissed with T1's reason") and "not found within 60 s" in sign["error"]
    assert len(idx(ui, lambda o: o.get("text") == SIGN)) == 1 and not forced(ui)
    assert r["steps"][t1.STEPS.index("baseline")]["outcome"] == "SKIPPED"


def test_sp3_an_interstitial_with_no_proposal_fails_naming_it(env):
    ui = PropUi(world(), codes=True)
    r = journey(env, ui=ui)
    sign = r["steps"][t1.STEPS.index("sign")]
    assert sign["outcome"] == "FAIL", r["steps"]
    assert "sign-icd-warning" in sign["error"] and "“Continue without codes”" in sign["error"]
    assert "not signed" in sign["error"]
    assert not idx(ui, lambda o: o.get("within")) and len(idx(ui, lambda o: o.get("text") == SIGN)) == 1
    assert not forced(ui)


def test_sp4_an_interstitial_that_stays_after_the_answers_fails(env):
    f = world()
    set_note(f, IDS[:1])
    ui = PropUi(f, IDS[:1], stays=True)
    r = journey(env, fhir=f, ui=ui)
    sign = r["steps"][t1.STEPS.index("sign")]
    assert sign["outcome"] == "FAIL", r["steps"]
    assert "still stands 15 s after T1 dismissed possible sleep apnea" in sign["error"]
    assert "never presses “Sign anyway”" in sign["error"]
    assert len(idx(ui, lambda o: o.get("text") == SIGN)) == 1 and not forced(ui)


def test_sp5_an_interstitial_that_comes_back_fails(env):
    f = world()
    set_note(f, IDS[1:2])
    ui = PropUi(f, IDS[1:2], again=True)
    r = journey(env, fhir=f, ui=ui)
    sign = r["steps"][t1.STEPS.index("sign")]
    assert sign["outcome"] == "FAIL", r["steps"]
    assert "again after T1 dismissed hyperlipidemia" in sign["error"] and "not signed" in sign["error"]
    assert len(idx(ui, lambda o: o.get("text") == SIGN)) == 2 and not forced(ui)


def test_sp6_no_interstitial_one_press_no_proposal_ops(env):
    ui = FakeUi()
    r = journey(env, ui=ui)
    assert r["outcome"] == "PASS", r["steps"]
    assert len(idx(ui, lambda o: o.get("text") == SIGN)) == 1
    assert not idx(ui, lambda o: o.get("within") or o.get("sel") == WARNING)
    assert "proposals" not in r["steps"][t1.STEPS.index("sign")]["evidence"]


def test_sp7_css_attr_and_note_json():
    assert t1.css_attr('a "b" c\\d') == 'a \\"b\\" c\\\\d'
    assert t1.css_attr("possible sleep apnea") == "possible sleep apnea"
    assert t1.SIGN_WARNING_SEL == WARNING and t1.PROPOSAL_REASON_LABEL == REASON_LABEL
    f = world()
    set_note(f, ["x"])
    assert t1.note_json(f.store["DocumentReference/draft1"])["proposedProblems"][0]["id"] == "x"
    assert t1.note_json({"content": [{"attachment": {"data": "not base64 json"}}]}) == {}
    assert t1.note_ai(f.store["DocumentReference/draft1"]) == {"spans": 2, "sections": ["plan", "subjective"], "plan": True}


def test_sp8_the_reason_leans_on_the_visit_transcript():
    notes = (SCRIPTS / "pilot_t1_notes.txt").read_text(encoding="utf-8")
    assert ("I'll go through the plan with you on screen, the baseline tests, the blood pressure options we talked "
            "about, and the sleep question, and we'll decide the next steps together.") in notes
    assert "We'll look at the full picture once we have the baseline" in notes
    assert "plan review" in t1.PROPOSAL_DISMISS_REASON and "decide with the patient" in t1.PROPOSAL_DISMISS_REASON


def test_sp9_driver_reads_the_interstitial_and_scopes_ops_and_the_prompt_check_sees_the_choices():
    mjs = (SCRIPTS / "pilot_t1_driver.mjs").read_text(encoding="utf-8")
    for s in ("warning: !!q('[data-testid=\"sign-icd-warning\"]')",
              "[data-testid=\"sign-proposals\"] [data-testid^=\"sign-proposal-\"]:not(button)",
              "force: txt(q('[data-testid=\"force-submit-btn\"]'))",
              "const scope = c.within ? page.locator(c.within).first() : page;",
              "(c.within ? page.locator(c.within).first() : page).getByLabel(c.label"):
        assert s in mjs, s
    sys.path.insert(0, str(SCRIPTS))
    import t2_prompt_check as pc
    driver, why = pc.driver_choices(SCRIPTS / "pilot_t1.py", SCRIPTS / "pilot_t1_driver.mjs")
    assert driver is not None, why
    assert driver.sign == SIGN and driver.review == ["Confirm", "Remove", "Dismiss"]
    assert "confirm dismiss" in driver.choices and "dismiss" in driver.choices
    assert "sign anyway" not in driver.choices and "continue without codes" not in driver.choices
