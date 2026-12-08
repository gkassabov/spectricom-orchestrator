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
    f.add("DocumentReference", "draft1", {"meta": {"tag": [{"code": "encounter-enc1"}]}}, subject=P,
          type="encounter-draft-v2")
    f.add("Composition", "comp1", {"status": "final"}, encounter="Encounter/enc1")
    f.add("Composition", "comp1f", {"status": "final"}, encounter="Encounter/enc1", status="final")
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
