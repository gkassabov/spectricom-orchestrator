"""[T2-PROMPT-WALKED-1] George 2026-12-22 13:12 ET (S7-CORE-93): the two tester prompts of 12-22 told the tester to type in a
"General plan" box that a visit with a booked reason does not have, and to pick a diagnosis where none was offered. The words
were in the build; nobody had looked at the screen. A step now needs a walk (scripts/t2_walk.py) on a twin of the patient.

  W-1  both prompts as they were sent are refused: "General plan" (with the visit's booked reason), the diagnosis pick
  W-2  with the real walk of the :3004 prompt (2026-12-22, twin of Birkeland) the refusal says what the screen offers instead
  W-3  which words of a prompt are steps, and which are not
  W-4  a proof of another build, changed after the walk, on no twin, another provider, visit type or reason, or a patient of
       Dr K's: refused
  W-5  a step walked on the twin is clean; one left out, or done once where the check asks twice, is not; "not shown" counts
       only for an "if …" step
  W-6  a walked line covers no label
"""
import hashlib
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from t2_records import (BIRKELAND, BIRKELAND_VISIT, DEV_BUILD, DEV_PROMPT, FIX, PILOT_BUILD, PILOT_PROMPT, Records,  # noqa: E402
                        judge, refusals, t2)

REAL_WALK = next(iter(sorted(FIX.glob("dev-507b5bbc.*.walk.json"))))
REAL = json.loads(REAL_WALK.read_text(encoding="utf-8"))
SMALL = ('# T\n\n## BUILD CHECK\n- fact: %s name.0.family = "Birkeland"\n- fact: %s status = "planned"\n%s\n=====\n'
         'A1. Open Birkeland\'s visit and press "Start visit". In the "Assessment & Plan" box type: Go on. If it asks, press '
         '"Dismiss".\nPASS*: it opens.\nREPORT\n=====\n')


@pytest.fixture
def dev():
    return Records("dev-records.json")


def step(name, kind="press", found=True, **more):
    return {"check": "A1", "name": name, "kind": kind, "found": found, "control": "button", "on_screen": name,
            "path": "/x", **more}


GOOD = [step("Start visit"), step("Assessment & Plan", "type"), step("Dismiss")]


def small(tmp_path, steps=GOOD, body=SMALL, said=None, sha=None, **over):
    """A small prompt with a proof beside it: (its text, its folder)."""
    proof = {**{k: REAL[k] for k in ("schema", "build", "twin", "twin_of", "encounter", "encounter_of")}, "steps": steps, **over}
    raw = json.dumps(proof).encode()
    (tmp_path / "p.walk.json").write_bytes(raw)
    lines = ["- walk-proof: p.walk.json %s" % (sha or hashlib.sha256(raw).hexdigest())]
    lines += ['- walked: A1 %s "%s" — seen' % (s["kind"], s["name"]) for s in (steps if said is None else said)
              if s["found"] or s.get("not_shown")]
    return body % (BIRKELAND, BIRKELAND_VISIT, "\n".join(lines)), tmp_path


def run(store, text, base):
    return judge(None, store, DEV_BUILD, text=text, base=base)


class TestW1AsSent:
    def test_the_3004_prompt_is_refused_naming_the_wrong_box_and_the_booked_reason(self, dev):
        code, lines = judge(DEV_PROMPT, dev, DEV_BUILD)
        assert code == 1 and refusals(lines, "no walk — run scripts/t2_walk.py")
        bad = refusals(lines, 'step A5 type "General plan"', "not walked")
        assert len(bad) == 1 and 'has the booked reason "Longevity review: baseline results and plan"' in bad[0], bad
        assert refusals(lines, "number 3.28", "reads hs-CRP 1.21")

    def test_the_pilot_prompt_is_refused_naming_the_box_and_the_diagnosis_pick(self):
        code, lines = judge(PILOT_PROMPT, Records("pilot-records.json"), PILOT_BUILD)
        assert code == 1
        assert refusals(lines, 'step A1 choose "the first diagnosis it offers', "not walked"), lines
        bad = refusals(lines, 'step B3 type "Plan" | "General plan"', "not walked", "has the booked reason")
        assert len(bad) == 1, lines


class TestW2TheRealWalk:
    def test_the_walk_of_the_prompt_as_sent_says_what_the_screen_offers(self, dev):
        text = DEV_PROMPT.read_text(encoding="utf-8").rstrip("\n") + "\n- walk-proof: %s %s\n" % (
            REAL_WALK.name, hashlib.sha256(REAL_WALK.read_bytes()).hexdigest())
        code, lines = judge(DEV_PROMPT, dev, DEV_BUILD, text=text)
        assert code == 1 and any(ln.startswith("✅ walk-proof " + REAL_WALK.name) for ln in lines), lines
        bad = refusals(lines, 'step A5 type "General plan"', "the walk did NOT find it", '"Assessment & Plan"')
        assert len(bad) == 1, refusals(lines, "General plan")


class TestW3Steps:
    def names(self, text):
        return [(s["check"], s["kind"], s["names"][0], s["if"], s["times"]) for s in t2.prompt_steps(text)]

    def test_press_choose_and_type(self):
        assert self.names('A1. Press "Go". In the row "Notes" type: words. Choose "Keep" for a and "Stop" for b, then "Done".') \
            == [("A1", "press", "Go", False, 1), ("A1", "type", "Notes", False, 1), ("A1", "choose", "Keep", False, 1),
                ("A1", "choose", "Stop", False, 1), ("A1", "press", "Done", False, 1)]

    def test_a_step_in_words_only_and_a_box_set_by_equals(self):
        got = self.names('A1. Press "Add" and pick the first diagnosis it offers. "Mode" = "Once".')
        assert [g[2] for g in got] == ["Add", "the first diagnosis it offers", "Mode"]

    def test_never_press_and_the_pass_line_in_words_are_no_steps(self):
        assert self.names('RULES\n- Never press "Sign anyway".\nA1. Do not press "prev". Quote the button before you press.\n'
                          'PASS*: you quote the button you press. FAIL: a click does nothing.\n') == []

    def test_the_sign_in_and_the_address_are_no_steps(self):
        assert self.names("Click the email box and TYPE a@b.local. In the address bar type http://localhost:3004/x.") == []

    def test_an_if_step_is_conditional_and_a_repeat_is_counted(self):
        got = self.names('A1. Press "Dismiss". Press "Dismiss" again. If a panel shows, press "Close".')
        assert got == [("A1", "press", "Dismiss", False, 2), ("A1", "press", "Close", True, 0)]

    def test_the_boxes_of_an_either_or(self):
        s = t2.prompt_steps('B3. In the box "Plan" (if there is no such box, the "General plan" box) type: words.')
        assert s[0]["names"] == ["Plan", "General plan"] and s[0]["if"] is False


class TestW4Proof:
    def refused(self, store, tmp_path, why, **over):
        code, lines = run(store, *small(tmp_path, **over))
        assert code == 1 and refusals(lines, "walk-proof", why), lines
        assert refusals(lines, "step A1", "not walked"), "a refused proof proves no step"

    def test_an_older_build(self, dev, tmp_path):
        self.refused(dev, tmp_path, "older-build proof", build="0" * 40)

    def test_changed_after_the_walk(self, dev, tmp_path):
        self.refused(dev, tmp_path, "changed after the walk", sha="0" * 64)

    def test_the_patient_himself_is_no_twin(self, dev, tmp_path):
        self.refused(dev, tmp_path, "which is no twin", twin=BIRKELAND)

    def test_a_twin_of_somebody_else(self, dev, tmp_path):
        self.refused(dev, tmp_path, "no patient of this prompt", twin_of="Patient/00000000-0000-0000-0000-000000000000")

    def test_a_patient_of_dr_k(self, dev, tmp_path):
        for ref in ("Practitioner/824403cc-0000", "Practitioner/39cfb6a7-3ef5-4ca3-ae4d-5e033206679e"):
            dev.data[REAL["twin"]]["generalPractitioner"] = [{"reference": ref}]
            self.refused(dev, tmp_path, "never a twin")

    def test_another_provider(self, dev, tmp_path):
        dev.data[REAL["twin"]]["generalPractitioner"] = [{"reference": "Practitioner/other"}]
        self.refused(dev, tmp_path, "has another provider")

    def test_a_visit_without_the_booked_reason(self, dev, tmp_path):
        dev.data[REAL["encounter"]]["reasonCode"] = []
        self.refused(dev, tmp_path, "the twin's visit is")

    def test_no_store_is_not_judged(self, tmp_path):
        code, lines = run(None, *small(tmp_path))
        assert code != 0 and any(ln.startswith("? walk-proof") for ln in lines), lines


class TestW5Steps:
    def test_all_walked_is_ready(self, dev, tmp_path):
        code, lines = run(dev, *small(tmp_path))
        assert not [ln for ln in lines if ln.startswith("❌ step") or "walk" in ln and ln.startswith("❌")], lines
        assert any(ln.startswith("✅ steps — 3, each found on its screen") for ln in lines)

    def test_a_step_left_out(self, dev, tmp_path):
        _, lines = run(dev, *small(tmp_path, steps=GOOD[:1] + GOOD[2:]))
        assert refusals(lines, 'step A1 type "Assessment & Plan"', "not walked")

    def test_a_record_without_its_line_and_a_line_without_its_record(self, dev, tmp_path):
        _, lines = run(dev, *small(tmp_path, said=GOOD[:1]))
        assert refusals(lines, '"Assessment & Plan"', "no `- walked:` line says so")
        _, lines = run(dev, *small(tmp_path, steps=GOOD[:1], said=GOOD))
        assert refusals(lines, '"Assessment & Plan"', "not walked")

    def test_asked_twice_walked_once(self, dev, tmp_path):
        body = SMALL.replace('press "Start visit".', 'press "Start visit". Press "Start visit" again.')
        _, lines = run(dev, *small(tmp_path, body=body))
        assert refusals(lines, "the check asks for it 2 times, the walk did it 1")

    def test_not_shown_counts_for_an_if_step_only(self, dev, tmp_path):
        gone = [GOOD[0], GOOD[1], step("Dismiss", found=False, not_shown=True)]
        _, lines = run(dev, *small(tmp_path, steps=gone))
        assert any(ln.startswith("✅ steps — 3") for ln in lines), lines
        gone = [GOOD[0], step("Assessment & Plan", "type", found=False, not_shown=True), GOOD[2]]
        _, lines = run(dev, *small(tmp_path, steps=gone))
        assert refusals(lines, '"Assessment & Plan"', "did NOT find it")


def test_w6_a_walked_line_covers_no_label(dev, tmp_path):
    _, lines = run(dev, *small(tmp_path))
    assert refusals(lines, "no BUILD CHECK entry covers it", 'quoted "Assessment & Plan"')
