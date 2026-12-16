"""[PILOT-T1-SHADOW-BOOKING-1] scripts/pilot_t1.py step 2 reads the pilot practice's agent modes as the daemon does.

S7-CORE-86: the refresh to clinical-mp 307144a8 rolled back (13:27 ET 12-16; c4c84b08 at 03:46 ET too) — T1 FAIL 2/10,
"the daemon's schedule Task (based-on the request) not found within 480 s". The pilot practice runs agent-front-desk
message-triage in shadow (HX-9, E-4): the daemon stored its schedule proposal as an agent-shadow-output AuditEvent on the
request and wrote no Task. Fakes only (the journey test's fake FHIR store, browser, Host and clock) — never the live pilot.

  SB-1 no modes Basic (live) + the Task → booking PASSES as before; the evidence names the mode
  SB-2 shadow + the proposal, no Task → booking FAILS at once naming the proposal (read back by id); no clinician op
  SB-3 shadow + a Task → FAIL "shadow mode acted"
  SB-4 shadow + the proposal + a Task → FAIL "shadow mode acted"
  SB-5 shadow, neither → FAIL after task_wait_s naming the Task and the proposal
  SB-6 live Basic + the proposal, no Task → FAIL (the daemon and the practice's modes disagree)
  SB-7 modes JSON unreadable → shadow, as the daemon reads it; parse_agent_modes / agent_mode / shadow_output
  SB-8 another agent's shadow output (triage-capture's reply) is never the front-desk proposal → FAIL (neither)
  SB-9 a proposal that is not tagged shadow / names another practice / proposes no visit → FAIL read-back
  SB-10 readback mode: no Task + the proposal → the read-back FAILS naming the proposal
  SB-11 the practice's agent switches off (AGENT-PRACTICE-GATE; the 12-14 1199e4ce rollback), neither → FAIL after the
        whole wait, naming the switches; on + live + the Task → PASS with the switches in the evidence
  SB-12 parse_practice_switches: none / malformed → {}; non-fleet keys and non-booleans dropped
"""
import json
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from test_pilot_t1_journey_1 import FakeHost, FakeUi, env, journey, world  # noqa: E402,F401  (env: the fixture)
import pilot_t1 as t1  # noqa: E402

PRACTICE = "Organization/a45af866-caa8-4192-96cd-f9c954a1f19f"
REQ = "Communication/req1"


ON = json.dumps({"agent-front-desk": True, "agent-scribe": True, "agent-triage-capture": True})


def modes_basic(f, raw, practice=PRACTICE, switches=ON):
    ext = [{"url": t1.AGENT_MODES_EXT, "valueString": raw}] if raw is not None else []
    ext += [{"url": t1.PRACTICE_AGENTS_EXT, "valueString": switches}] if switches is not None else []
    f.add("Basic", "prefs1", {"subject": {"reference": practice},
                              "code": {"coding": [{"system": "urn:spectricom:provider-component-config",
                                                   "code": "practice-encounter-prefs"}]},
                              "extension": ext},
          code=t1.PRACTICE_PREFS_CODE, subject=practice)


SHADOW = json.dumps({"agent-front-desk": {"follow-up-offer": "shadow", "message-triage": "shadow"},
                     "agent-triage-capture": {"message-triage": "shadow"}})
LIVE = json.dumps({"agent-front-desk": {"message-triage": "live"}})


def proposal(f, rid="sh1", agent="agent-front-desk", tool="draftSchedule", practice=PRACTICE, visit="Longevity programme intake",
             tag=True):
    out = {"v": 1, "agentId": agent, "caseType": "message-triage", "tool": tool, "disposition": "needs-approval",
           "target": REQ, "practice": practice, "proposed": {"visitType": visit, "reason": "x"},
           "recordedAt": "2999-01-01T00:00:01.000Z"}
    f.add("AuditEvent", rid, {"meta": {"tag": [{"system": "urn:spectricom:agentic-ops:mode", "code": "shadow"}] if tag else []},
                              "type": {"system": "urn:spectricom:agentic-ops", "code": "agent-shadow-output"},
                              "entity": [{"what": {"reference": REQ},
                                          "detail": [{"type": "shadow-output", "valueString": json.dumps(out)}]}]},
          entity=REQ)


def no_task(f):
    f.index = [x for x in f.index if not (x[0] == "Task" and x[1].get("based_on") == REQ)]
    f.store.pop("Task/task1", None)


def booking(r):
    return r["steps"][2]


def test_sb1_live_with_the_task_passes(env):
    f = world()
    r = journey(env, fhir=f)
    assert r["outcome"] == "PASS" and booking(r)["outcome"] == "PASS", r["steps"]
    assert booking(r)["evidence"]["front_desk_mode"] == f"live ({PRACTICE}; no preferences Basic)"


def test_sb2_shadow_proposal_no_task_fails_naming_it(env):
    f, ui, host = world(), FakeUi(), FakeHost()
    modes_basic(f, SHADOW)
    proposal(f)
    no_task(f)
    r = journey(env, fhir=f, ui=ui, host=host)
    b = booking(r)
    assert r["outcome"] == "FAIL" and r["passed"] == 2 and b["outcome"] == "FAIL", r["steps"]
    assert b["error"].startswith(f"shadow: {PRACTICE} runs agent-front-desk message-triage in shadow"), b["error"]
    assert "AuditEvent/sh1" in b["error"] and "Longevity programme intake" in b["error"] and "no Task" in b["error"]
    assert "AuditEvent/sh1" in f.gets                       # read back by id
    assert b["evidence"]["shadow"] == "AuditEvent/sh1" and b["evidence"]["front_desk_mode"].startswith("shadow")
    assert [s["outcome"] for s in r["steps"][3:]] == ["SKIPPED"] * 7
    assert not any(o.get("text") == "Approve & send times" for o in ui.ops)
    assert host.t < env["cfg"]["task_wait_s"]               # found on the first look, no 480 s wait


def test_sb3_shadow_with_a_task_is_shadow_acting(env):
    f = world()
    modes_basic(f, SHADOW)
    r = journey(env, fhir=f)
    assert booking(r)["outcome"] == "FAIL" and booking(r)["error"].startswith("shadow mode acted: Task/task1"), r["steps"]


def test_sb4_shadow_proposal_and_a_task_is_shadow_acting(env):
    f = world()
    modes_basic(f, SHADOW)
    proposal(f)
    r = journey(env, fhir=f)
    assert booking(r)["outcome"] == "FAIL" and "shadow mode acted: Task/task1" in booking(r)["error"], r["steps"]


def test_sb5_shadow_neither_fails_after_the_wait(env):
    f, host = world(), FakeHost()
    modes_basic(f, SHADOW)
    no_task(f)
    r = journey(env, fhir=f, host=host)
    assert booking(r)["outcome"] == "FAIL", r["steps"]
    assert booking(r)["error"] == ("read-back: the daemon's schedule Task (based-on the request) or the front-desk "
                                   "shadow proposal on it not found within 60 s")
    assert host.t >= env["cfg"]["task_wait_s"]


def test_sb6_live_practice_but_a_proposal_disagrees(env):
    f = world()
    modes_basic(f, LIVE)
    proposal(f)
    no_task(f)
    r = journey(env, fhir=f)
    assert booking(r)["outcome"] == "FAIL" and "the daemon and the practice's modes disagree" in booking(r)["error"]
    assert "AuditEvent/sh1" in f.gets


def test_sb7_unreadable_modes_read_as_shadow_and_the_pure_readers(env):
    f = world()
    modes_basic(f, "{not json")
    proposal(f)
    no_task(f)
    r = journey(env, fhir=f)
    assert booking(r)["error"].startswith("shadow:") and booking(r)["evidence"]["front_desk_mode"].startswith("shadow")
    assert t1.parse_agent_modes(None) == {} and t1.parse_agent_modes("") == {}
    assert t1.parse_agent_modes("[1]") == "unreadable" and t1.parse_agent_modes("null") == "unreadable"
    assert t1.parse_agent_modes(json.dumps({"agent-front-desk": {"message-triage": "off", "follow-up-offer": "shadow"},
                                            "agent-x": {"message-triage": "shadow"},
                                            "agent-triage-capture": {"follow-up-offer": "shadow"}})) == \
        {"agent-front-desk": {"follow-up-offer": "shadow"}}
    assert t1.agent_mode("unreadable", "agent-front-desk", "message-triage") == "shadow"
    assert t1.agent_mode({}, "agent-front-desk", "message-triage") == "live"
    assert t1.shadow_output({"type": {"system": "urn:spectricom:agentic-ops", "code": "agent-run"}}) is None
    assert t1.shadow_output({"type": {"system": "urn:spectricom:agentic-ops", "code": "agent-shadow-output"},
                             "entity": [{"detail": [{"type": "shadow-output", "valueString": "{bad"}]}]}) is None


def test_sb8_another_agents_output_is_not_the_proposal(env):
    f = world()
    modes_basic(f, SHADOW)
    proposal(f, agent="agent-triage-capture", tool="reply")
    no_task(f)
    r = journey(env, fhir=f)
    assert booking(r)["error"].endswith("or the front-desk shadow proposal on it not found within 60 s"), r["steps"]
    assert "AuditEvent/sh1" not in f.gets


@pytest.mark.parametrize("kw, words", [({"tag": False}, "is not the front-desk shadow proposal"),
                                       ({"practice": "Organization/other"}, "names practice Organization/other"),
                                       ({"visit": "  "}, "proposes no visit type")])
def test_sb9_a_bad_proposal_fails_its_read_back(env, kw, words):
    f = world()
    modes_basic(f, SHADOW)
    proposal(f, **kw)
    no_task(f)
    r = journey(env, fhir=f)
    assert booking(r)["outcome"] == "FAIL" and words in booking(r)["error"], (kw, r["steps"][:3])


def test_sb10_readback_names_the_proposal(env):
    f = world()
    proposal(f)
    no_task(f)
    j = t1.Journey(env["cfg"], env["rcfg"], "x", None, f, FakeHost(), env["log"], Path("."))
    j.ctx.update(patient="p", since="2000", req="req1")
    try:
        t1._booking_readback(j)
        raise AssertionError("no FAIL")
    except t1.StepFail as e:
        assert "front-desk shadow proposal AuditEvent/sh1" in str(e)


def test_sb11_switches_off_are_named_after_the_wait(env):
    f, host = world(), FakeHost()
    modes_basic(f, None, switches=json.dumps({"agent-scribe": True, "agent-front-desk": False}))
    no_task(f)
    r = journey(env, fhir=f, host=host)
    b = booking(r)
    assert b["outcome"] == "FAIL" and host.t >= env["cfg"]["task_wait_s"], r["steps"]
    assert b["error"].startswith("read-back: the daemon's schedule Task (based-on the request) not found within 60 s — "
                                 f"{PRACTICE} has agent-triage-capture and agent-front-desk switched off"), b["error"]
    assert b["evidence"]["agent_switches"] == "agent-triage-capture off, agent-front-desk off"


def test_sb11b_switches_on_live_with_the_task_passes(env):
    f2 = world()
    modes_basic(f2, None)
    r2 = journey(env, fhir=f2)
    assert booking(r2)["outcome"] == "PASS", r2["steps"]
    assert booking(r2)["evidence"]["agent_switches"] == "agent-triage-capture on, agent-front-desk on"


def test_sb12_switch_parser():
    assert t1.parse_practice_switches(None) == {} and t1.parse_practice_switches("{x") == {}
    assert t1.parse_practice_switches("[true]") == {}
    assert t1.parse_practice_switches(json.dumps({"agent-front-desk": True, "Agent-X": True, "agent-scribe": "yes"})) == \
        {"agent-front-desk": True}
