"""[T2-WALK-1] George 2026-12-22 13:12 ET (S7-CORE-93): the walk a prompt's author runs on a twin, minutes not a rehearsal.

  K-1  who may be walked on: the prompt's own patient, a patient of Dr K's, no run tag, another provider, a provider that is
       no synthetic clinician, another chart, no visit that is still to start: refused before a browser opens
  K-2  the walk finds each step by the prompt's own words; what is not there is recorded with what the screen offers
  K-3  a page of another patient stops it; on a settings page nothing is pressed or filled
  K-4  main: the proof and its lines land in the prompt and the checker takes them; a second walk replaces the first's lines
  K-5  main refuses the frozen pilot, any other app, a FILL IN, another build — no browser is opened
  K-6  the driver's `control` op is there, finds without acting when asked to look, and T1's own ops are as they were
A stand-in browser and the copied records of 2026-12-22; no app, no store, no network.
"""
import copy
import json
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from t2_records import (BIRKELAND, BIRKELAND_VISIT, DEV_BUILD, FIX, ROOT, Records, judge, refusals, t2)  # noqa: E402
import t2_walk as w  # noqa: E402

REAL = json.loads(next(iter(sorted(FIX.glob("dev-507b5bbc.*.walk.json")))).read_text(encoding="utf-8"))
TWIN, TWIN_VISIT = REAL["twin"], REAL["encounter"]
PROMPT = ('# T\n\n## BUILD CHECK\n- build: %s\n- login: sit-chen-park@spectricom.local\n- fact: %s name.0.family = "Birkeland"\n'
          '- fact: %s status = "planned"\n\n=====\nA1. Open Birkeland\'s visit and press "Start visit". In the "Assessment & '
          'Plan" box type: Go on. Pick the first diagnosis it offers. If it asks, press "Dismiss".\nPASS*: it opens.\nREPORT\n'
          '=====\n' % (DEV_BUILD, BIRKELAND, BIRKELAND_VISIT))
ITEMS = [{"op": "goto", "path": "/Patient/{twin}/encounter/{visit}"}, {"step": "A1 Start visit"},
         {"step": "A1 Assessment & Plan", "value": "Go on"}, {"step": "A1 the first diagnosis it offers", "sel": ".offer"},
         {"step": "A1 Dismiss", "if_shown": True}]


@pytest.fixture
def dev():
    return Records("dev-records.json")


def entries(text=PROMPT):
    return t2.parse_entries(t2.split_prompt(text)[0])[0]


class Browser:
    """Answers the driver's ops: `screen` = the names it has, `offers` = whether .offer matches anything."""

    def __init__(self, screen=("Start visit", "Assessment & Plan"), offers=True, page=None, blocked=()):
        self.blocked, self.held = list(blocked), []
        self.screen, self.offers, self.page = screen, offers, page or "/Patient/%s/encounter/x" % TWIN.split("/")[1]
        self.done, self.stopped = [], False

    def op(self, cmd):
        if cmd["op"] == "onlypatient":
            self.held.append(cmd["id"])
            return {"ok": True}
        if cmd["op"] == "blocked":
            return {"b": self.blocked}
        self.done.append(cmd)
        url = "http://localhost:3004" + self.page
        if cmd["op"] != "control":
            return {"url": url}
        hit = self.offers if cmd["sel"] else next((n for n in cmd["names"] if n in self.screen), None)
        if not hit:
            return {"found": False, "seen": list(self.screen), "url": url}
        return {"found": True, "control": "button", "on_screen": hit if isinstance(hit, str) else "E78.00", "url": url,
                "done": not cmd["look"]}

    def stop(self):
        self.stopped = True


def who():
    return {"twin": TWIN, "twin_of": BIRKELAND, "encounter": TWIN_VISIT, "encounter_of": BIRKELAND_VISIT}


def do(browser, items=ITEMS, text=PROMPT):
    return w.walk(w.steps_for(t2.split_prompt(text)[1], entries(text), BIRKELAND), copy.deepcopy(items), who(), browser.op)


class TestK1Twin:
    def test_the_real_twin_is_taken(self, dev):
        got = w.judge_twin(dev, entries(), TWIN)
        assert {k: got[k] for k in who()} == who()

    def test_the_patient_of_the_prompt_is_not(self, dev):
        with pytest.raises(w.Refused, match="a patient of the prompt, not a twin"):
            w.judge_twin(dev, entries(), BIRKELAND)

    @pytest.mark.parametrize("ref", ["Practitioner/824403cc-1111", "Practitioner/39cfb6a7-3ef5-4ca3-ae4d-5e033206679e",
                                     "Practitioner/ab0def82-1111"])
    def test_a_patient_of_dr_k_is_never_walked_on(self, dev, ref):
        dev.data[TWIN]["generalPractitioner"] = [{"reference": ref}]
        with pytest.raises(w.Refused, match="never walked on"):
            w.judge_twin(dev, entries(), TWIN)

    def test_no_run_tag_another_provider_no_synthetic_clinician(self, dev):
        gp = t2.owners_of(dev.data[TWIN])[0]
        tag, dev.data[TWIN]["meta"] = dev.data[TWIN]["meta"], {}
        with pytest.raises(w.Refused, match="no synthetic run tag"):
            w.judge_twin(dev, entries(), TWIN)
        dev.data[TWIN]["meta"] = tag
        dev.data[gp]["identifier"] = []
        with pytest.raises(w.Refused, match="not a synthetic clinician"):
            w.judge_twin(dev, entries(), TWIN)
        dev.data[TWIN]["generalPractitioner"] = [{"reference": "Practitioner/other"}]
        with pytest.raises(w.Refused, match="has the provider"):
            w.judge_twin(dev, entries(), TWIN)

    def test_another_chart(self, dev):
        k = next(k for k, r in dev.data.items() if r["resourceType"] == "Observation" and "RDW" in t2.record_names(r)
                 and r["subject"]["reference"] == TWIN)
        del dev.data[k]
        with pytest.raises(w.Refused, match=r"results — only the patient has \['rdw'\]"):
            w.judge_twin(dev, entries(), TWIN)

    def test_a_visit_that_has_started_or_has_no_reason(self, dev):
        dev.data[TWIN_VISIT]["status"] = "in-progress"
        with pytest.raises(w.Refused, match="has no planned visit like"):
            w.judge_twin(dev, entries(), TWIN)
        dev.data[TWIN_VISIT].update(status="planned", reasonCode=[])
        with pytest.raises(w.Refused, match="has no planned visit like"):
            w.judge_twin(dev, entries(), TWIN)


class TestK2Walk:
    def test_each_step_is_looked_for_by_the_prompts_words(self):
        b = Browser(screen=("Start visit", "Assessment & Plan"))
        got = do(b)
        assert [(r["name"], r["found"], bool(r.get("not_shown"))) for r in got] == [
            ("Start visit", True, False), ("Assessment & Plan", True, False), ("the first diagnosis it offers", True, False),
            ("Dismiss", False, True)]
        asked = [c for c in b.done if c["op"] == "control"]
        assert asked[1]["kind"] == "type" and asked[1]["names"] == ["Assessment & Plan"] and asked[1]["value"] == "Go on"
        assert b.done[0]["path"] == "/Patient/%s/encounter/%s" % (TWIN.split("/")[1], TWIN_VISIT.split("/")[1])

    def test_the_two_failures_of_1222(self):
        text = PROMPT.replace("Assessment & Plan", "General plan")
        items = [dict(i, step="A1 General plan") if i.get("step") == "A1 Assessment & Plan" else i for i in ITEMS]
        got = do(Browser(offers=False), items, text)
        box, pick = got[1], got[2]
        assert not box["found"] and box["why"] == "not on the screen" and "Assessment & Plan" in box["seen"]
        assert not pick["found"] and pick["why"] == "nothing is offered there"

    def test_a_step_the_prompt_does_not_have_and_words_without_a_place(self):
        with pytest.raises(w.Refused, match="is no step of the prompt"):
            do(Browser(), [{"step": "A1 Sign and submit"}])
        with pytest.raises(w.Refused, match='give its "sel" or "names"'):
            do(Browser(), [{"step": "A1 the first diagnosis it offers"}])

    def test_the_plan_holds_every_step_in_order(self):
        plan = w.plan(t2.prompt_steps(t2.split_prompt(PROMPT)[1]))
        assert [i.get("step") for i in plan[1:]] == [i["step"] for i in ITEMS[1:]]
        assert plan[3]["sel"] == "FILL IN" and plan[4]["if_shown"] is True


class TestK3Guards:
    def test_another_patients_page_stops_it(self):
        b = Browser(page="/Patient/11111111-2222-3333-4444-555555555555")
        with pytest.raises(w.Refused, match="another patient's page"):
            do(b)
        assert len(b.done) == 1, "nothing after the page was seen"
        with pytest.raises(w.Refused, match="a goto to another patient's page"):
            do(Browser(), [{"op": "goto", "path": "/Patient/11111111-2222-3333-4444-555555555555"}])

    def test_on_a_settings_page_controls_are_only_looked_at(self):
        b = Browser(page="/admin/clinical")
        got = do(b, ITEMS[:2] + [{"op": "click", "role": "tab", "text": "Cadence"}])
        assert got[0]["found"] and got[0]["pressed"] is False and b.done[2]["look"] is True
        for op in ({"op": "click", "text": "Save cadence"}, {"op": "clicktext", "text": "Clear"},
                   {"op": "fill", "label": "Label", "value": "x"}, {"op": "press", "key": "Enter"}):
            with pytest.raises(w.Refused, match="it would change the practice"):
                do(Browser(page="/admin/clinical"), [ITEMS[0], op])

    def test_the_browser_is_held_to_the_twin_and_a_stopped_write_ends_the_walk(self):
        b = Browser()
        do(b)
        assert b.held == [TWIN.split("/")[1]]
        with pytest.raises(w.Refused, match="a step wrote on another patient"):
            do(Browser(blocked=["PUT /fhir/R4/Task/x names Patient/11111111-2222-3333-4444-555555555555"]))

    def test_the_walk_signs_in_itself(self):
        with pytest.raises(w.Refused, match="signs in itself"):
            do(Browser(), [{"op": "uilogin", "path": "/signin", "email": "x@y.z"}])


def files(tmp_path, items=ITEMS, text=PROMPT):
    p, s = tmp_path / "prompt.md", tmp_path / "steps.json"
    p.write_text(text, encoding="utf-8")
    s.write_text(json.dumps(items), encoding="utf-8")
    return p, [str(p), "--twin", TWIN, "--steps", str(s)]


class TestK4Main:
    def test_the_proof_is_what_the_checker_takes(self, dev, tmp_path, capsys):
        p, argv = files(tmp_path)
        b = Browser()
        assert w.main(argv, store=dev, browser=lambda *a: b, build=lambda app: DEV_BUILD) == 0
        assert b.stopped and "WALKED — 4 of 4" in capsys.readouterr().out
        text = p.read_text(encoding="utf-8")
        assert text.count("- walk-proof: ") == 1 and text.count("- walked: ") == 4 and text.endswith("REPORT\n=====\n")
        _, lines = judge(None, dev, DEV_BUILD, text=text, base=tmp_path)
        assert any(ln.startswith("✅ steps — 4") for ln in lines), lines
        assert w.main(argv, store=dev, browser=lambda *a: Browser(), build=lambda app: DEV_BUILD) == 0
        again = p.read_text(encoding="utf-8")
        assert again.count("- walk-proof: ") == 1 and again.count("- walked: ") == 4, "a second walk replaces the first"

    def test_a_step_not_found_is_exit_1_and_the_checker_refuses_it(self, dev, tmp_path, capsys):
        p, argv = files(tmp_path)
        assert w.main(argv, store=dev, browser=lambda *a: Browser(offers=False), build=lambda app: DEV_BUILD) == 1
        assert "not proved: A1 choose \"the first diagnosis it offers\"" in capsys.readouterr().out
        code, lines = judge(None, dev, DEV_BUILD, text=p.read_text(encoding="utf-8"), base=tmp_path)
        assert code == 1 and refusals(lines, "the first diagnosis it offers", "nothing is offered there")


class TestK5Refused:
    def refused(self, argv, dev, capsys, why, build=DEV_BUILD):
        def never(*a):
            raise AssertionError("a browser was opened")
        assert w.main(argv, store=dev, browser=never, build=lambda app: build) == 2
        assert why in capsys.readouterr().out

    def test_the_frozen_pilot(self, dev, tmp_path, capsys, monkeypatch):
        (tmp_path / "FREEZE-PILOT").write_text("")
        monkeypatch.setattr(w, "FREEZE_PILOT", str(tmp_path / "FREEZE-PILOT"))
        self.refused(files(tmp_path)[1] + ["--app", "http://localhost:3006"], dev, capsys, "the pilot is frozen")

    def test_any_other_app_a_fill_in_and_another_build(self, dev, tmp_path, capsys):
        self.refused(files(tmp_path)[1] + ["--app", "http://localhost:3002"], dev, capsys, "is neither")
        self.refused(files(tmp_path)[1], dev, capsys, "serves 000000000000", build="0" * 40)
        self.refused(files(tmp_path, w.plan(t2.prompt_steps(t2.split_prompt(PROMPT)[1])))[1], dev, capsys, "still has a FILL IN")

    def test_dr_ks_patient(self, dev, tmp_path, capsys):
        dev.data[TWIN]["generalPractitioner"] = [{"reference": "Practitioner/824403cc-1111"}]
        self.refused(files(tmp_path)[1], dev, capsys, "never walked on")


def test_k6_the_driver_op():
    src = (ROOT / "scripts" / "pilot_t1_driver.mjs").read_text(encoding="utf-8")
    body = src.split("case 'control': {", 1)[1].split("\n    case ", 1)[0]
    look = body.index("if (!r.found || c.look) return r;")
    assert all(body.index(act) > look for act in (".fill(", ".selectOption(", ".check(", ".click(")), "looking never acts"
    hold = src.split("case 'onlypatient': {", 1)[1].split("\n    case ", 1)[0]
    assert "route.abort()" in hold and hold.index("if (!other || read) return route.fallback();") < hold.index("route.abort()")
    assert set(re.findall(r"case '(\w+)'", src)) >= {"click", "clicktext", "fill", "select", "check", "decide", "confirmloop",
                                                     "signstate", "look", "errors", "control"}
    d, why = t2.driver_choices()
    assert d is not None and d.review == ["Confirm", "Remove", "Dismiss"], why
