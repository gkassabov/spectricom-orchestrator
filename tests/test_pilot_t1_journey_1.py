"""[PILOT-T1-JOURNEY-1] scripts/pilot_t1.py — the scripted T1 journey on the refreshed SYNTHETIC pilot at 1008 px,
each step read back by resource id; a PASS/FAIL report file + one summary line; anything but PASS makes pilot_refresh
roll the pilot back. Fakes only (a fake browser driver, a fake FHIR store, a fake Host for the l-enrol CLI and psql,
a fake clock) and tmp_path state — never the live pilot, its Medplum, its database or a real browser.

  J-1  the whole journey PASSES 10/10: every step's resources read back by id; report .md + .json; one summary line
  J-2  a read-back that never finds its resource (no booked Appointment) → booking FAIL, later steps SKIPPED, FAIL
  J-3  a required UI op that errors (Sign and submit) → sign FAIL with the op's words
  J-4  an optional UI op that errors (the portal tour's Skip) does not fail its step
  J-5  Dr K's live account as owner → twin FAIL before any l-enrol call or database write
  J-6  the password copy refuses a User outside the pilot project — no update statement is run
  J-7  the driver does not start → ERROR, every step SKIPPED
  J-8  the synth password is read from the T2 driver unit's env and appears in no report or log line
  J-9  pilot_refresh's post-switch check is this journey; an exception in it is ERROR (never PASS)
  J-10 a twin name already on the pilot is passed over for the next free one
"""
import base64
import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import pilot_refresh as pr  # noqa: E402
import pilot_t1 as t1  # noqa: E402

SHA = "b" * 40
PID = "11111111-1111-4111-8111-111111111111"
UID = "22222222-2222-4222-8222-222222222222"
PROJECT = "fac84705-a345-4d61-91fb-4cea7cc4b2b5"
NEW = "2999-01-01T00:00:00.000Z"
PW = "synth-pw-never-printed"
INSTRUCTION = "http://terminology.hl7.org/CodeSystem/communication-category|instruction"   # G-1317-1
SUMMARY_TEXT = "Hi Neil, thanks for coming in today. Your blood pressure was 142/90; we start losartan 25 mg daily."


class FakeFhir:
    def __init__(self):
        self.store, self.index, self.gets = {}, [], []

    def add(self, rtype, rid, res, **match):
        res = {"resourceType": rtype, "id": rid, "meta": {"lastUpdated": NEW, **res.pop("meta", {})}, **res}
        self.store[f"{rtype}/{rid}"] = res
        self.index.append((rtype, match, res))

    def get(self, ref):
        self.gets.append(ref)
        if ref not in self.store:
            raise t1.StepFail(f"GET {ref} → HTTP 404")
        return json.loads(json.dumps(self.store[ref]))

    def search(self, rtype, **params):
        want = {k: v for k, v in params.items() if not k.startswith("_") or k == "_tag"}
        return [json.loads(json.dumps(r)) for t, m, r in self.index
                if t == rtype and all(m.get(k) == v for k, v in want.items())]

    def token(self):
        return "tok"


def note_attachment(spans=("subjective", "plan"), plan="<p>Start losartan 25 mg daily; home BP log.</p>"):
    """G-1316-1: an encounter-draft-v2 attachment as the app writes it (base64 JSON), with these AI spans and Plan text."""
    note = {"aiSpans": [{"sectionId": s} for s in spans], "plan": [{"anchor": {"code": "I10"}, "content": plan}]}
    return {"attachment": {"contentType": "application/json", "data": base64.b64encode(json.dumps(note).encode()).decode()}}


def world(given="Neil", family="Hartwell"):
    f = FakeFhir()
    P = f"Patient/{PID}"
    f.add("Patient", PID, {"name": [{"given": [given], "family": family}],
                           "meta": {"tag": [{"code": "t1auto-1796700000000"}]}})
    f.add("Communication", "req1", {"payload": [{"contentString": t1.REQUEST_TEXT}]}, subject=P)
    f.add("Communication", "times1", {"payload": [{"contentString": "1) Tue, Dec 8, 8:00 AM  2) Tue, Dec 8, 8:30 AM\n"
                                                                    "Tap a time that works for you."}]},
          part_of="Communication/req1")
    f.add("Communication", "pick1", {"payload": [{"contentString": "I'd like Tue, Dec 8, 8:00 AM."}]},
          part_of="Communication/req1")
    f.add("Task", "task1", {"status": "completed", "description": "AI draft — review: Schedule — patient chose Tue"},
          based_on="Communication/req1")
    f.add("Appointment", "appt1", {"status": "booked", "appointmentType": {"coding": [{"code": "longevity-initial"}]}},
          patient=P)
    for i in range(3):
        f.add("QuestionnaireResponse", f"qr{i}", {"status": "completed"}, subject=P)
    f.add("Encounter", "enc1", {"status": "finished", "appointment": [{"reference": "Appointment/appt1"}],
                                "type": [{"coding": [{"code": "longevity-initial"}]}]}, patient=P)
    f.add("Observation", "sys1", {"valueQuantity": {"value": 142}}, encounter="Encounter/enc1", code="8480-6")
    f.add("Observation", "dia1", {"valueQuantity": {"value": 90}}, encounter="Encounter/enc1", code="8462-4")
    # G-1316-1 [PILOT-T1-SIGN-STEP-1]: the v2 draft carries the AI whole-note draft (AI spans + a Plan), as a landed draft does
    f.add("DocumentReference", "draft1", {"meta": {"tag": [{"code": "encounter-enc1"}]}, "content": [note_attachment()]},
          subject=P, type="encounter-draft-v2")
    f.add("Composition", "comp1", {"status": "final"}, encounter="Encounter/enc1")
    f.add("Composition", "comp1f", {"status": "final"}, encounter="Encounter/enc1", status="final")
    # G-1317-1 [PILOT-T1-RELEASE-STEP-1]: the sign kept the after-visit summary text (an `instruction` Communication), as
    # a sign with Finalize's summary settled does
    f.add("Communication", "avstext1", {"status": "preparation", "payload": [{"contentString": SUMMARY_TEXT}]},
          encounter="Encounter/enc1", category=INSTRUCTION)
    f.add("Task", "enrol1", {"status": "completed"}, patient=P, _tag="longevity-enrolment")
    f.add("CarePlan", "cp1", {"status": "active"}, subject=P, category="longevity")
    f.add("ServiceRequest", "sr1", {"status": "active"}, based_on="CarePlan/cp1")
    f.add("DocumentReference", "avs1", {"context": {"encounter": [{"reference": "Encounter/enc1"}]}, "extension": [
        {"url": t1.RELEASED_EXT, "valueBoolean": True}, {"url": t1.ACK_EXT, "valueCode": "acknowledged"}]},
        subject=P, type="18842-5")
    return f


class FakeUi:
    def __init__(self, fail_on=None, start_error=None):
        self.ops, self.fail_on, self.start_error, self.stopped = [], fail_on or {}, start_error, False

    def start(self):
        if self.start_error:
            raise t1.StepFail(self.start_error)

    def stop(self):
        self.stopped = True

    def op(self, cmd, timeout=600):
        self.ops.append(cmd)
        key = cmd.get("text") or cmd.get("label") or cmd.get("op")
        if key in self.fail_on:
            return {"error": self.fail_on[key]}
        if cmd["op"] == "uilogin":
            return {"url": "http://localhost:3006/portal" if "patient" in cmd["email"] else "http://localhost:3006/Home"}
        if cmd["op"] == "confirmloop":
            return {"ok": True, "pressed": 3}
        return {"ok": True}


def is_cli(argv):
    return any(str(a).endswith("l-enrol/cli.ts") for a in argv)


class FakeHost(pr.Host):
    def __init__(self, project=PROJECT):
        self.calls, self.t, self.project = [], 0.0, project

    def run(self, argv, cwd=None, env=None, timeout=None, stdout=None):
        self.calls.append(list(argv))
        ok = lambda out="": subprocess.CompletedProcess(argv, 0, out, None)   # noqa: E731
        if is_cli(argv):
            sub = argv[argv.index("sit/journey/l-enrol/cli.ts") + 1]
            return ok({"plan": "plan t1auto-1 · 112 records\ninvariants (in memory): 0 violations\n",
                       "seed": f"invariants (server read-back): 0 violations\nseeded 112 records · run t1auto-1796700000000 "
                               f"· patient Patient/{PID}\n",
                       "member": f"member t1auto-1796700000000: invited ProjectMembership/x User/{UID}\n"}[sub])
        if argv[0] == "docker":
            sql = argv[-1]
            if sql.startswith('select "projectId"'):
                return ok(self.project + "\n")
            if sql.startswith("select (u.content"):
                return ok("t\n")
            return ok("")
        if argv[:2] == ["systemctl", "--user"]:
            return ok(f"PATH=/bin SYNTH_PW={PW} OTHER=1\n")
        raise AssertionError(f"unexpected {argv}")

    def sleep(self, s):
        self.t += s


@pytest.fixture
def env(tmp_path, monkeypatch):
    orch = tmp_path / "orch"
    (orch / "state").mkdir(parents=True)
    monkeypatch.setattr(pr, "ORCH_DIR", orch)
    p2 = tmp_path / "p2.env"
    p2.write_text("P2_ADMIN_CLIENT_ID=cid\nP2_ADMIN_CLIENT_SECRET=admin-secret-never-printed\n")
    cfg = t1.t1_config({"p2_env": str(p2), "seed_env": str(p2), "poll_s": 15, "task_wait_s": 60, "draft_wait_s": 5})
    rcfg = pr.config({"trees_dir": str(tmp_path / "trees")})
    lines = []
    return {"cfg": cfg, "rcfg": rcfg, "orch": orch, "log": lines.append, "lines": lines, "tmp": tmp_path}


def journey(env, fhir=None, ui=None, host=None):
    host = host or FakeHost()
    return t1.run_journey(env["cfg"], env["rcfg"], SHA, env["log"], ui=ui or FakeUi(), fhir=fhir or world(),
                          host=host, clock=lambda: host.t)


def test_j1_whole_journey_passes(env):
    f, ui = world(), FakeUi()
    r = journey(env, fhir=f, ui=ui)
    assert r["outcome"] == "PASS" and r["passed"] == r["total"] == 10, r["steps"]
    assert [s["name"] for s in r["steps"]] == t1.STEPS
    for ref in ("Patient/" + PID, "Communication/req1", "Appointment/appt1", "Task/task1", "QuestionnaireResponse/qr0",
                "Observation/sys1", "Encounter/enc1", "DocumentReference/draft1", "Composition/comp1f",
                "Task/enrol1", "CarePlan/cp1", "DocumentReference/avs1"):
        assert ref in f.gets, ref
    md = Path(r["report"]).read_text()
    assert "T1 PASS 10/10 steps" in md and "| 2 | booking | PASS |" in md
    assert json.loads(Path(r["report"]).with_suffix(".json").read_text())["outcome"] == "PASS"
    assert r["summary"].startswith("T1 PASS 10/10 steps · pilot bbbbbbbb · 1008 px · twin Patient/11111111")
    assert ui.stopped
    taps = [o for o in ui.ops if o.get("text") == "Tue, Dec 8, 8:00 AM"]
    assert taps and taps[0]["exact"] is True     # the member tapped the first proposed time


def test_j2_missing_readback_fails_and_skips_rest(env):
    f = world()
    f.index = [x for x in f.index if x[0] != "Appointment"]
    r = journey(env, fhir=f)
    assert r["outcome"] == "FAIL" and r["passed"] == 2
    assert [s["outcome"] for s in r["steps"]][2:] == ["FAIL"] + ["SKIPPED"] * 7
    assert "booked Longevity initial Appointment not found" in r["steps"][2]["error"]
    assert "first FAIL booking" in r["summary"] and "| 3 | intake | SKIPPED |" in Path(r["report"]).read_text()


def test_j3_required_ui_op_error_fails_step(env):
    r = journey(env, ui=FakeUi(fail_on={"Sign and submit →": "TimeoutError: locator.click: Timeout 15000ms exceeded"}))
    sign = r["steps"][t1.STEPS.index("sign")]
    assert r["outcome"] == "FAIL" and sign["outcome"] == "FAIL" and "Sign and submit" in sign["error"]


def test_j4_optional_ui_op_error_is_not_a_fail(env):
    r = journey(env, ui=FakeUi(fail_on={"Skip": "no tour", "Answer the Longevity programme question": "absent"}))
    assert r["outcome"] == "PASS"


def test_j5_dr_k_owner_refused(env):
    env["cfg"]["owner"] = "Practitioner/824403cc-0000-4000-8000-000000000000"
    h = FakeHost()
    r = journey(env, host=h)
    assert r["steps"][0]["outcome"] == "FAIL" and "never Dr K" in r["steps"][0]["error"]
    assert not [c for c in h.calls if is_cli(c) or c[0] == "docker"]


def test_j6_password_copy_refuses_non_pilot_user(env):
    h = FakeHost(project="11111111-0000-0000-0000-000000000000")
    r = journey(env, host=h)
    assert r["steps"][0]["outcome"] == "FAIL" and "not a pilot-project user" in r["steps"][0]["error"]
    assert not [c for c in h.calls if c[0] == "docker" and "update" in c[-1]]


def test_j7_driver_start_failure_is_error(env):
    r = journey(env, ui=FakeUi(start_error="the driver exited 1"))
    assert r["outcome"] == "ERROR" and all(s["outcome"] == "SKIPPED" for s in r["steps"])


def test_j8_synth_password_never_written(env):
    h = FakeHost()
    assert t1.synth_pw(env["cfg"], h) == PW
    r = journey(env, host=h)
    blob = Path(r["report"]).read_text() + Path(r["report"]).with_suffix(".json").read_text() + "\n".join(env["lines"])
    assert PW not in blob and "admin-secret-never-printed" not in blob


def test_j9_refresh_post_switch_check_is_the_journey(env, monkeypatch):
    seen = {}

    def fake_run(cfg, rcfg, sha, log, host=None, **kw):
        seen.update(sha=sha, viewport=cfg["viewport"])
        return {"outcome": "FAIL", "summary": "T1 FAIL 4/10 steps"}
    monkeypatch.setattr(t1, "run_journey", fake_run)
    out = pr.post_switch_checks(env["rcfg"], FakeHost(), SHA, None, env["log"])
    assert out["outcome"] == "FAIL" and seen == {"sha": SHA, "viewport": 1008}
    monkeypatch.setattr(t1, "run_journey", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom")))
    out = pr.post_switch_checks(env["rcfg"], FakeHost(), SHA, None, env["log"])
    assert out["outcome"] == "ERROR" and "boom" in out["summary"]


def test_j10_taken_twin_name_passed_over(env):
    f = world(given="Owen", family="Hartwell")
    f.add("Patient", "taken", {"name": [{"given": ["Neil"], "family": "Hartwell"}]}, given="Neil", family="Hartwell")
    h = FakeHost()
    r = journey(env, fhir=f, host=h)
    assert r["steps"][0]["outcome"] == "PASS", r["steps"][0]
    seed = next(c for c in h.calls if is_cli(c) and "seed" in c)
    assert seed[seed.index("--given") + 1] == "Owen"
    assert pr.read_json(pr.state_path())["t1_seq"] == 2


def test_j11_freeze_is_the_pilot_marker_only(monkeypatch, tmp_path):
    monkeypatch.setattr(pr, "HOME", tmp_path)
    monkeypatch.setattr(pr, "ORCH_DIR", tmp_path / "orch")
    assert pr.config()["freeze_markers"] == [str(tmp_path / "scp-review" / "FREEZE-PILOT")]


def test_j12_request_types_into_the_compose_dialog(env):
    """[PILOT-T1-COMPOSE-MODAL-1] the portal compose box is a modal outside <main>: the request is typed into the
    dialog's textarea, never `main textarea` (the 16:31 ET refresh T1 FAIL on e1563566)."""
    ui = FakeUi()
    journey(env, ui=ui)
    fills = [o for o in ui.ops if o.get("op") == "fill" and o.get("value") == t1.REQUEST_TEXT]
    assert [o["sel"] for o in fills] == ["[role=dialog] textarea"]


ATTEST = '[data-testid="ai-attest-checkbox"]'


class SelFailUi(FakeUi):
    """[PILOT-T1-SIGN-STEP-1] a FakeUi whose `waitsel` on one selector errors (the element never reached its state)."""
    def __init__(self, sel):
        super().__init__()
        self.sel = sel

    def op(self, cmd, timeout=600):
        if cmd.get("op") == "waitsel" and cmd.get("sel") == self.sel:
            self.ops.append(cmd)
            return {"error": "TimeoutError: locator.waitFor: Timeout 30000ms exceeded."}
        return super().op(cmd, timeout)


def test_j13_visit_waits_for_the_whole_note_draft_and_sign_attests_by_testid(env):
    """[PILOT-T1-SIGN-STEP-1] the visit waits for the whole-note draft to END (its progress line gone), never for a bare
    "Drafted" (the per-field lock "Drafted — lands when the whole note finishes" matched mid-draft: S7-CORE-77 18:07 and
    23:02 ET sign FAILs); the visit reads back the AI draft in the note; sign waits for the attest box by its test id
    and checks it there, never by its label."""
    ui = FakeUi()
    r = journey(env, ui=ui)
    assert r["outcome"] == "PASS", r["steps"]
    assert not [o for o in ui.ops if o.get("op") == "waittext" and o.get("text") == "Drafted"]
    draft = next(i for i, o in enumerate(ui.ops) if o.get("text") == "Draft whole note from visit notes")
    done = next(i for i, o in enumerate(ui.ops) if o.get("op") == "waitsel"
                and o.get("sel") == "[data-testid=draft-whole-note-progress]" and o.get("state") == "hidden")
    recon = next(i for i, o in enumerate(ui.ops) if o.get("text") == "Complete reconciliation")
    assert draft < done < recon
    visit = r["steps"][t1.STEPS.index("visit")]["evidence"]
    assert visit["ai"].startswith("2 AI span(s)") and "plan" in visit["ai"]
    assert [o for o in ui.ops if o.get("op") == "waitsel" and o.get("sel") == ATTEST and o.get("state") == "visible"]
    assert [o for o in ui.ops if o.get("op") == "check" and o.get("sel") == ATTEST]
    assert not [o for o in ui.ops if o.get("op") == "check" and "attest" in str(o.get("label", ""))]


def test_j14_a_note_without_the_ai_draft_fails_the_visit_not_the_sign(env):
    """[PILOT-T1-SIGN-STEP-1] the whole-note draft did not land (no AI span, no Plan — the 23:02 ET pilot draft): the
    visit FAILS with what the note holds; sign is never reached, so a product or pilot-AI fault is not masked as T1's."""
    f = world()
    f.store["DocumentReference/draft1"]["content"] = [note_attachment(spans=(), plan="")]
    r = journey(env, fhir=f)
    visit = r["steps"][t1.STEPS.index("visit")]
    assert r["outcome"] == "FAIL" and visit["outcome"] == "FAIL", r["steps"]
    assert "AI draft did not reach the note" in visit["error"] and "0 AI span(s)" in visit["error"]
    assert r["steps"][t1.STEPS.index("sign")]["outcome"] == "SKIPPED"


def test_j15_ai_content_but_no_attest_box_fails_sign_clearly(env):
    """[PILOT-T1-SIGN-STEP-1] the note carries AI content but Finalize never shows the attest box: sign FAILS naming the
    AI content and the box's test id (a product fault), and Sign and submit is never pressed."""
    ui = SelFailUi(ATTEST)
    r = journey(env, ui=ui)
    sign = r["steps"][t1.STEPS.index("sign")]
    assert sign["outcome"] == "FAIL" and "ai-attest-checkbox" in sign["error"] and "2 AI span(s)" in sign["error"]
    assert not [o for o in ui.ops if o.get("text") == "Sign and submit →"]


AVS_READY = '[data-testid="finalize-avs-section"] button:has-text("Download visit summary (PDF)")'
RELEASE = '[data-testid="signed-summary-release"]'
RELEASE_READY = '[data-testid="signed-summary-release"]:not([disabled])'


def test_j16_sign_waits_for_the_finalize_summary_and_release_clicks_an_enabled_button(env):
    """[PILOT-T1-RELEASE-STEP-1] Sign and submit is pressed only once Finalize's after-visit summary has settled (its
    "Download visit summary (PDF)" shows only when the summary text the sign keeps is set): the 00:03 ET 12-09 run signed
    ~35 s after Review and finalize, the sign kept no summary text, and the signed visit's Release to patient stayed
    disabled. The sign reads the kept text back by id; release waits for its button ENABLED and clicks it by test id."""
    ui = FakeUi()
    r = journey(env, ui=ui)
    assert r["outcome"] == "PASS", r["steps"]
    attest = max(i for i, o in enumerate(ui.ops) if o.get("op") == "check" and o.get("sel") == ATTEST)
    ready = next(i for i, o in enumerate(ui.ops) if o.get("op") == "waitsel" and o.get("sel") == AVS_READY
                 and o.get("state") == "visible")
    sign = next(i for i, o in enumerate(ui.ops) if o.get("text") == "Sign and submit →")
    assert attest < ready < sign
    assert ui.ops[ready]["ms"] == t1.T1_DEFAULTS["avs_wait_s"] * 1000
    assert r["steps"][t1.STEPS.index("sign")]["evidence"]["summary_text"] == "Communication/avstext1"
    menu = next(i for i, o in enumerate(ui.ops) if o.get("text") == "Release summary ▸")
    enabled = next(i for i, o in enumerate(ui.ops) if o.get("op") == "waitsel" and o.get("sel") == RELEASE_READY)
    click = next(i for i, o in enumerate(ui.ops) if o.get("op") == "click" and o.get("sel") == RELEASE)
    assert menu < enabled < click
    assert not [o for o in ui.ops if o.get("text") == "Release to patient"]


def test_j17_a_summary_that_never_settles_fails_sign_before_the_press(env):
    """[PILOT-T1-RELEASE-STEP-1] Finalize's summary never settles (the app or the pilot's AI): sign FAILS naming the
    summary section, and Sign and submit is never pressed (no visit is signed without its summary)."""
    ui = SelFailUi(AVS_READY)
    r = journey(env, ui=ui)
    sign = r["steps"][t1.STEPS.index("sign")]
    assert r["outcome"] == "FAIL" and sign["outcome"] == "FAIL", r["steps"]
    assert "finalize-avs-section" in sign["error"] and "not signed" in sign["error"]
    assert not [o for o in ui.ops if o.get("text") == "Sign and submit →"]
    assert r["steps"][t1.STEPS.index("baseline")]["outcome"] == "SKIPPED"


def test_j18_a_sign_that_keeps_no_summary_text_fails_sign_not_release(env):
    """[PILOT-T1-RELEASE-STEP-1] the summary showed on Finalize but the sign kept no text (no `instruction` Communication
    on the visit): sign FAILS on its read-back (a product fault), never later as a disabled Release."""
    f = world()
    f.index = [x for x in f.index if not (x[0] == "Communication" and x[2]["id"] == "avstext1")]
    r = journey(env, fhir=f)
    sign = r["steps"][t1.STEPS.index("sign")]
    assert sign["outcome"] == "FAIL" and "kept no after-visit summary text" in sign["error"], r["steps"]
    assert r["steps"][t1.STEPS.index("release")]["outcome"] == "SKIPPED"


def test_j19_a_disabled_release_fails_release_with_its_reason(env):
    """[PILOT-T1-RELEASE-STEP-1] Release to patient stays disabled on the signed visit's Summary: release FAILS naming the
    button's test id and the product's reason, never an 8 s click timeout; the button is never clicked."""
    ui = SelFailUi(RELEASE_READY)
    r = journey(env, ui=ui)
    rel = r["steps"][t1.STEPS.index("release")]
    assert rel["outcome"] == "FAIL" and "signed-summary-release" in rel["error"], r["steps"]
    assert "An empty summary cannot be released" in rel["error"]
    assert not [o for o in ui.ops if o.get("op") == "click" and o.get("sel") == RELEASE]
    assert r["steps"][t1.STEPS.index("ack")]["outcome"] == "SKIPPED"


LIVE_1 = "t1auto-1796792132040"   # the 23:55 ET 12-08 run left live on lane 1 of the a170c00e tree


class BusyHost(FakeHost):
    """[PILOT-T1-TWIN-LANE-1] a FakeHost whose l-enrol CLI refuses as cli.ts does (exit 1, `refused: …`): `busy` maps
    (subcommand, lane) → the live run ids on that run tag + lane; `refuse` maps a subcommand to any other refusal."""
    def __init__(self, busy=None, refuse=None):
        super().__init__()
        self.busy, self.refuse = busy or {}, refuse or {}

    def run(self, argv, cwd=None, env=None, timeout=None, stdout=None):
        if is_cli(argv):
            sub = argv[argv.index("sit/journey/l-enrol/cli.ts") + 1]
            lane = argv[argv.index("--lane") + 1] if "--lane" in argv else None
            runs = self.busy.get((sub, lane))
            if runs:
                self.calls.append(list(argv))
                return subprocess.CompletedProcess(argv, 1, f"refused: run {', '.join(runs)} (run tag t1auto, lane {lane}) "
                                                            f"is not reset; reset it first (npm run journey:l-enrol -- "
                                                            f"reset --run <runId>)\n", None)
            if sub in self.refuse:
                self.calls.append(list(argv))
                return subprocess.CompletedProcess(argv, 1, f"refused: {self.refuse[sub]}\n", None)
        return super().run(argv, cwd, env, timeout, stdout)


def cli_calls(h, sub):
    return [c for c in h.calls if is_cli(c) and c[c.index("sit/journey/l-enrol/cli.ts") + 1] == sub]


def lanes_of(h, sub):
    return [c[c.index("--lane") + 1] for c in cli_calls(h, sub)]


def test_j20_a_live_run_on_lane_1_moves_the_twin_to_lane_2(env):
    """[PILOT-T1-TWIN-LANE-1] the seed refuses lane 1 ("run t1auto-… (run tag t1auto, lane 1) is not reset": the 00:47
    ET 12-09 refresh, retried on the same tree): the twin re-runs plan and seed on lane 2 and the journey goes on; the
    lane used and the skipped live run are in the twin's evidence; T1 never resets anything."""
    h = BusyHost(busy={("seed", "1"): [LIVE_1]})
    r = journey(env, host=h)
    assert r["outcome"] == "PASS", r["steps"]
    assert lanes_of(h, "plan") == ["1", "2"] and lanes_of(h, "seed") == ["1", "2"]
    ev = r["steps"][0]["evidence"]
    assert ev["lane"] == "2" and ev["lanes_skipped"] == [{"lane": "1", "live_runs": [LIVE_1]}]
    assert not cli_calls(h, "reset") and not cli_calls(h, "cleanup")


def test_j21_a_plan_refusal_on_a_lane_moves_on_too(env):
    """[PILOT-T1-TWIN-LANE-1] "is not reset" from the plan (lane 1) or the seed (lane 2) both move to the next lane; the
    twin seeds on lane 3 and names both skipped lanes' live runs."""
    h = BusyHost(busy={("plan", "1"): [LIVE_1], ("seed", "2"): ["t1auto-1", "t1auto-2"]})
    r = journey(env, host=h)
    assert r["steps"][0]["outcome"] == "PASS", r["steps"][0]
    assert lanes_of(h, "plan") == ["1", "2", "3"] and lanes_of(h, "seed") == ["2", "3"]
    ev = r["steps"][0]["evidence"]
    assert ev["lane"] == "3" and [s["lane"] for s in ev["lanes_skipped"]] == ["1", "2"]
    assert ev["lanes_skipped"][1]["live_runs"] == ["t1auto-1", "t1auto-2"]


def test_j22_every_lane_taken_fails_twin_naming_the_live_runs_and_the_reset(env):
    """[PILOT-T1-TWIN-LANE-1] lanes 1–19 all hold a live t1auto run: twin FAILS naming each live run and the reset
    command for George; lane 0 (hand runs) is never tried; no member invite, no password write, no reset by T1."""
    h = BusyHost(busy={("seed", str(n)): [f"t1auto-{n:02d}"] for n in range(1, 20)})
    r = journey(env, host=h)
    twin = r["steps"][0]
    assert r["outcome"] == "FAIL" and twin["outcome"] == "FAIL", r["steps"]
    assert lanes_of(h, "seed") == [str(n) for n in range(1, 20)] and "0" not in lanes_of(h, "plan")
    assert "every lane 1-19" in twin["error"] and "T1 resets nothing" in twin["error"] and "reset --run" in twin["error"]
    assert [s["live_runs"] for s in twin["evidence"]["lanes_skipped"]] == [[f"t1auto-{n:02d}"] for n in range(1, 20)]
    assert [ln for ln in env["lines"] if "every lane 1-19" in ln and "lane 19: t1auto-19" in ln and "reset --run" in ln]
    assert not cli_calls(h, "member") and not cli_calls(h, "reset") and not [c for c in h.calls if c[0] == "docker"]
    assert r["steps"][1]["outcome"] == "SKIPPED"


def test_j23_any_other_refusal_still_fails_at_once(env):
    """[PILOT-T1-TWIN-LANE-1] a refusal that is not "is not reset" (a Patient of that name exists) FAILS twin on lane 1
    with the l-enrol exit, and no other lane is tried."""
    h = BusyHost(refuse={"seed": "a Patient named Neil Hartwell already exists (Patient/x); it is not on any live "
                                 "creation list"})
    r = journey(env, host=h)
    twin = r["steps"][0]
    assert twin["outcome"] == "FAIL" and "journey:l-enrol seed exit 1" in twin["error"], r["steps"]
    assert lanes_of(h, "plan") == ["1"] and lanes_of(h, "seed") == ["1"]


SIGN_READY = '[data-testid="encounter-sign-button"]:not([disabled])'
CHECK_ACK = '[data-testid="soap-check-ack-checkbox"]'
RESTORE = '[data-testid="ai-marks-restore-reviewed"]'
# the 01:16 ET 12-09 pilot note (Patient/5ebcd955, DocumentReference/a40b6266): check-note.ts checkNote over it and its
# chart record gives these two flags — the bar's acknowledgement box "I have reviewed all 2 flags" held Sign
FLAGS_0116 = [
    "“He stopped lisinopril 10 mg about two months ago due to a dry, tickly cough that resolved after stopping the "
    "medication.” — lisinopril 10 mg not found in the medication list or the transcript",
    "“He drinks 3 cups of coffee daily, 2–3 beers on weekends, never smokes, and works as a project manager sitting 8–9 "
    "hours per day.” — works is denied here, but the transcript states it: “Let me tell you a little about how the "
    "programme works…”",
]


class BarUi(FakeUi):
    """[PILOT-T1-SIGN-BLOCKERS-1] a FakeUi with FinalizeBottomBar's Sign: disabled while a hold stands (its click times
    out, as at 01:17 ET 12-09). `holds` the bar's holds {kind: words}; `flags` the note check's flags — its acknowledgement
    box, unticked, is the `check` hold until ticked by its test id; `late` hides the box from the first `signstate` (the
    check still loading); `restore` shows the "I reviewed them" banner; `checks` the bar's lines; `held` its held reason."""
    def __init__(self, flags=(), holds=None, checks=(), late=False, restore=False, held=None):
        super().__init__()
        self.flags, self.holds, self.checks, self.late, self.held = list(flags), dict(holds or {}), list(checks), late, held
        self.reads = 0
        if self.flags:
            self.holds["check"] = "Acknowledge the note check"
        if restore:
            self.holds["restore"] = "Review the AI-drafted sections"

    def label(self):
        return "I have reviewed the flag" if len(self.flags) == 1 else f"I have reviewed all {len(self.flags)} flags"

    def op(self, cmd, timeout=600):
        o, sel = cmd.get("op"), cmd.get("sel")
        if o == "signstate":
            self.ops.append(cmd)
            self.reads += 1
            hide = self.late and self.reads == 1
            held = self.held if self.held is not None else (
                f"Required before Sign and submit: “{self.label()}”" if "check" in self.holds else "")
            return {"sign": "disabled" if self.holds else "enabled", "held": "" if hide else held,
                    "blockers": [{"id": k, "text": v} for k, v in self.holds.items() if not (hide and k == "check")],
                    "checks": list(self.checks), "flags": [] if hide else list(self.flags),
                    "checkAck": None if hide or not self.flags else ("unchecked" if "check" in self.holds else "checked"),
                    "checkAckLabel": self.label(), "attest": "checked", "restore": "restore" in self.holds}
        if (o == "check" and sel == CHECK_ACK) or (o == "click" and sel == RESTORE):
            self.ops.append(cmd)
            self.holds.pop("check" if sel == CHECK_ACK else "restore", None)
            return {"ok": True}
        if o == "waitsel" and sel == SIGN_READY:
            self.ops.append(cmd)
            return {"error": "TimeoutError: locator.waitFor: Timeout 60000ms exceeded."} if self.holds else {"ok": True}
        if o == "click" and cmd.get("text") == "Sign and submit →" and self.holds:
            self.ops.append(cmd)
            return {"error": "TimeoutError: locator.click: Timeout 15000ms exceeded. - locator resolved to <button disabled "
                             "type=\"button\" data-testid=\"encounter-sign-button\">"}
        return super().op(cmd, timeout)


def idx(ui, pred):
    return [i for i, o in enumerate(ui.ops) if pred(o)]


def test_j24_the_note_check_acknowledgement_is_ticked_by_testid_before_sign(env):
    """[PILOT-T1-SIGN-BLOCKERS-1] the 01:16 ET 12-09 state: the AI note's check has 2 flags, so the bar's acknowledgement
    box ("I have reviewed all 2 flags") holds Sign. T1 reads the bar, ticks the box by its test id (the flags kept in the
    evidence), waits for Sign ENABLED by its test id, then presses it — after the summary settled."""
    ui = BarUi(flags=FLAGS_0116)
    r = journey(env, ui=ui)
    assert r["outcome"] == "PASS", r["steps"]
    ready = idx(ui, lambda o: o.get("op") == "waitsel" and o.get("sel") == AVS_READY)[0]
    ack = idx(ui, lambda o: o.get("op") == "check" and o.get("sel") == CHECK_ACK)
    enabled = idx(ui, lambda o: o.get("op") == "waitsel" and o.get("sel") == SIGN_READY)
    sign = idx(ui, lambda o: o.get("text") == "Sign and submit →")
    assert len(ack) == 1 and len(enabled) == 1 and len(sign) == 1
    assert ready < ack[0] < enabled[0] < sign[0]
    assert ui.ops[enabled[0]]["ms"] == t1.T1_DEFAULTS["sign_ready_s"] * 1000
    ev = r["steps"][t1.STEPS.index("sign")]["evidence"]
    assert "I have reviewed all 2 flags" in ev["note_check"] and "2 flag(s)" in ev["note_check"]
    assert "works is denied here" in ev["note_check"]
    assert not [o for o in ui.ops if o.get("op") == "check" and "reviewed" in str(o.get("label", ""))]


def test_j25_a_box_that_comes_late_is_ticked_on_the_second_look(env):
    """[PILOT-T1-SIGN-BLOCKERS-1] the note check is still loading at the first look (no box, Sign disabled): the wait for
    Sign fails once, the bar is read again, the box is there and ticked, and the second wait finds Sign enabled."""
    ui = BarUi(flags=FLAGS_0116[1:], late=True)
    r = journey(env, ui=ui)
    assert r["outcome"] == "PASS", r["steps"]
    assert len(idx(ui, lambda o: o.get("op") == "check" and o.get("sel") == CHECK_ACK)) == 1
    assert len(idx(ui, lambda o: o.get("op") == "waitsel" and o.get("sel") == SIGN_READY)) == 2
    assert "I have reviewed the flag" in r["steps"][t1.STEPS.index("sign")]["evidence"]["note_check"]


def test_j26_a_safety_hold_fails_sign_named_never_cleared(env):
    """[PILOT-T1-SIGN-BLOCKERS-1] a C-SSRS hold, a med-rec hold and an unanswered hard stop stand at Sign: T1 clears none
    of them — sign FAILS first naming them as SAFETY holds (a product or journey fault), with the bar's holds and lines;
    Sign and submit is never pressed and the whole message is logged."""
    hard = {"id": "hard-stop-unassessed-s1", "cls": "hold", "text": "Omega-3: answer each hard stop before Sign — Bleeding"}
    ui = BarUi(holds={"cssrs": "C-SSRS assessment", "med-rec": "Medication reconciliation — complete it, or skip with a "
                                                               "reason"}, checks=[hard])
    r = journey(env, ui=ui)
    sign = r["steps"][t1.STEPS.index("sign")]
    assert r["outcome"] == "FAIL" and sign["outcome"] == "FAIL", r["steps"]
    err = sign["error"]
    assert err.startswith("SAFETY hold(s) T1 never clears: C-SSRS item 9 assessment, medication reconciliation, "
                          "Longevity hard stop unanswered") and "not the T1 script's" in err
    assert "encounter-sign-button" in err and "stayed disabled" in err and "locator.click" not in err
    assert not idx(ui, lambda o: o.get("text") == "Sign and submit →")
    assert not idx(ui, lambda o: o.get("op") in ("check", "click") and "cssrs" in str(o.get("sel", "")) + str(o.get("text", "")))
    assert [ln for ln in env["lines"] if "SAFETY hold(s)" in ln and "Omega-3: answer each hard stop" in ln]
    assert r["steps"][t1.STEPS.index("baseline")]["outcome"] == "SKIPPED"


def test_j27_a_hold_t1_does_not_answer_fails_with_the_bar_held_reason_and_lines(env):
    """[PILOT-T1-SIGN-BLOCKERS-1] the attest box and an AI line still stand after T1's answers: sign FAILS with the bar's
    held reason, its holds and its lines — not a bare 15 s click timeout, not a safety hold; Sign is never pressed."""
    held = "Required before Sign and submit: “I have reviewed and attest to the AI-assisted content in this note”"
    ui = BarUi(holds={"attest": "Acknowledge the AI-assisted note", "marks": "1 AI line still needs Confirm or Remove · "
                                                                             "Review the AI lines"},
               checks=[{"id": "mark-mark:subjective:s2:f1", "cls": "hold", "text": "AI line · Subjective"},
                       {"id": "plan", "cls": "stop", "text": "No Plan · A&P"}], held=held)
    r = journey(env, ui=ui)
    sign = r["steps"][t1.STEPS.index("sign")]
    assert sign["outcome"] == "FAIL", r["steps"]
    err = sign["error"]
    assert held in err and "attest “Acknowledge the AI-assisted note”" in err and "marks “1 AI line" in err
    assert "hold “AI line · Subjective”" in err and not err.startswith("SAFETY") and "Timeout 15000ms" not in err
    assert not idx(ui, lambda o: o.get("text") == "Sign and submit →")
    assert [ln for ln in env["lines"] if "stop “No Plan · A&P”" in ln]


def test_j28_ai_text_a_reload_could_not_mark_is_reviewed_by_testid(env):
    """[PILOT-T1-SIGN-BLOCKERS-1] the "Review the AI-drafted sections" hold (AI text a reload could not mark again): T1
    presses the banner's "I reviewed them" by its test id, as the clinician does, records it, and signs."""
    ui = BarUi(restore=True)
    r = journey(env, ui=ui)
    assert r["outcome"] == "PASS", r["steps"]
    rev = idx(ui, lambda o: o.get("op") == "click" and o.get("sel") == RESTORE)
    sign = idx(ui, lambda o: o.get("text") == "Sign and submit →")
    assert len(rev) == 1 and rev[0] < sign[0]
    assert "I reviewed them" in r["steps"][t1.STEPS.index("sign")]["evidence"]["ai_restore"]
