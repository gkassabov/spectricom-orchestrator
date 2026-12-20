"""[PILOT-T1-AI-LINES-REREVIEW-1] scripts/pilot_t1.py step 6 reviews again the AI lines Finalize raises after T1's review.

S7-CORE-91: the refresh to clinical-mp c94588ce (03:48 ET 12-20, twin Patient/8a662e4d) rolled back at sign, 6/10 —
"Sign and submit … stayed disabled 60 s … holds: marks “1 AI line still needs Confirm or Remove · Review the AI lines”;
lines: hold “AI line · Plan · Essential (primary) hypertension”". T1's one review had answered every mark it was shown
(the draft, DocumentReference/ad903cb7: aiLineMarks open 0, resolved 9); its Remove of mark:plan:I10:p2:f1 took only
"using proper technique", leaving "Start home blood-pressure monitoring: two readings in the morning and two in the
evening," — and the NEXT Finalize marked that rest (FinalizePage addNewAiLineMarks(residualAiLineMarks), K9 b), which T1
never went back to. Fakes only (the journey test's fake FHIR store, browser, Host and clock) — never the live pilot.

  RR-1 the 03:48 ET state: the rest's line is raised only by the second Finalize; T1 presses the bar's
       sign-blocker-marks, reviews again (confirmloop), returns to Finalize, answers Enrol / attest, waits for the summary
       again, and Sign is pressed ENABLED once: PASS; the held line is kept in the evidence
  RR-2 a 'marks' hold no review clears: at most AI_LINE_REVIEW_ROUNDS more reviews, then FAIL with the bar's words
       (the 03:48 ET message); Sign never pressed
  RR-3 a 'marks' hold beside a safety hold: never reviewed again — FAIL naming the SAFETY hold first
  RR-4 no hold after the first review: no sign-blocker-marks press, one confirmloop (the J-1 path unchanged)
"""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from test_pilot_t1_journey_1 import FakeUi, env, journey  # noqa: E402,F401  (env: the fixture)
import pilot_t1 as t1  # noqa: E402

SIGN = "Sign and submit →"
SIGN_READY = '[data-testid="encounter-sign-button"]:not([disabled])'
MARKS = '[data-testid="sign-blocker-marks"]'   # FinalizeBottomBar's 'marks' hold button (literal: the fake never reads pilot_t1)
AVS_READY = '[data-testid="finalize-avs-section"] button:has-text("Download visit summary (PDF)")'
HOLD_TEXT = "1 AI line still needs Confirm or Remove · Review the AI lines"
HELD_LINE = {"id": "mark-mark:plan:I10:residual:1x2y3z", "cls": "hold", "text": "AI line · Plan · Essential (primary) hypertension"}
PROPOSED = [{"id": f"proposal-{p}", "cls": "confirm", "text": f"{p} — proposed"}
            for p in ("obesity", "possible sleep apnea", "hyperlipidemia")]


class ResidualUi(FakeUi):
    """FinalizeBottomBar with FinalizePage's own marks: a "Review and finalize" (a Finalize load) after the n-th review
    (confirmloop) raises a line when n is in `raise_on` — the visit step's own Finalize (n = 0) raises none; a confirmloop
    run after a line was raised answers it (unless `sticky`); `safety` adds a C-SSRS hold."""

    def __init__(self, raise_on=(1,), sticky=False, safety=False):
        super().__init__()
        self.raise_on, self.sticky, self.safety = set(raise_on), sticky, safety
        self.reviewed, self.open = 0, 0

    def holds(self):
        h = [{"id": "marks", "text": HOLD_TEXT}] if self.open else []
        return h + ([{"id": "cssrs", "text": "C-SSRS assessment"}] if self.safety else [])

    def op(self, cmd, timeout=600):
        o = cmd.get("op")
        if o == "click" and cmd.get("text") == "Review and finalize":
            self.ops.append(cmd)
            if self.reviewed in self.raise_on:
                self.open = 1
            return {"ok": True}
        if o == "confirmloop":
            self.ops.append(cmd)
            self.reviewed += 1
            n = self.open
            if not self.sticky:
                self.open = 0
            return {"ok": True, "pressed": 9 if self.reviewed == 1 else n}
        if o == "signstate":
            self.ops.append(cmd)
            holds = self.holds()
            return {"sign": "disabled" if holds else "enabled", "held": "", "blockers": holds,
                    "checks": ([HELD_LINE] if self.open else []) + PROPOSED, "flags": [], "checkAck": None,
                    "attest": "checked", "restore": False}
        if o == "waitsel" and cmd.get("sel") == SIGN_READY:
            self.ops.append(cmd)
            return {"error": "TimeoutError: locator.waitFor: Timeout 60000ms exceeded."} if self.holds() else {"ok": True}
        if o == "click" and cmd.get("text") == SIGN and self.holds():
            self.ops.append(cmd)
            return {"error": "TimeoutError: locator.click: Timeout 15000ms exceeded."}
        return super().op(cmd, timeout)


def idx(ui, pred):
    return [i for i, o in enumerate(ui.ops) if pred(o)]


def test_rr1_the_line_finalize_raised_after_the_review_is_reviewed_again_then_signed(env):
    ui = ResidualUi(raise_on=(1,))
    r = journey(env, ui=ui)
    assert r["outcome"] == "PASS", r["steps"]
    loops = idx(ui, lambda o: o.get("op") == "confirmloop")
    fin = [i for i in idx(ui, lambda o: o.get("text") == "Review and finalize") if i > loops[0]]   # not the visit step's
    marks = idx(ui, lambda o: o.get("op") == "click" and o.get("sel") == MARKS)
    avs = idx(ui, lambda o: o.get("op") == "waitsel" and o.get("sel") == AVS_READY)
    sign = idx(ui, lambda o: o.get("text") == SIGN)
    assert len(loops) == 2 and len(fin) == 2 and len(marks) == 1 and len(sign) == 1
    assert loops[0] < fin[0] < marks[0] < loops[1] < fin[1] < avs[-1] < sign[0]
    assert len(avs) == 2
    ev = r["steps"][t1.STEPS.index("sign")]["evidence"]
    assert "“AI line · Plan · Essential (primary) hypertension”" in ev["ai_lines_again"]
    assert "obesity — proposed" not in ev["ai_lines_again"]
    assert ev["ai_lines"].startswith("9 pressed")


def test_rr2_a_marks_hold_no_review_clears_fails_after_the_bounded_rounds_with_the_bar_words(env):
    ui = ResidualUi(raise_on=(1,), sticky=True)
    r = journey(env, ui=ui)
    sign = r["steps"][t1.STEPS.index("sign")]
    assert sign["outcome"] == "FAIL", r["steps"]
    assert len(idx(ui, lambda o: o.get("op") == "click" and o.get("sel") == MARKS)) == t1.AI_LINE_REVIEW_ROUNDS
    assert len(idx(ui, lambda o: o.get("op") == "confirmloop")) == 1 + t1.AI_LINE_REVIEW_ROUNDS
    err = sign["error"]
    assert f"marks “{HOLD_TEXT}”" in err and "hold “AI line · Plan · Essential (primary) hypertension”" in err
    assert "stayed disabled" in err and not err.startswith("SAFETY")
    assert not idx(ui, lambda o: o.get("text") == SIGN)


def test_rr3_a_marks_hold_beside_a_safety_hold_is_never_reviewed_again(env):
    ui = ResidualUi(raise_on=(1,), safety=True)
    r = journey(env, ui=ui)
    sign = r["steps"][t1.STEPS.index("sign")]
    assert sign["outcome"] == "FAIL" and sign["error"].startswith("SAFETY hold(s) T1 never clears: C-SSRS"), r["steps"]
    assert not idx(ui, lambda o: o.get("op") == "click" and o.get("sel") == MARKS)
    assert len(idx(ui, lambda o: o.get("op") == "confirmloop")) == 1
    assert not idx(ui, lambda o: o.get("text") == SIGN)


def test_rr4_no_line_after_the_review_one_loop_no_blocker_press(env):
    ui = ResidualUi(raise_on=())
    r = journey(env, ui=ui)
    assert r["outcome"] == "PASS", r["steps"]
    assert not idx(ui, lambda o: o.get("op") == "click" and o.get("sel") == MARKS)
    assert len(idx(ui, lambda o: o.get("op") == "confirmloop")) == 1
    assert "ai_lines_again" not in r["steps"][t1.STEPS.index("sign")]["evidence"]
