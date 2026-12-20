#!/usr/bin/env python3
"""[PILOT-T1-JOURNEY-1] The scripted T1 journey on the SYNTHETIC pilot (:3006, Medplum Project fac84705), at 1008 px,
each step read back by resource id through the pilot's admin client. Productised from S7-CORE-76 Lane P's hand-run T1
(~/_eos/s7core76/laneP/drv.mjs, room.sh, f1.sh–f3.sh, ui.log 10:46–11:05; twin Neil Hartman, Patient/3a375dd4).

  0 twin     a fresh synthetic twin: journey:l-enrol plan → seed (stage history, owner the pilot GP) → member login
             (--apply) → the E1 synth password hash copied onto that pilot User (method D-S7CORE70-07)
  1 request  the member asks to join the Longevity programme from her Longevity page      → Communication
  2 booking  the daemon drafts the schedule Task → clinician Approve & send times → the member taps the first time →
             clinician Approve & book (Longevity initial consultation)                   → Task, Appointment
  3 intake   the member submits the three intake forms                                    → 3 QuestionnaireResponse
  4 rooming  the MA records vitals (BP 142/90), the med's actual use, Ready for provider  → Observation (vitals)
  5 visit    the clinician starts the visit, pastes visit notes, drafts the whole note, reconciles meds,
             Review and finalize                                                          → DocumentReference draft
             checks (report-only until their first pass, [T1-CHECK-REPORT-ONLY-1]): booked_reason — the booked reason
             in the Reason for visit row at Start visit and after the draft [T1-BOOKED-REASON-1]; add_problem_in_view —
             a proposal's Add → a pick → its block on screen, then Undo add [T1-ADD-PROBLEM-IN-VIEW-1]
  6 sign     Enrol + attest, the AI lines reviewed, Sign and submit                       → Composition final,
                                                                                            Encounter finished, enrol Task
  7 baseline Review and assign → Assign plan                                              → CarePlan (longevity)
  8 release  Release summary → Release to patient                                         → DocumentReference released
  9 ack      the member reads the summary and acknowledges it                             → acknowledge-state

A step PASSES only when its UI ops ran and its read-back found the resource(s) by id. The first FAIL stops the journey
(later steps SKIPPED). [PILOT-T1-SHADOW-BOOKING-1] Step 2 reads the pilot practice's agent modes as the daemon does: with
agent-front-desk message-triage in shadow (HX-9) the daemon stores its schedule proposal (an agent-shadow-output
AuditEvent on the request) and writes no Task — the step reads that proposal back by id and FAILS naming it (nothing is
booked); a Task in shadow, or a proposal while the practice reads live, FAILS; neither within task_wait_s FAILS. Report: state/pilot-refresh/t1-<ts>.md + .json; one summary line.
Never: Dr K's stack or Practitioner/824403cc (refused as owner), real-patient data, Vance. Secrets are never printed:
the synth password reaches the driver only through its environment; the admin client secret only the token call.

  python3 scripts/pilot_t1.py run        [--sha S]   the whole journey on the pilot as it stands
  python3 scripts/pilot_t1.py check                  read-only: the driver starts, the sign-in page loads, the admin
                                                     token works (no write)
  python3 scripts/pilot_t1.py readback --patient <id> --since <ISO>   read-only: steps 1–9's read-backs of a twin
                                                     that has already walked the journey (e.g. Lane P's)
"""
import argparse
import base64
import json
import os
import re
import shlex
import signal
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional

sys.path.insert(0, str(Path(__file__).resolve().parent))
import pilot_refresh as pr  # noqa: E402

T1_DEFAULTS = {
    "medplum": "http://localhost:8103/",
    "p2_env": "~/_eos/s7core68/pilot/env/p2.env",
    "seed_env": "~/_eos/s7core68/pilot/env/p2-seed.env",
    "owner": "Practitioner/7140f001-4774-489a-8b66-04bd46625f1b",            # the pilot GP (synthetic), not Dr K
    "journey_practice_owner": "Practitioner/39cfb6a7-3ef5-4ca3-ae4d-5e033206679e",
    "practice": "Organization/a45af866-caa8-4192-96cd-f9c954a1f19f",   # [PILOT-T1-SHADOW-BOOKING-1] the pilot daemon's practicePool
    "clinician_email": "marsh-pilot@spectricom.local",
    "ma_email": "ma-pilot@spectricom.local",
    "profile": "htn-prediabetes-52m",
    "lane": "1",             # [PILOT-T1-TWIN-LANE-1] the FIRST lane tried; a lane with a live run moves the twin on
    "max_lane": "19",        # … up to cli.ts MAX_LANE (never down to lane 0, kept for hand runs)
    "run_tag": "t1auto",
    "pw_source_user": "647f2ffe-ce04-489e-9478-8f6e87e17f09",                # E1 synth user sit-reyes (D-S7CORE70-07)
    "psql": ["docker", "exec", "-i", "medplum-server-postgres-1", "psql", "-U", "medplum", "-d", "medplum", "-At"],
    "synth_pw_unit": "s7core34-t2-driver.service",
    "synth_pw_fallback": "~/_eos/s7core30/probe-start.sh",
    "viewport": 1008,
    "driver_port": 7786,
    "poll_s": 15,
    "task_wait_s": 480,
    "draft_wait_s": 300,     # [PILOT-T1-SIGN-STEP-1] now the whole draft's end (rate-window waits included), not its first section
    "draft_land_s": 60,      # [PILOT-T1-SIGN-STEP-1] the landed AI draft's autosave, read back by id
    "avs_wait_s": 300,       # [PILOT-T1-RELEASE-STEP-1] Finalize's after-visit summary settling (AI draft + rewrite, rate-window waits included)
    "sign_ready_s": 60,      # [PILOT-T1-SIGN-BLOCKERS-1] Sign and submit enabled once T1 has answered the bar's holds
    "rfv_wait_s": 20,        # [T1-BOOKED-REASON-1] the started visit's Reason for visit row showing the booked reason
    "add_wait_s": 45,        # [T1-ADD-PROBLEM-IN-VIEW-1] Add's condition search (its "Find condition from text" is a model call)
    "refused_owner_ids": ["824403cc", "ab0def82"],
    "refused_names": ["Vance", "Andrew", "Halvorsen"],
}
GIVENS = ["Neil", "Owen", "Carl", "Martin", "Glen", "Victor", "Dale", "Russell", "Grant", "Hugh", "Leon", "Stuart"]
FAMILIES = ["Hartwell", "Ashby", "Calder", "Dunmore", "Fairley", "Garrick", "Holloway", "Kenning", "Lockhart",
            "Merrow", "Pendry", "Thorne"]
STEPS = ["twin", "request", "booking", "intake", "rooming", "visit", "sign", "baseline", "release", "ack"]
REQUEST_TEXT = ("Hi Dr Marsh, I would like to join the Longevity programme. A good friend of mine had a heart attack "
                "about six weeks ago, at 54, and with my dad's history it really shook me. Could I book the first "
                "Longevity visit? Any weekday works for me.")
FORMS = {
    "Pre-Visit Chief Complaint": [
        {"op": "fill", "sel": "main textarea", "nth": 0, "value": "I want to join the Longevity programme. A close friend had a heart attack recently and with my dad's history I want to know where I stand and what I should be doing."},
        {"op": "fill", "sel": "main textarea", "nth": 1, "value": "I take fish oil and vitamin D, and I have been trying to walk a bit more."},
        {"op": "fill", "sel": "main textarea", "nth": 2, "value": "I sit at a desk most of the day and I do not sleep great."},
    ],
    "Lifestyle & Wellness Intake": [
        {"op": "check", "label": "5-6", "exact": True},
        {"op": "click", "sel": "[role=slider]", "nth": 0, "ms": 300}, {"op": "press", "key": "Home", "ms": 200},
        *[{"op": "press", "key": "ArrowRight", "ms": 150}] * 4,
        {"op": "check", "label": "1-2", "exact": True},
        {"op": "fill", "sel": "main textarea", "nth": 0, "value": "Coffee and a muffin most mornings, lunch at my desk, a big dinner. We eat out two or three times a week."},
        {"op": "click", "sel": "[role=slider]", "nth": 1, "ms": 300}, {"op": "press", "key": "Home", "ms": 200},
        *[{"op": "press", "key": "ArrowRight", "ms": 150}] * 6,
        {"op": "check", "label": "Work", "exact": True}, {"op": "check", "label": "Health", "exact": True},
    ],
    "Current Medications Self-Report": [
        {"op": "fill", "sel": "main textarea", "nth": 0, "value": "No prescription medicines at the moment."},
        {"op": "fill", "sel": "main textarea", "nth": 1, "value": "Fish oil 1000 mg once a day. Vitamin D3 2000 IU once a day."},
        {"op": "check", "label": "Missed 3+ doses", "exact": True},
        {"op": "check", "label": "Mild side effects", "exact": True},
        {"op": "fill", "sel": "main textarea", "nth": 2, "value": "The lisinopril gave me a dry, tickly cough, so I stopped taking it about two months ago. The cough went away after that."},
    ],
}
VITALS = [("BP Systolic", "142"), ("BP Diastolic", "90"), ("Heart Rate", "78"), ("Weight", "92.4"), ("Waist", "102")]
ACK_EXT = "https://spectricom.com/fhir/StructureDefinition/avs-acknowledge-state"
RELEASED_EXT = "urn:spectricom:ext:released-to-patient"
ATTEST_SEL = '[data-testid="ai-attest-checkbox"]'   # FinalizeBottomBar's attest box (only when the note has AI content)
# [PILOT-T1-RELEASE-STEP-1] FinalizeAvsSection shows "Download visit summary (PDF)" only when `!readOnly && avs` — `avs` is
# the summary text Sign keeps (executeFinalizeEncounter's avsText); unset, the sign keeps none (VISIT-TRUTH-1 V3).
AVS_READY_SEL = '[data-testid="finalize-avs-section"] button:has-text("Download visit summary (PDF)")'
AVS_TEXT_CATEGORY = "http://terminology.hl7.org/CodeSystem/communication-category|instruction"
RELEASE_SEL = '[data-testid="signed-summary-release"]'   # SignedSummarySection: disabled={empty || !payload}
RELEASE_READY_SEL = RELEASE_SEL + ":not([disabled])"
# [PILOT-T1-SIGN-BLOCKERS-1] FinalizeBottomBar (clinical-mp a170c00e) disables Sign and submit while any hold stands:
# submitting || checkPending || attest || check || question || restore || marks || cssrs || medRec || hardStop. T1 answers
# the ones a clinician answers on Finalize (the note check's acknowledgement box, the "I reviewed them" of AI text a reload
# could not mark again; Enrol, attest and the AI lines as before), then waits for the button ENABLED by its test id.
SIGN_BTN_SEL = '[data-testid="encounter-sign-button"]'
SIGN_READY_SEL = SIGN_BTN_SEL + ":not([disabled])"
CHECK_ACK_SEL = '[data-testid="soap-check-ack-checkbox"]'   # checkAckLabel: "I have reviewed the flag" / "… all N flags" / …
RESTORE_SEL = '[data-testid="ai-marks-restore-reviewed"]'   # AiMarksRestoreBanner's "I reviewed them"
# [PILOT-T1-AI-LINES-REREVIEW-1] (S7-CORE-91 Lane PR1) Finalize raises AI-line marks of its own (FinalizePage.tsx
# addNewAiLineMarks: residualAiLineMarks — PLAN-LINE-RESIDUAL-MARK-1, K9 b — and the out-of-date medicine / intervention
# marks): a Remove that took only a mark's own words ("using proper technique") leaves the rest of the AI's Plan line, and
# the NEXT Finalize marks that rest "Please confirm". The refresh to c94588ce (03:48 ET 12-20, twin Patient/8a662e4d)
# rolled back at sign 6/10: T1's one review had answered every mark it was shown (draft DocumentReference/ad903cb7: open 0,
# resolved 9), then Finalize held Sign on "AI line · Plan · Essential (primary) hypertension" — the rest "Start home
# blood-pressure monitoring: two readings in the morning and two in the evening," — and T1 never went back to it. A
# 'marks' hold standing at Sign is reviewed again through the bar's own button (FinalizeBottomBar sign-blocker-marks →
# the visit page at the first open line), at most AI_LINE_REVIEW_ROUNDS more times; still standing → FAIL as before.
MARKS_BLOCKER_SEL = '[data-testid="sign-blocker-marks"]'
AI_LINE_REVIEW_ROUNDS = 2
# [PILOT-T1-SIGN-PROPOSALS-1] (S7-CORE-86 Lane PR2) a press on Sign while a proposed problem stands unanswered opens the
# Sign step's interstitial and signs nothing (FinalizePage handleSubmit → sign-blockers.ts pressOutcome 'confirm' →
# FinalizeBottomBar `sign-icd-warning`: "Proposed, not answered: <label>" with Add / Dismiss / Keep under General, then
# "Sign anyway"). Since clinical-mp f0720a86 (K4 c, 12-12) a proposal's Dismiss asks a reason (ProposalDismiss.tsx:
# Dismiss → "Reason for dismissing" → "Confirm dismiss"), so the AI-line loop's one Dismiss press no longer dismisses it:
# the refreshes to 776afff3 (16:12 ET) and 73c9ccdc (18:34 ET 12-16) pressed Sign into the interstitial and signed nothing
# (Encounter/e6bef403 in progress, its draft's proposedProblems 3 unanswered; the 5d7490b6 PASS dismissed all 3). T1
# answers each proposal there as that PASS did — Dismiss — now with a reason its visit transcript supports
# (pilot_t1_notes.txt: "I'll go through the plan with you on screen, the baseline tests, the blood pressure options we
# talked about, and the sleep question, and we'll decide the next steps together"), reads each dismissal back by the
# draft's id, and presses Sign again. Never "Sign anyway" (K9 a, SAFETY) nor "Continue without codes".
SIGN_WARNING_SEL = '[data-testid="sign-icd-warning"]'
PROPOSAL_REASON_LABEL = "Reason for dismissing"   # proposal-dismiss-words.json reasonLabel
PROPOSAL_DISMISS_REASON = "Discussed in the visit; next steps to decide with the patient at the plan review"
# the safety holds T1 never clears: standing at Sign they are a product or journey fault, named as such (the journey
# completes the reconciliation on the visit page; its intake has no C-SSRS item 9; it stages no Longevity suggestion)
SAFETY_HOLDS = {"cssrs": "C-SSRS item 9 assessment", "med-rec": "medication reconciliation",
                "hard-stop-unassessed": "Longevity hard stop unanswered"}
# [PILOT-T1-SHADOW-BOOKING-1] (S7-CORE-86 Lane PR) HX-9 shadow mode (clinical-mp SHD1 e171fd32; E-4 put the pilot practice's
# agents in shadow): with agent-front-desk message-triage in shadow the daemon computes the schedule request, stores it as
# one AuditEvent (type agent-shadow-output, tag shadow, entity the request) and writes NO Task, so step 2's wait for the
# Task ran out ("not found within 480 s": refresh to 307144a8 rolled back 13:27 ET 12-16, c4c84b08 at 03:46 ET). Read as
# clinical-mp reads them: practiceAgentModes.ts (the modes), practice-agent-switches.ts (their Basic), shadow-output.ts.
PRACTICE_PREFS_CODE = "urn:spectricom:provider-component-config|practice-encounter-prefs"
AGENT_MODES_EXT = "urn:spectricom:practice-agent-modes"
# AGENT-PRACTICE-GATE-1b+1c1 (clinical-mp ef91ab21, 12-13): each agent acts for a practice only when the practice's switch
# is on (practiceAgents.ts; not listed / malformed = off). Before E-4 the pilot practice had none on — the 12-14 refresh to
# 1199e4ce rolled back at this step the same way ("Phase A model off … left for a person", p2-daemon.log 08:49Z).
PRACTICE_AGENTS_EXT = "urn:spectricom:practice-agents"
TRIAGE = "agent-triage-capture"
AGENT_CASE_TYPES = {"message-triage": ("agent-triage-capture", "agent-front-desk"), "follow-up-offer": ("agent-front-desk",)}
SHADOW_OUTPUT_TYPE = ("urn:spectricom:agentic-ops", "agent-shadow-output")
SHADOW_TAG = ("urn:spectricom:agentic-ops:mode", "shadow")
SHADOW_DETAIL = "shadow-output"
FRONT_DESK = "agent-front-desk"


def parse_agent_modes(raw):
    """practiceAgentModes.ts parsePracticeAgentModes: none → {}; malformed JSON or not an object → 'unreadable';
    unknown agent / case pairs and values other than shadow / live dropped."""
    if not raw:
        return {}
    try:
        parsed = json.loads(raw)
    except ValueError:
        return "unreadable"
    if not isinstance(parsed, dict):
        return "unreadable"
    modes = {}
    for agent, cases in parsed.items():
        if not isinstance(cases, dict):
            continue
        for case, mode in cases.items():
            if agent in AGENT_CASE_TYPES.get(case, ()) and mode in ("shadow", "live"):
                modes.setdefault(agent, {})[case] = mode
    return modes


def parse_practice_switches(raw) -> dict:
    """practiceAgents.ts parsePracticeAgentsLayer: agent id -> bool; malformed or none -> {} (every agent off)."""
    try:
        parsed = json.loads(raw) if raw else {}
    except ValueError:
        return {}
    if not isinstance(parsed, dict):
        return {}
    return {k: v for k, v in parsed.items() if re.fullmatch(r"agent-[a-z0-9-]{1,48}", str(k)) and isinstance(v, bool)}


def agent_mode(modes, agent: str, case: str) -> str:
    """practiceAgentModes.ts agentMode: 'unreadable' → shadow (fail toward no action); a pair not set → live."""
    if modes == "unreadable":
        return "shadow"
    return (modes or {}).get(agent, {}).get(case, "live")


def shadow_output(event: dict):
    """shadow-output.ts readShadowOutput: the output an agent-shadow-output AuditEvent carries, else None."""
    t = event.get("type") or {}
    if (t.get("system"), t.get("code")) != SHADOW_OUTPUT_TYPE:
        return None
    raw = next((d.get("valueString") for e in event.get("entity") or [] for d in e.get("detail") or []
                if d.get("type") == SHADOW_DETAIL), None)
    try:
        out = json.loads(raw or "")
    except ValueError:
        return None
    ok = isinstance(out, dict) and out.get("v") == 1 and isinstance(out.get("agentId"), str) \
        and isinstance(out.get("target"), str)
    return out if ok else None


class StepFail(Exception):
    pass


# [PILOT-T1-TWIN-LANE-1] cli.ts seedRun's refusal when its run tag + lane already has a live run in this tree (liveConflicts):
# `refused: run <id>[, <id>…] (run tag <tag>, lane <n>) is not reset; reset it first (…)`
LANE_BUSY_RE = re.compile(r"refused: run (\S+(?:, \S+)*) \(run tag (\S+), lane (\d+)\) is not reset")


class LaneBusy(StepFail):
    """The l-enrol CLI refused a lane: a live (not reset) run of this run tag holds it. The twin moves to the next lane."""
    def __init__(self, sub: str, runs: list):
        super().__init__(f"journey:l-enrol {sub}: run {', '.join(runs)} is not reset")
        self.runs = runs


# ── [T1-CHECK-REPORT-ONLY-1] checks inside a step: report-only until their first pass ──────────────────────────
# A check is a named look a step takes beside its own read-backs (the escaped-defect gates of report control C31). The
# boot card's T-levels rule: a new pilot T1 step is report-only until its first pass — so a check that has never passed
# is recorded (PASS / FAIL, its words, its evidence) and never fails its step; once it has passed in any t1-*.json report
# in the work dir (as pilot_refresh.green_steps reads steps, ROLLBACK-CHECK-REPORT-ONLY-1) it GATES: its FAIL fails the
# step, and pilot_refresh then rolls back as for any green step. PILOT_T1_REPORT_ONLY=off ⇒ every check gates.
CHECK_NAMES = ("booked_reason", "add_problem_in_view")


def green_checks() -> set:
    """The check names that have passed at least once: a PASS in any t1-*.json report's "checks" in the work dir."""
    out = set()
    for p in sorted(pr.work_dir().glob("t1-*.json")):
        for c in (pr.read_json(p).get("checks") or []):
            if isinstance(c, dict) and c.get("outcome") == "PASS" and c.get("name"):
                out.add(str(c["name"]))
    return out


def checks_gate_all() -> bool:
    return os.environ.get(pr.REPORT_ONLY_ENV, "").strip().lower() == "off"


def norm_words(s) -> str:
    return " ".join(str(s or "").lower().split())


def reason_words(res: dict) -> list:
    """[T1-BOOKED-REASON-1] an Encounter's / Appointment's reasonCode as words: each code's text, else its display."""
    out = []
    for c in res.get("reasonCode") or []:
        w = c.get("text") or next((d.get("display") for d in c.get("coding") or [] if d.get("display")), "")
        if str(w).strip():
            out.append(str(w).strip())
    return out


# [T1-BOOKED-REASON-1] the Subjective's Reason for visit row (SubjectiveSection → SectionEditor idPrefix "subjective": a
# real <textarea> in `subjective-row-reason-for-visit`); the whole Subjective's text when the row is not there (free text)
RFV_ROW_SEL = '[data-testid="subjective-row-reason-for-visit"] textarea'
SUBJECTIVE_SEL = '[data-testid="section-subjective"]'
# [T1-ADD-PROBLEM-IN-VIEW-1] EncounterSectionsLayout's proposed problems and the block an Add puts on the visit
PROPOSAL_ADD_PREFIX = "proposed-problem-add-"
PROBLEM_BLOCK_PREFIX = "problem-block-"
SEED_PICK = '[data-testid^="condition-seed-candidate-"]'                        # IcdCodeSearch: "From the visit notes"
ROW_PICK = '[data-testid^="condition-search-modal-row-"]:not([aria-disabled])'  # IcdCodeSearch testId condition-search-modal
UNDO_ADD_SEL = '[data-testid="chip-kebab-action-undo-add"]'                    # ChipKebabMenu UNDO_ADD_LABEL
IN_VIEW_MIN_PX = 40     # at least this much of the added block (or all of a shorter one) on screen


def note_json(doc: dict) -> dict:
    """An encounter-draft-v2 DocumentReference's note (its first readable base64 JSON attachment); unreadable → {}."""
    note = {}
    for c in doc.get("content") or []:
        try:
            note = json.loads(base64.b64decode((c.get("attachment") or {}).get("data") or ""))
            break
        except (ValueError, TypeError):
            continue
    return note if isinstance(note, dict) else {}


def css_attr(v) -> str:
    """[PILOT-T1-SIGN-PROPOSALS-1] a value inside a CSS attribute selector's double quotes (a proposal id is its label)."""
    return str(v).replace("\\", "\\\\").replace('"', '\\"')


def note_ai(doc: dict) -> dict:
    """[PILOT-T1-SIGN-STEP-1] what the AI whole-note draft left in an encounter-draft-v2 DocumentReference (its base64
    JSON attachment): {spans: AI span count, sections: their section ids, plan: any Plan text}. Unreadable → nothing."""
    note = note_json(doc)
    spans = [s for s in note.get("aiSpans") or [] if isinstance(s, dict)]
    plan = any(str(p.get("content") or "").strip() for p in note.get("plan") or [] if isinstance(p, dict)) \
        or bool(str(note.get("planNotes") or "").strip())
    return {"spans": len(spans), "sections": sorted({str(s.get("sectionId")) for s in spans}), "plan": plan}


def t1_config(overrides: Optional[dict] = None) -> dict:
    cfg = dict(T1_DEFAULTS)
    cfg.update(overrides or {})
    for k, v in list(cfg.items()):
        if isinstance(v, str) and v.startswith("~/"):
            cfg[k] = str(pr.HOME / v[2:])
    return cfg


def env_file(path: str) -> dict:
    d = {}
    try:
        for ln in Path(path).read_text(encoding="utf-8").splitlines():
            if "=" in ln and not ln.lstrip().startswith("#"):
                k, v = ln.strip().split("=", 1)
                d[k] = v.strip().strip("'\"")
    except OSError:
        pass
    return d


# ── the pilot's FHIR, read through its admin client (GET only, but for the token) ─────────────────────────────

class Fhir:
    def __init__(self, cfg: dict):
        self.base = cfg["medplum"]
        e = env_file(cfg["p2_env"])
        self._cid, self._sec = e.get("P2_ADMIN_CLIENT_ID", ""), e.get("P2_ADMIN_CLIENT_SECRET", "")
        self._tok, self._at = None, 0.0

    def token(self) -> str:
        if self._tok and time.time() - self._at < 1200:
            return self._tok
        if not self._cid or not self._sec:
            raise StepFail("no pilot admin client in the p2 env file (P2_ADMIN_CLIENT_ID / _SECRET)")
        body = urllib.parse.urlencode({"grant_type": "client_credentials", "client_id": self._cid,
                                       "client_secret": self._sec}).encode()
        with urllib.request.urlopen(urllib.request.Request(self.base + "oauth2/token", data=body), timeout=20) as r:
            self._tok, self._at = json.load(r)["access_token"], time.time()
        return self._tok

    def get(self, path: str) -> dict:
        req = urllib.request.Request(self.base + "fhir/R4/" + path, headers={"Authorization": "Bearer " + self.token()})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            raise StepFail(f"GET {path.split('?')[0]} → HTTP {e.code}")

    def search(self, rtype: str, **params) -> list:
        # based_on → based-on, part_of → part-of; _sort / _count / _tag keep their leading underscore
        q = urllib.parse.urlencode({(k if k.startswith("_") else k.replace("_", "-")): v for k, v in params.items()})
        b = self.get(f"{rtype}?{q}")
        return [e["resource"] for e in b.get("entry", []) if "resource" in e]


# ── the browser driver ────────────────────────────────────────────────────────────────────────────────────────

def synth_pw_source(cfg: dict, host: pr.Host) -> tuple:
    """[T1-SYNTH-PW-EMPTY-FALLBACK-1] (the E1 synthetic password, where it came from: "unit" | "probe script" | "none",
    the unit's state: "set" | "empty" | "absent" | "unreadable"). An EMPTY value in the T2 driver unit (an earlier rebuild
    wrote it empty — SCA-T1-T2DRIVER-SYNTH-PW-EMPTY-1) or an Environment line shlex cannot split falls through to the probe
    script, as ~/_eos/s7core46/t2-rebuild.sh:15-19 does since 11-26. The value is never printed or logged."""
    r = host.run(["systemctl", "--user", "show", cfg["synth_pw_unit"], "-p", "Environment", "--value"])
    unit = "absent"
    try:
        toks = shlex.split(r.stdout or "")
    except ValueError:
        toks, unit = [], "unreadable"
    for tok in toks:
        if tok.startswith("SYNTH_PW="):
            if tok.split("=", 1)[1]:
                return tok.split("=", 1)[1], "unit", "set"
            unit = "empty"
    m = re.search(r"SYNTH_PW=(\S+)", Path(cfg["synth_pw_fallback"]).read_text(encoding="utf-8")
                  if Path(cfg["synth_pw_fallback"]).is_file() else "")
    return (m.group(1), "probe script", unit) if m else ("", "none", unit)


def synth_pw(cfg: dict, host: pr.Host) -> str:
    """The E1 synthetic password, from the T2 driver unit's environment (else the probe script); never printed."""
    return synth_pw_source(cfg, host)[0]


class Ui:
    def __init__(self, cfg: dict, rcfg: dict, tree: Path, host: pr.Host, log_path: Path):
        self.cfg, self.rcfg, self.tree, self.host, self.log_path = cfg, rcfg, tree, host, log_path
        self.proc = None
        self.url = f"http://127.0.0.1:{cfg['driver_port']}/"

    def start(self) -> None:
        pw = synth_pw(self.cfg, self.host)
        if not pw:
            raise StepFail("no E1 synth password found (T2 driver unit env / probe script) — cannot sign in")
        play = self.tree / "node_modules" / "@playwright" / "test" / "index.mjs"
        if not play.is_file():
            raise StepFail(f"{play} missing — the pilot tree has no playwright")
        env = pr.node_env(self.rcfg, {"SYNTH_PW": pw, "T1_PLAYWRIGHT": str(play), "T1_APP": self.rcfg["app_url"],
                                      "T1_PORT": str(self.cfg["driver_port"]), "T1_VIEWPORT": str(self.cfg["viewport"])})
        out = open(self.log_path, "a", encoding="utf-8")
        self.proc = subprocess.Popen(["nice", "-n", "10", "node", str(Path(__file__).resolve().parent /
                                                                          "pilot_t1_driver.mjs")],
                                     env=env, stdout=out, stderr=subprocess.STDOUT, start_new_session=True)
        for _ in range(60):
            if self.proc.poll() is not None:
                raise StepFail(f"the driver exited {self.proc.returncode} (log {self.log_path})")
            try:
                self.op({"op": "errors"}, timeout=5)
                return
            except Exception:
                time.sleep(1)
        raise StepFail("the driver did not answer within 60 s")

    def op(self, cmd: dict, timeout: int = 600) -> dict:
        req = urllib.request.Request(self.url, data=json.dumps(cmd).encode(), headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.load(r)

    def stop(self) -> None:
        if self.proc and self.proc.poll() is None:
            try:
                os.killpg(self.proc.pid, signal.SIGTERM)   # its own process group (start_new_session) — never a pattern
                self.proc.wait(timeout=20)
            except (OSError, subprocess.TimeoutExpired):
                try:
                    os.killpg(self.proc.pid, signal.SIGKILL)
                except OSError:
                    pass


# ── the journey ───────────────────────────────────────────────────────────────────────────────────────────────

class Journey:
    def __init__(self, cfg: dict, rcfg: dict, sha: str, ui, fhir, host: pr.Host, log, tree: Path, clock=None):
        self.cfg, self.rcfg, self.sha, self.ui, self.fhir, self.host, self.log = cfg, rcfg, sha, ui, fhir, host, log
        self.tree, self.clock = tree, clock or time.monotonic
        self.ctx = {}
        self.ev = {}       # this step's evidence (resource ids)
        self.step = None   # [T1-CHECK-REPORT-ONLY-1] the step running (run_journey sets it)
        self.checks = []   # [T1-CHECK-REPORT-ONLY-1] every check taken this run, in order
        self.green = set()   # check names green once (run_journey reads them before the run)

    # helpers
    def do(self, cmd: dict, optional: bool = False) -> dict:
        r = self.ui.op(cmd)
        if r.get("error") and not optional:
            raise StepFail(f"UI {cmd.get('op')} {cmd.get('text') or cmd.get('label') or cmd.get('sel') or cmd.get('path') or ''}"
                           f": {str(r['error'])[:220]}")
        return r

    def login(self, who: str) -> None:
        email = {"member": self.ctx.get("email"), "clinician": self.cfg["clinician_email"],
                 "ma": self.cfg["ma_email"]}[who]
        self.do({"op": "newctx"})
        r = self.do({"op": "uilogin", "path": "/portal/signin" if who == "member" else "/signin", "email": email})
        if "signin" in str(r.get("url", "")):
            raise StepFail(f"{who} sign-in did not leave the sign-in page ({r.get('url')})")

    def poll(self, what: str, fn, wait_s: int):
        end = self.clock() + wait_s
        while True:
            got = fn()
            if got:
                return got
            if self.clock() >= end:
                raise StepFail(f"read-back: {what} not found within {wait_s} s")
            self.host.sleep(self.cfg["poll_s"])

    def read(self, ref: str) -> dict:
        res = self.fhir.get(ref)
        if res.get("resourceType") + "/" + res.get("id", "") != ref:
            raise StepFail(f"read-back: {ref} came back as {res.get('resourceType')}/{res.get('id')}")
        if ref not in self.ev.setdefault("read", []):
            self.ev["read"].append(ref)
        return res

    def since(self, res: dict) -> bool:
        return str((res.get("meta") or {}).get("lastUpdated", "")) >= self.ctx["since"]

    @property
    def pid(self) -> str:
        return self.ctx["patient"]

    # [T1-CHECK-REPORT-ONLY-1] ───────────────────────────────────────────────────────────────────────────────────
    def check(self, name: str, fn) -> dict:
        """Take check `name` (fn(evidence) raises on a miss). Report-only until it has passed once (self.green): its FAIL is
        recorded and logged, never raised. Green once (or PILOT_T1_REPORT_ONLY=off): its FAIL fails the step."""
        gating = checks_gate_all() or name in self.green
        ev = {}
        try:
            fn(ev)
            out = {"name": name, "step": self.step, "outcome": "PASS", "gating": gating, "evidence": ev}
        except Exception as e:   # a miss, a driver error or an HTTP error: the check's words, never the step's
            out = {"name": name, "step": self.step, "outcome": "FAIL", "gating": gating, "error": str(e)[:500],
                   "evidence": ev}
        self.checks.append(out)
        mode = "gating" if gating else "report-only until its first pass"
        self.log(f"t1: check {name} {out['outcome']} ({mode}) — "
                 + (out.get("error") or json.dumps(ev, ensure_ascii=False))[:300])
        if out["outcome"] == "FAIL" and gating:
            raise StepFail(f"check {name} (green once, it gates): {out['error']}")
        return out

    def look(self, sel: str, max_n: int = 20) -> list:
        """The driver's read-only `look`: the elements `sel` matches (testid, text, value, top, height, seen px, vh)."""
        r = self.do({"op": "look", "sel": sel, "max": max_n}, optional=True)
        if r.get("error"):
            raise StepFail(f"look {sel}: {str(r['error'])[:200]}")
        items = r.get("items")
        if not isinstance(items, list):
            raise StepFail(f"look {sel}: the driver answered no items (an older pilot_t1_driver.mjs?)")
        return items

    # [T1-BOOKED-REASON-1] ───────────────────────────────────────────────────────────────────────────────────────
    def booked_reason(self) -> tuple:
        """(the reason the booking carried, where): the visit's Encounter reasonCode, else its Appointment's; (None, refs
        read) when neither has one. GET only, by id (not added to the step's own read-backs)."""
        refs = [f"Encounter/{self.ctx['enc']}"] + ([f"Appointment/{self.ctx['appt']}"] if self.ctx.get("appt") else [])
        for ref in refs:
            words = reason_words(self.fhir.get(ref))
            if words:
                return words[0], ref
        return None, " and ".join(refs)

    def reason_shown(self) -> str:
        """The Reason for visit row's text as the page shows it (the row's textarea), else the whole Subjective's text."""
        row = self.look(RFV_ROW_SEL, 1)
        if row and str(row[0].get("value") or "").strip():
            return str(row[0]["value"])
        sub = self.look(SUBJECTIVE_SEL, 1)
        return str(sub[0].get("text") or "") if sub else ""

    def read_reason(self, when: str) -> None:
        """Read the row now (polled up to rfv_wait_s for the booked words) into ctx['rfv'][when]; never raises."""
        rfv = self.ctx.setdefault("rfv", {})
        try:
            want, where = self.ctx.get("rfv_booked") or self.booked_reason()
            self.ctx["rfv_booked"] = (want, where)
            end = self.clock() + self.cfg["rfv_wait_s"]
            while True:
                shown = self.reason_shown()
                if not want or norm_words(want) in norm_words(shown) or self.clock() >= end:
                    break
                self.host.sleep(2)
            rfv[when] = shown[:300]
        except Exception as e:
            rfv[when] = None
            rfv[f"{when}_error"] = str(e)[:200]

    def check_booked_reason(self, ev: dict) -> None:
        """SCA-RFV-01/-02 re-seen at Dr K's T3 (12-19 F12): the booked reason in the started visit's Reason for visit row
        as Start visit leaves it, and still there after the whole-note draft (clinical-mp BOOKED-REASON-GATE-1)."""
        want, where = self.ctx.get("rfv_booked") or (None, "")
        rfv = self.ctx.get("rfv") or {}
        ev.update(booked=want, source=where, at_start=rfv.get("start"), after_draft=rfv.get("draft"))
        for when in ("start", "draft"):
            if rfv.get(f"{when}_error"):
                raise StepFail(f"the Reason for visit was not read {'at Start visit' if when == 'start' else 'after the draft'}"
                               f": {rfv[f'{when}_error']}")
        if not want:
            raise StepFail(f"the booking carried no reason ({where}: no reasonCode) — nothing to check the row against; "
                           f"the T1 booking path wrote none (SCA-RFV-02 then has the AI propose one)")
        missing = [w for w, k in (("as Start visit leaves it", "start"), ("after the whole-note draft", "draft"))
                   if norm_words(want) not in norm_words(rfv.get(k))]
        if missing:
            raise StepFail(f"the booked reason \"{want[:80]}\" ({where}) is not in the Reason for visit "
                           f"{' nor '.join(missing)} — it reads \"{str(rfv.get('start') or '')[:80]}\" at start, "
                           f"\"{str(rfv.get('draft') or '')[:80]}\" after the draft (SCA-RFV-01/-02 again)")

    # [T1-ADD-PROBLEM-IN-VIEW-1] ─────────────────────────────────────────────────────────────────────────────────
    def wait_look(self, sel: str, pred, wait_s: int, what: str) -> list:
        end = self.clock() + wait_s
        while True:
            got = [i for i in self.look(sel) if pred(i)]
            if got:
                return got
            if self.clock() >= end:
                raise StepFail(f"{what} not seen within {wait_s} s")
            self.host.sleep(1.5)

    def check_add_problem_in_view(self, ev: dict) -> None:
        """SCA-T3-ADD-PROBLEM-OFFSCREEN-1 re-seen at Dr K's T3 (12-19 F7): a proposed problem's Add → a pick → the block it
        put on the visit is on screen (clinical-mp ADD-PROBLEM-SCROLL-TO-ADDED-1). Then "Undo add — back to proposed"
        (UNDO-PROPOSAL-ADD-1), so the journey signs the note it would have signed without the check."""
        adds = [i for i in self.look(f'[data-testid^="{PROPOSAL_ADD_PREFIX}"]')
                if str(i.get("testid", "")).startswith(PROPOSAL_ADD_PREFIX) and not i.get("disabled")]
        if not adds:
            raise StepFail("the whole-note draft left no proposed problem with an Add — nothing to add")
        add = next((i for i in adds if norm_words(i.get("text")) == "add"), adds[0])
        pid = add["testid"][len(PROPOSAL_ADD_PREFIX):]
        row = f'[data-testid="proposed-problem-{pid}"]'
        before = {i.get("testid") for i in self.look(f'[data-testid^="{PROBLEM_BLOCK_PREFIX}"]', 200)}
        ev.update(proposal=pid, add=add.get("text"))
        self.do({"op": "click", "sel": f'[data-testid="{PROPOSAL_ADD_PREFIX}{pid}"]', "ms": 2500})
        try:
            picks = self.wait_look(f"{row} {SEED_PICK}, {row} {ROW_PICK}", lambda i: i.get("testid"),
                                   self.cfg["add_wait_s"], f"the condition search under proposal {pid} (a pick)")
            ev["picked"] = picks[0]["testid"]
            self.do({"op": "click", "sel": f'{row} [data-testid="{picks[0]["testid"]}"]', "ms": 2500})
            fresh = self.wait_look(f'[data-testid^="{PROBLEM_BLOCK_PREFIX}"]',
                                   lambda i: i.get("testid") and i.get("testid") not in before, 20,
                                   f"the problem block an Add of proposal {pid} puts on the visit")
        except Exception:
            self.do({"op": "press", "key": "Escape", "ms": 800}, optional=True)   # close a search left open, then the miss
            raise
        block = min((i["testid"] for i in fresh), key=len)    # the block itself, not a part of it
        self.do({"op": "wait", "ms": 2500}, optional=True)    # the smooth scroll ends
        b = (self.look(f'[data-testid="{block}"]', 1) or [{}])[0]
        seen, height = int(b.get("seen") or 0), int(b.get("height") or 0)
        ev.update(block=block, seen_px=seen, height_px=height, top_px=b.get("top"), window_px=b.get("vh"))
        undo = not self.do({"op": "click", "sel": f'[data-testid="{block}"] button[aria-label="Chip actions"]', "ms": 1200},
                           optional=True).get("error")
        undo = undo and not self.do({"op": "click", "sel": UNDO_ADD_SEL, "ms": 2500}, optional=True).get("error")
        undo = undo and not self.do({"op": "waitsel", "sel": f'[data-testid="{block}"]', "state": "detached", "ms": 15000},
                                    optional=True).get("error")
        ev["undone"] = bool(undo)
        if height <= 0 or seen < min(IN_VIEW_MIN_PX, height):
            raise StepFail(f"the problem an Add put on the visit ({block}, proposal {pid}) is off-screen: {seen} px of "
                           f"{height} on screen (top {b.get('top')} in a {b.get('vh')} px window) — "
                           f"SCA-T3-ADD-PROBLEM-OFFSCREEN-1 again")

    # 0 ───────────────────────────────────────────────────────────────────────────────────────────────────────────
    def twin(self) -> None:
        for bad in self.cfg["refused_owner_ids"]:
            if bad in self.cfg["owner"] or bad in self.cfg["journey_practice_owner"]:
                raise StepFail(f"owner {bad}… is refused (never Dr K's live account)")
        st = pr.read_json(pr.state_path())
        seq = int(st.get("t1_seq") or 0)
        for k in range(len(GIVENS) * len(FAMILIES)):
            i = seq + k
            given, family = GIVENS[i % len(GIVENS)], FAMILIES[(i // len(GIVENS)) % len(FAMILIES)]
            if not self.fhir.search("Patient", given=given, family=family, _count="1"):
                break
        else:
            raise StepFail("every twin name is taken on the pilot")
        st["t1_seq"] = i + 1
        pr.write_json(pr.state_path(), st)
        if any(n in (given, family) for n in self.cfg["refused_names"]):
            raise StepFail(f"refused twin name {given} {family}")
        stamp = datetime.now().strftime("%Y%m%d%H%M")
        self.ctx.update(given=given, family=family,
                        email=f"t1.{given}.{family}.{stamp}-pilot@patient.spectricom.local".lower())
        t = (datetime.now() + timedelta(days=1)).strftime("%Y-%m-%d")
        out = self.seed_lane(["--profile", self.cfg["profile"], "--stage", "history", "--t", t, "--at", "12:00",
                              "--owner", self.cfg["owner"], "--run-tag", self.cfg["run_tag"],
                              "--given", given, "--family", family])
        m = re.search(rf"\b({re.escape(self.cfg['run_tag'])}-\d+)\b", out)
        p = re.search(r"Patient/([0-9a-f-]{36})", out)
        if not m or not p or "0 violations" not in out:
            raise StepFail("seed: no run id / Patient id, or invariants not 0 violations")
        self.ctx.update(run=m.group(1), patient=p.group(1))
        self.ev["run"] = m.group(1)
        with tempfile.TemporaryDirectory(prefix="t1-") as td:
            os.chmod(td, 0o700)
            e = env_file(self.cfg["p2_env"])
            af = Path(td) / "admin.env"
            af.write_text(f"MEDPLUM_BASE_URL={self.cfg['medplum']}\nMEDPLUM_CLIENT_ID={e.get('P2_ADMIN_CLIENT_ID', '')}\n"
                          f"MEDPLUM_CLIENT_SECRET={e.get('P2_ADMIN_CLIENT_SECRET', '')}\n"
                          f"JOURNEY_PRACTICE_OWNER={self.cfg['journey_practice_owner']}\n")
            os.chmod(af, 0o600)
            out = self.cli(["member", "--run", self.ctx["run"], "--email", self.ctx["email"], "--apply"], str(af))
        u = re.findall(r"User/([0-9a-f-]{36})", out)
        if not u:
            raise StepFail("member: no User id in the invite's output")
        self.ctx["user"] = u[-1]
        self.pw_copy(self.ctx["user"])
        pat = self.read(f"Patient/{self.pid}")
        name = (pat.get("name") or [{}])[0]
        if name.get("family") != family or given not in (name.get("given") or []):
            raise StepFail(f"read-back: Patient/{self.pid} is not {given} {family}")
        if not any(t.get("code") == self.ctx["run"] for t in (pat.get("meta") or {}).get("tag") or []):
            raise StepFail(f"read-back: Patient/{self.pid} does not carry the run tag {self.ctx['run']}")
        self.ev.update(patient=f"Patient/{self.pid}", user=f"User/{self.ctx['user']}", email=self.ctx["email"])

    def seed_lane(self, common: list) -> str:
        """[PILOT-T1-TWIN-LANE-1] plan → seed on the first lane from cfg `lane` up to `max_lane` that no live run of this
        run tag holds in this pilot tree (cli.ts liveConflicts: one live run per run tag + lane per tree — a refresh
        retried on the same sha reuses its tree, so the earlier run's live list refused lane 1 at 00:47 ET 12-09). A
        lane refused as "is not reset" (by plan or seed) is skipped, its live runs kept in the evidence; any other
        refusal FAILS at once. Every lane taken → FAIL naming the live runs and the reset George runs: T1 resets nothing.
        Returns the seed's output; the evidence names the lane used."""
        first, last = int(self.cfg["lane"]), int(self.cfg.get("max_lane", 19))
        skipped = self.ev.setdefault("lanes_skipped", [])
        for lane in range(first, last + 1):
            args = [*common, "--lane", str(lane)]
            try:
                out = self.cli(["plan", *args], self.cfg["seed_env"])
                if "0 violations" not in out or any(n in out for n in self.cfg["refused_names"]):
                    raise StepFail("plan: not 0 violations, or it names a refused name — nothing seeded")
                out = self.cli(["seed", *args], self.cfg["seed_env"])
            except LaneBusy as e:
                skipped.append({"lane": str(lane), "live_runs": e.runs})
                nxt = f"trying lane {lane + 1}" if lane < last else "no lane left"
                self.log(f"t1: lane {lane} holds live run(s) {', '.join(e.runs)} (run tag {self.cfg['run_tag']}) — {nxt}")
                continue
            self.ev["lane"] = str(lane)
            return out
        live = "; ".join(f"lane {s['lane']}: {', '.join(s['live_runs'])}" for s in skipped)
        msg = (f"every lane {first}-{last} of run tag {self.cfg['run_tag']} holds a live run — nothing seeded; T1 resets "
               f"nothing. George: reset one (it DELETES that run's synthetic FHIR records): cd {self.tree} && npx "
               f"--no-install tsx --env-file={self.cfg['seed_env']} sit/journey/l-enrol/cli.ts reset --run <runId>, "
               f"then re-run the refresh. Live runs (all in the evidence's lanes_skipped): {live}")
        self.log(f"t1: {msg}")   # whole here; the report's error is cut at 500 characters
        raise StepFail(msg)

    def cli(self, args: list, envf: str) -> str:
        r = self.host.run(["npx", "--no-install", "tsx", f"--env-file={envf}", "sit/journey/l-enrol/cli.ts", *args],
                          cwd=str(self.tree), env=pr.node_env(self.rcfg), timeout=900)
        out = r.stdout or ""
        safe = "\n".join(ln for ln in out.splitlines() if not re.search(r"secret|password|token", ln, re.I))
        self.log(f"t1: l-enrol {args[0]} exit {r.returncode}: " + " | ".join(safe.splitlines()[-4:])[:400])
        busy = LANE_BUSY_RE.search(out)   # [PILOT-T1-TWIN-LANE-1] a live run holds this lane: the caller moves on
        if busy:
            raise LaneBusy(args[0], [x.strip() for x in busy.group(1).split(",") if x.strip()])
        if r.returncode != 0:
            raise StepFail(f"journey:l-enrol {args[0]} exit {r.returncode}")
        return out

    def pw_copy(self, user: str) -> None:
        if not re.fullmatch(r"[0-9a-f-]{36}", user):
            raise StepFail(f"bad User id {user!r}")
        psql, proj = self.cfg["psql"], self.rcfg["project"]
        r = self.host.run([*psql, "-c", f"select \"projectId\" from \"User\" where id='{user}';"])
        if (r.stdout or "").strip() != proj:
            raise StepFail(f"User/{user} is not a pilot-project user — no password written")
        bk = pr.work_dir() / "pwbak"
        bk.mkdir(parents=True, exist_ok=True)
        os.chmod(bk, 0o700)
        r = self.host.run([*psql, "-c", f"select content from \"User\" where id='{user}';"])
        (bk / f"user-{user}.json").write_text(r.stdout or "")
        os.chmod(bk / f"user-{user}.json", 0o600)
        src = self.cfg["pw_source_user"]
        self.host.run([*psql, "-c", "update \"User\" u set content = jsonb_set(u.content::jsonb, '{passwordHash}', "
                                    f"to_jsonb(s.content::jsonb->>'passwordHash'))::text from \"User\" s "
                                    f"where s.id='{src}' and u.id='{user}';"])
        r = self.host.run([*psql, "-c", "select (u.content::jsonb->>'passwordHash') = (s.content::jsonb->>'passwordHash') "
                                        f"from \"User\" u, \"User\" s where s.id='{src}' and u.id='{user}';"])
        if (r.stdout or "").strip() != "t":
            raise StepFail("the synth password hash did not land on the twin's User")
        self.ev["password"] = "E1 synth hash copied (verified equal; never printed)"

    # 1 ───────────────────────────────────────────────────────────────────────────────────────────────────────────
    def request(self) -> None:
        self.login("member")
        self.do({"op": "clicktext", "text": "Skip", "exact": True}, optional=True)
        self.do({"op": "goto", "path": "/portal/longevity-plan", "ms": 4000})
        self.do({"op": "click", "text": "Ask to join the Longevity programme", "ms": 4000})
        # [PILOT-T1-COMPOSE-MODAL-1] the compose box is a Mantine Modal, portaled outside <main> (PortalMessagesPage):
        # the request is typed into the dialog's textarea (S7-CORE-77: `main textarea` never matched; T1 FAIL 16:31 ET).
        self.do({"op": "fill", "sel": "[role=dialog] textarea", "value": REQUEST_TEXT})
        self.do({"op": "click", "text": "Send", "exact": True, "ms": 5000})
        self.readback_request()

    def readback_request(self) -> None:
        def find():
            for c in self.fhir.search("Communication", subject=f"Patient/{self.pid}", _sort="-_lastUpdated", _count="20"):
                body = " ".join(p.get("contentString", "") for p in c.get("payload") or [])
                if self.since(c) and not c.get("partOf") and "join the Longevity programme" in body:
                    return c
        c = self.poll("the member's join request (Communication)", find, 60)
        self.ctx["req"] = c["id"]
        self.read(f"Communication/{c['id']}")
        self.ev["request"] = f"Communication/{c['id']}"

    # 2 ───────────────────────────────────────────────────────────────────────────────────────────────────────────
    def practice_mode(self, agent: str, case: str):
        """[PILOT-T1-SHADOW-BOOKING-1] (mode, its Basic or None): the mode the daemon runs `agent` in for `case` on the
        pilot practice, read from the practice's preferences Basic as practice-agent-switches.ts readPracticeAgentModes
        reads it. A read that fails FAILS the step (Fhir.get); the daemon would fall to shadow, T1 does not guess."""
        practice = self.cfg["practice"]
        system, code = PRACTICE_PREFS_CODE.split("|")
        found = self.fhir.search("Basic", code=PRACTICE_PREFS_CODE, subject=practice, _count="1")
        basic = next((b for b in found if (b.get("subject") or {}).get("reference") == practice and any(
            c.get("system") == system and c.get("code") == code for c in (b.get("code") or {}).get("coding") or [])),
            None)
        ext = {e.get("url"): e.get("valueString") for e in (basic or {}).get("extension") or []}
        return (agent_mode(parse_agent_modes(ext.get(AGENT_MODES_EXT)), agent, case),
                (f"Basic/{basic['id']}" if basic else None), parse_practice_switches(ext.get(PRACTICE_AGENTS_EXT)))

    def front_desk_shadow(self, req: str):
        """[PILOT-T1-SHADOW-BOOKING-1] the front-desk agent's shadow schedule proposal on the request: an
        agent-shadow-output AuditEvent whose output is agent-front-desk / message-triage / draftSchedule on it; else None."""
        ref = f"Communication/{req}"
        for e in self.fhir.search("AuditEvent", entity=ref, _count="50"):
            out = shadow_output(e)
            if out and out.get("agentId") == FRONT_DESK and out.get("tool") == "draftSchedule" \
                    and out.get("caseType") == "message-triage" and out.get("target") == ref:
                return e
        return None

    def booking_task(self, req: str) -> dict:
        """[PILOT-T1-SHADOW-BOOKING-1] the daemon's schedule Task on the request when the practice runs agent-front-desk
        message-triage live. Waits for the Task OR the front-desk shadow proposal; never PASSES without the Task:
          live + Task → the Task · shadow + Task → FAIL (shadow acted) · a proposal → read back by id (output, tag
          shadow, practice, a visit type), no Task beside it, then FAIL — in shadow nothing is booked, so the journey cannot
          go on (named); live + proposal → FAIL (the daemon and the practice's modes disagree) · neither → FAIL as before,
          naming the practice's agent switches that are off (AGENT-PRACTICE-GATE)."""
        ref, practice = f"Communication/{req}", self.cfg["practice"]
        mode, basic, switches = self.practice_mode(FRONT_DESK, "message-triage")
        self.ev["front_desk_mode"] = f"{mode} ({practice}; {basic or 'no preferences Basic'})"
        self.ev["agent_switches"] = ", ".join(f"{a} {'on' if switches.get(a) is True else 'off'}" for a in (TRIAGE, FRONT_DESK))
        off = [a for a in (TRIAGE, FRONT_DESK) if switches.get(a) is not True]

        def found():
            t = (self.fhir.search("Task", based_on=ref) or [None])[0]
            if t:
                return "task", t
            s = self.front_desk_shadow(req)
            return ("shadow", s) if s else None
        try:
            kind, res = self.poll("the daemon's schedule Task (based-on the request)" +
                                  ("" if mode == "live" else " or the front-desk shadow proposal on it"),
                                  found, self.cfg["task_wait_s"])
        except StepFail as e:
            if off:   # still waited the whole task_wait_s: a build before the gate reads no switches
                raise StepFail(f"{e} — {practice} has {' and '.join(off)} switched off (AGENT-PRACTICE-GATE: the daemon "
                               f"runs no agent on the thread and leaves it for a person; booking needs {TRIAGE} and "
                               f"{FRONT_DESK} on, {FRONT_DESK} message-triage live)")
            raise
        if kind == "task":
            if mode == "shadow":
                raise StepFail(f"shadow mode acted: Task/{res['id']} is based on the request while {practice} runs "
                               f"agent-front-desk message-triage in shadow (no Task may be written)")
            return res
        sid = res["id"]
        ev = self.read(f"AuditEvent/{sid}")
        out = shadow_output(ev) or {}
        tags = {(t.get("system"), t.get("code")) for t in (ev.get("meta") or {}).get("tag") or []}
        if out.get("target") != ref or out.get("agentId") != FRONT_DESK or SHADOW_TAG not in tags:
            raise StepFail(f"read-back: AuditEvent/{sid} is not the front-desk shadow proposal on {ref} (tag shadow)")
        if out.get("practice") != practice:
            raise StepFail(f"read-back: AuditEvent/{sid} names practice {out.get('practice')}, not {practice}")
        visit = str((out.get("proposed") or {}).get("visitType") or "").strip()
        if not visit:
            raise StepFail(f"read-back: AuditEvent/{sid} proposes no visit type")
        task = (self.fhir.search("Task", based_on=ref) or [None])[0]
        if task:
            raise StepFail(f"shadow mode acted: Task/{task['id']} is based on the request beside the shadow proposal "
                           f"AuditEvent/{sid}")
        self.ev.update(shadow=f"AuditEvent/{sid}", proposed=visit[:80])
        if mode == "live":
            raise StepFail(f"the daemon ran agent-front-desk in shadow (AuditEvent/{sid}, no Task) while {practice} reads "
                           f"live — the daemon and the practice's modes disagree")
        raise StepFail(f"shadow: {practice} runs agent-front-desk message-triage in shadow (HX-9) — its schedule proposal "
                       f"AuditEvent/{sid} (\"{visit[:60]}\") was read back by id and no Task was written, as shadow "
                       f"requires; nothing is booked, so the journey cannot go on. Booking on the pilot needs "
                       f"agent-front-desk:message-triage=live on the practice (owner step) or a scripted person's booking")

    def booking(self) -> None:
        req = self.ctx["req"]
        task = self.booking_task(req)
        self.ctx["task"] = task["id"]
        self.login("clinician")
        self.do({"op": "goto", "path": f"/Inbox/{task['id']}", "ms": 5000})
        self.do({"op": "click", "text": "Approve & send times", "ms": 6000})
        times = self.poll("the proposed times (Communication part-of the request)", lambda: self._reply("Tap a time"), 120)
        m = re.search(r"1\)\s*(.+?)(?:\s{2,}|\s+2\)|\n|$)", " ".join(p.get("contentString", "") for p in times.get("payload") or []))
        if not m:
            raise StepFail("read-back: the proposed-times message lists no first time")
        first = m.group(1).strip()
        self.ev["times"] = f"Communication/{times['id']}"
        self.login("member")
        self.do({"op": "goto", "path": f"/portal/messages/{req}", "ms": 5000})
        self.do({"op": "click", "text": first, "exact": True, "ms": 6000})
        pick = self.poll(f"the member's pick ({first})", lambda: self._reply(f"I'd like {first}"), 120)
        self.ev["pick"] = f"Communication/{pick['id']}"
        self.poll("the schedule Task updated with the member's pick",
                  lambda: "patient chose" in str(self.read(f"Task/{task['id']}").get("description", "")),
                  self.cfg["task_wait_s"])
        self.login("clinician")
        self.do({"op": "goto", "path": f"/Inbox/{task['id']}", "ms": 5000})
        self.do({"op": "select", "sel": "main select", "value": {"label": "Longevity initial consultation"}})
        self.do({"op": "click", "text": "Approve & book", "ms": 8000})

        def appt():
            for a in self.fhir.search("Appointment", patient=f"Patient/{self.pid}", _sort="-_lastUpdated", _count="5"):
                codes = [c.get("code") for c in ((a.get("appointmentType") or {}).get("coding") or [])]
                if self.since(a) and "longevity-initial" in codes and a.get("status") == "booked":
                    return a
        a = self.poll("the booked Longevity initial Appointment", appt, 120)
        self.ctx["appt"] = a["id"]
        self.read(f"Appointment/{a['id']}")
        t = self.read(f"Task/{task['id']}")
        if t.get("status") != "completed":
            raise StepFail(f"read-back: Task/{task['id']} is {t.get('status')}, not completed, after Approve & book")
        self.ev.update(task=f"Task/{task['id']}", appointment=f"Appointment/{a['id']}", slot=first)

    def _reply(self, needle: str):
        for c in self.fhir.search("Communication", part_of=f"Communication/{self.ctx['req']}", _sort="-_lastUpdated",
                                  _count="20"):
            if needle in " ".join(p.get("contentString", "") for p in c.get("payload") or []):
                return c

    # 3 ───────────────────────────────────────────────────────────────────────────────────────────────────────────
    def intake(self) -> None:
        self.login("member")
        for title, ops in FORMS.items():
            self.do({"op": "goto", "path": "/portal/forms", "ms": 5000})
            self.do({"op": "clicktext", "text": title, "exact": True, "ms": 5000})
            for o in ops:
                self.do(o)
            self.do({"op": "wait", "ms": 2500})
            self.do({"op": "click", "text": "Submit form", "ms": 6000})
        self.readback_intake()

    def readback_intake(self) -> None:
        def three():
            got = [q for q in self.fhir.search("QuestionnaireResponse", subject=f"Patient/{self.pid}",
                                               _sort="-_lastUpdated", _count="20")
                   if self.since(q) and q.get("status") == "completed"]
            return got if len(got) >= 3 else None
        qrs = self.poll("3 completed intake QuestionnaireResponses", three, 60)
        for q in qrs[:3]:
            self.read(f"QuestionnaireResponse/{q['id']}")
        self.ev["intake"] = [f"QuestionnaireResponse/{q['id']}" for q in qrs[:3]]

    # 4 ───────────────────────────────────────────────────────────────────────────────────────────────────────────
    def find_encounter(self) -> None:
        def enc():
            for e in self.fhir.search("Encounter", patient=f"Patient/{self.pid}", _sort="-_lastUpdated", _count="10"):
                codes = [c.get("code") for t in e.get("type") or [] for c in t.get("coding") or []]
                appts = [a.get("reference") for a in e.get("appointment") or []]
                if f"Appointment/{self.ctx.get('appt')}" in appts or (self.since(e) and "longevity-initial" in codes):
                    return e
        e = self.poll("the visit's Encounter", enc, 60)
        self.ctx["enc"] = e["id"]

    def rooming(self) -> None:
        self.find_encounter()
        self.login("ma")
        self.do({"op": "goto", "path": f"/Patient/{self.pid}/Encounter/{self.ctx['enc']}/previsit", "ms": 6000})
        for label, value in VITALS:
            self.do({"op": "fill", "label": label, "value": value})
        self.do({"op": "click", "text": "Save vitals", "ms": 5000})
        self.do({"op": "select", "sel": "main select", "value": "not-taking"})
        self.do({"op": "click", "sel": "[data-testid=actual-use-save]", "ms": 4000})
        self.do({"op": "click", "text": "Ready for provider", "exact": True, "ms": 5000})
        self.readback_rooming()

    def readback_rooming(self) -> None:
        enc = self.ctx["enc"]
        for code, want in (("8480-6", 142), ("8462-4", 90)):
            obs = self.poll(f"vital {code} on Encounter/{enc}", lambda c=code: (self.fhir.search(
                "Observation", encounter=f"Encounter/{enc}", code=c, _sort="-_lastUpdated") or [None])[0], 60)
            o = self.read(f"Observation/{obs['id']}")
            val = (o.get("valueQuantity") or {}).get("value")
            if val is None:
                val = next(((c.get("valueQuantity") or {}).get("value") for c in o.get("component") or []
                            if code in str(c.get("code"))), None)
            if val is None or float(val) != want:
                raise StepFail(f"read-back: Observation/{obs['id']} ({code}) is {val}, want {want}")
            self.ev.setdefault("vitals", []).append(f"Observation/{obs['id']}")
        self.read(f"Encounter/{enc}")
        self.ev["encounter"] = f"Encounter/{enc}"

    # 5 ───────────────────────────────────────────────────────────────────────────────────────────────────────────
    def visit(self) -> None:
        notes = (Path(__file__).resolve().parent / "pilot_t1_notes.txt").read_text(encoding="utf-8")
        notes = notes.replace("{given}", self.ctx.get("given", "there")).replace("{family}", self.ctx.get("family", ""))
        enc = self.ctx["enc"]
        self.login("clinician")
        self.do({"op": "goto", "path": f"/Patient/{self.pid}/Encounter/{enc}/previsit", "ms": 6000})
        self.do({"op": "click", "text": "Start visit →", "ms": 7000})
        self.read_reason("start")   # [T1-BOOKED-REASON-1] the booked visit as Start visit leaves it (judged after the draft)
        self.do({"op": "click", "text": "SCRIBE NOTES", "ms": 2500})
        self.do({"op": "fill", "sel": 'textarea[placeholder^="Paste or type visit notes"]', "value": notes})
        self.do({"op": "wait", "ms": 5000})
        self.do({"op": "reload", "ms": 7000})
        self.do({"op": "click", "text": "SCRIBE NOTES", "ms": 2500}, optional=True)
        self.do({"op": "click", "text": "Draft whole note from visit notes", "exact": True, "timeout": 15000, "ms": 20000})
        # [PILOT-T1-SIGN-STEP-1] wait for the whole-note draft to END (its progress line gone: landed, failed or cancelled),
        # never for "Drafted": the per-field lock "Drafted — lands when the whole note finishes" matched mid-draft and the
        # journey left before the draft landed (S7-CORE-77 18:07 / 23:02 ET: 0 AI spans, no Plan → no attest box). Whether
        # it LANDED is readback_visit's to say.
        self.do({"op": "waitsel", "sel": "[data-testid=draft-whole-note-progress]", "state": "hidden",
                 "ms": self.cfg["draft_wait_s"] * 1000})
        self.read_reason("draft")   # [T1-BOOKED-REASON-1] … and kept through the whole-note draft
        self.check("booked_reason", self.check_booked_reason)
        self.check("add_problem_in_view", self.check_add_problem_in_view)   # [T1-ADD-PROBLEM-IN-VIEW-1] added, then undone
        self.do({"op": "decide", "rules": [["Lisinopril", "discontinue"]], "otherwise": "keep"})
        self.do({"op": "click", "text": "Complete reconciliation", "exact": True, "ms": 6000})
        self.do({"op": "click", "text": "Review and finalize", "exact": True, "ms": 8000})
        self.readback_visit()

    def readback_visit(self) -> None:
        enc = self.ctx["enc"]
        end = self.clock() + self.cfg["draft_land_s"]
        while True:   # [PILOT-T1-SIGN-STEP-1] the AI whole-note draft must be IN the saved note (AI spans and a Plan)
            drafts = [d for d in self.fhir.search("DocumentReference", subject=f"Patient/{self.pid}",
                                                  type="encounter-draft-v2", _sort="-_lastUpdated", _count="5")
                      if any(t.get("code") == f"encounter-{enc}" for t in (d.get("meta") or {}).get("tag") or [])]
            ai = note_ai(drafts[0]) if drafts else None
            if ai and ai["spans"] and ai["plan"]:
                break
            if self.clock() >= end:
                if not drafts:
                    raise StepFail(f"read-back: no encounter-draft-v2 DocumentReference for Encounter/{enc}")
                raise StepFail(f"read-back: the AI draft did not reach the note — DocumentReference/{drafts[0]['id']} "
                               f"holds {ai['spans']} AI span(s) and {'a' if ai['plan'] else 'no'} Plan after "
                               f"{self.cfg['draft_land_s']} s (the whole-note draft did not land: the app or the "
                               f"pilot's AI, not the T1 sign step)")
            self.host.sleep(self.cfg["poll_s"])
        self.ctx["ai_spans"] = ai["spans"]
        self.ev["ai"] = f"{ai['spans']} AI span(s) in {', '.join(ai['sections'])}; Plan present"
        self.read(f"DocumentReference/{drafts[0]['id']}")
        comps = self.fhir.search("Composition", encounter=f"Encounter/{enc}", _sort="-_lastUpdated")
        if not comps:
            raise StepFail(f"read-back: no Composition for Encounter/{enc}")
        self.read(f"Composition/{comps[0]['id']}")
        self.ev.update(draft=f"DocumentReference/{drafts[0]['id']}", composition=f"Composition/{comps[0]['id']}")

    # 6 ───────────────────────────────────────────────────────────────────────────────────────────────────────────
    def attest(self) -> None:
        """[PILOT-T1-SIGN-STEP-1] the note carries AI content (readback_visit read it), so Finalize must show the attest
        box (FinalizeBottomBar: rendered only when aiContentSummary is set): wait for it by its test id, then check it."""
        r = self.do({"op": "waitsel", "sel": ATTEST_SEL, "state": "visible", "ms": 30000}, optional=True)
        if r.get("error"):
            raise StepFail(f"the note carries AI content ({self.ctx.get('ai_spans', '?')} AI span(s) read back at the "
                           f"visit) but the attest box {ATTEST_SEL} never appeared on Finalize within 30 s — a product "
                           f"fault (aiContentSummary), not the T1 script's")
        self.do({"op": "check", "sel": ATTEST_SEL})

    def summary_ready(self) -> None:
        """[PILOT-T1-RELEASE-STEP-1] the clinician signs once Finalize's after-visit summary is there: Sign keeps exactly
        that text (avsText), and a sign before it settles keeps none — then the signed visit's Release to patient is
        disabled ("An empty summary cannot be released."; the 00:03 ET 12-09 run). Never signs without it."""
        s = self.cfg["avs_wait_s"]
        r = self.do({"op": "waitsel", "sel": AVS_READY_SEL, "state": "visible", "ms": s * 1000}, optional=True)
        if r.get("error"):
            raise StepFail(f"Finalize's after-visit summary never settled within {s} s ([data-testid=finalize-avs-section] "
                           f"shows no 'Download visit summary (PDF)': no summary text to sign with) — the app or the "
                           f"pilot's AI (the AVS draft / patient rewrite), not the T1 script; the visit was not signed")

    def sign(self) -> None:
        self.do({"op": "clicktext", "text": "Answer the Longevity programme question", "ms": 3000}, optional=True)
        self.do({"op": "check", "label": "Enrol", "exact": True})
        self.attest()
        r = self.do({"op": "click", "text": "AI lines still need Confirm", "ms": 5000}, optional=True)
        if not r.get("error"):
            self.review_ai_lines()
        self.summary_ready()
        self.sign_ready()
        self.do({"op": "click", "text": "Sign and submit →", "exact": True, "timeout": 15000, "ms": 12000})
        self.answer_proposals()
        self.readback_sign()

    def review_ai_lines(self, again: Optional[dict] = None) -> None:
        """The AI-line review on the visit page T1 was just taken to: every Confirm, then Remove, then Dismiss (confirmloop),
        then back to Finalize — Enrol and attest answered again. [PILOT-T1-AI-LINES-REREVIEW-1] `again`: the signstate of a
        Finalize that raised marks of its own after the first review — the lines it held are kept in the evidence, and the
        way back to Finalize is optional (the bar's button may have focused a Confirm on Finalize itself)."""
        loop = self.do({"op": "confirmloop"})
        pressed = f"{loop.get('pressed', 0)} pressed (Confirm, then Remove, then Dismiss)"
        if again is None:
            self.ev["ai_lines"] = pressed
        else:
            held = "; ".join(f"“{c.get('text')}”" for c in again.get("checks") or [] if c.get("cls") == "hold") or "none named"
            self.ev["ai_lines_again"] = (self.ev.get("ai_lines_again", "") + (" | " if self.ev.get("ai_lines_again") else "")
                                         + f"Finalize raised AI line(s) after the review — held: {held}; reviewed again: "
                                         + pressed)
        self.do({"op": "wait", "ms": 3000})
        self.do({"op": "click", "text": "Review and finalize", "exact": True, "ms": 8000}, optional=again is not None)
        self.do({"op": "check", "label": "Enrol", "exact": True})
        self.attest()

    def marks_held(self, st: dict) -> bool:
        """[PILOT-T1-AI-LINES-REREVIEW-1] the bar holds Sign on AI lines (a 'marks' hold) and on no safety hold."""
        ids = [str(h.get("id")) for h in st.get("blockers") or []]
        return "marks" in ids and not any(i == k or i.startswith(k + "-") for i in ids for k in SAFETY_HOLDS)

    def sign_ready(self) -> None:
        """[PILOT-T1-SIGN-BLOCKERS-1] Sign and submit is pressed only ENABLED: T1 answers the holds a clinician answers on
        Finalize (answer_holds), then waits for the button by its test id. A box that came late (the note check still
        loading at the first look) is answered once more. Still disabled → FAIL with the bar's held reason, its holds and
        its lines (a C-SSRS, med-rec or hard-stop hold named as a product or journey fault) — never a bare click timeout
        (01:17 ET 12-09: the note check's 2 flags held Sign, its acknowledgement box unticked)."""
        s = self.cfg["sign_ready_s"]
        self.answer_holds(self.do({"op": "signstate"}, optional=True))
        r = self.do({"op": "waitsel", "sel": SIGN_READY_SEL, "state": "visible", "ms": s * 1000}, optional=True)
        if r.get("error") and self.answer_holds(self.do({"op": "signstate"}, optional=True)):
            r = self.do({"op": "waitsel", "sel": SIGN_READY_SEL, "state": "visible", "ms": s * 1000}, optional=True)
        # [PILOT-T1-AI-LINES-REREVIEW-1] AI lines Finalize raised after the review: reviewed again by the bar's own button
        for _ in range(AI_LINE_REVIEW_ROUNDS):
            if not r.get("error"):
                break
            st = self.do({"op": "signstate"}, optional=True)
            if not self.marks_held(st):
                break
            if self.do({"op": "click", "sel": MARKS_BLOCKER_SEL, "ms": 5000}, optional=True).get("error"):
                break
            self.review_ai_lines(again=st)
            self.summary_ready()
            self.answer_holds(self.do({"op": "signstate"}, optional=True))
            r = self.do({"op": "waitsel", "sel": SIGN_READY_SEL, "state": "visible", "ms": s * 1000}, optional=True)
        if r.get("error"):
            msg = self.held_message(self.do({"op": "signstate"}, optional=True), s)
            self.log(f"t1: {msg}")   # whole here; the report's error is cut at 500 characters
            raise StepFail(msg)

    def answer_proposals(self) -> None:
        """[PILOT-T1-SIGN-PROPOSALS-1] the press opened the Sign step's interstitial: each proposed problem the visit left
        unanswered is answered as the clinician does on that row — Dismiss, the reason (PROPOSAL_DISMISS_REASON, from the
        visit transcript), Confirm dismiss — each dismissal read back in the draft by id, then Sign is pressed again. No
        interstitial: nothing to answer. An interstitial with no proposal (no diagnosis codes), one that stays after the
        answers, or one that comes back FAILS with what it names — never "Sign anyway" / "Continue without codes"."""
        st = self.do({"op": "signstate"}, optional=True)
        if not st.get("warning"):
            return
        props = [p for p in st.get("proposals") or [] if p.get("id")]
        if not props:
            raise StepFail(f"Sign and submit opened the Sign step's interstitial ({SIGN_WARNING_SEL}) with no proposed "
                           f"problem on it — it offers “{st.get('force') or '?'}” (the visit has no diagnosis code): T1 "
                           f"never presses it; the visit was not signed")
        for p in props:
            row = f'[data-testid="sign-proposal-{css_attr(p["id"])}"]'
            self.do({"op": "click", "text": "Dismiss", "exact": True, "within": row, "ms": 800})
            self.do({"op": "fill", "label": PROPOSAL_REASON_LABEL, "exact": True, "within": row,
                     "value": PROPOSAL_DISMISS_REASON})
            self.do({"op": "click", "text": "Confirm dismiss", "exact": True, "within": row, "ms": 2500})
        ids = [str(p["id"]) for p in props]
        self.readback_dismissed(ids)
        r = self.do({"op": "waitsel", "sel": SIGN_WARNING_SEL, "state": "hidden", "ms": 15000}, optional=True)
        if r.get("error"):
            left = self.do({"op": "signstate"}, optional=True)
            raise StepFail(f"the Sign step's interstitial ({SIGN_WARNING_SEL}) still stands 15 s after T1 dismissed "
                           f"{', '.join(ids)} with a reason (read back in the draft) — it names: "
                           f"{', '.join(str(p.get('label') or p.get('id')) for p in left.get('proposals') or []) or 'no proposal'}"
                           f"; T1 never presses “{left.get('force') or 'Sign anyway'}”; the visit was not signed")
        self.ev["proposals"] = (f"{len(ids)} proposed problem(s) dismissed at the Sign step with the reason "
                                f"“{PROPOSAL_DISMISS_REASON}”: {', '.join(str(p.get('label') or p['id']) for p in props)}")
        self.sign_ready()
        self.do({"op": "click", "text": "Sign and submit →", "exact": True, "timeout": 15000, "ms": 12000})
        again = self.do({"op": "signstate"}, optional=True)
        if again.get("warning"):
            raise StepFail(f"Sign and submit opened the Sign step's interstitial ({SIGN_WARNING_SEL}) again after T1 "
                           f"dismissed {', '.join(ids)} — it names: "
                           f"{', '.join(str(p.get('label') or p.get('id')) for p in again.get('proposals') or []) or 'no proposal'}"
                           f"; T1 never presses “{again.get('force') or 'Sign anyway'}”; the visit was not signed")

    def readback_dismissed(self, ids: list) -> None:
        """[PILOT-T1-SIGN-PROPOSALS-1] each answered proposal left the draft's proposedProblems and sits in its
        dismissedProposals with T1's reason (encounterReducer DISMISS_PROPOSED_PROBLEM → `dismissal`), read back by id."""
        enc = self.ctx["enc"]

        def done():
            for d in self.fhir.search("DocumentReference", subject=f"Patient/{self.pid}", type="encounter-draft-v2",
                                      _sort="-_lastUpdated", _count="5"):
                if not any(t.get("code") == f"encounter-{enc}" for t in (d.get("meta") or {}).get("tag") or []):
                    continue
                note = note_json(d)
                still = {str(p.get("id")) for p in note.get("proposedProblems") or [] if isinstance(p, dict)}
                gone = {str(p.get("id")): p for p in note.get("dismissedProposals") or [] if isinstance(p, dict)}
                ok = all(i not in still and (gone.get(i) or {}).get("dismissal") == PROPOSAL_DISMISS_REASON for i in ids)
                return d if ok else None
            return None
        d = self.poll(f"each answered proposal ({', '.join(ids)}) dismissed with T1's reason in Encounter/{enc}'s "
                      f"encounter-draft-v2", done, self.cfg["draft_land_s"])
        self.read(f"DocumentReference/{d['id']}")

    def answer_holds(self, st: dict) -> bool:
        """The holds a clinician answers on Finalize, as the bar shows them: the note check's acknowledgement box (its flags
        reviewed — kept in the evidence) and the "I reviewed them" of AI text a reload could not mark again. True when it
        answered one. Never a C-SSRS, med-rec or hard-stop hold."""
        did = False
        if st.get("checkAck") == "unchecked":
            flags = [str(f) for f in st.get("flags") or []]
            self.do({"op": "check", "sel": CHECK_ACK_SEL})
            self.ev["note_check"] = (f"acknowledged “{st.get('checkAckLabel') or '?'}” — {len(flags)} flag(s)"
                                     + (": " + " | ".join(f[:160] for f in flags) if flags else ""))
            did = True
        if st.get("restore"):
            self.do({"op": "click", "sel": RESTORE_SEL, "ms": 1500})
            self.ev["ai_restore"] = "I reviewed them (AI text a reload could not mark again)"
            did = True
        return did

    def held_message(self, st: dict, s: int) -> str:
        """The FAIL words: a safety hold first (the report keeps 500 characters), then the bar's held reason, its holds
        (`sign-blockers`) and its lines (`sign-checks`), as the bar showed them."""
        holds, lines = st.get("blockers") or [], st.get("checks") or []
        ids = [str(h.get("id")) for h in holds] + [str(c.get("id")) for c in lines]
        safety = [v for k, v in SAFETY_HOLDS.items() if any(i == k or i.startswith(k + "-") for i in ids)]
        head = (f"SAFETY hold(s) T1 never clears: {', '.join(safety)} — a product or journey fault (the journey completed "
                f"the reconciliation; its intake has no item 9), not the T1 script's. " if safety else "")
        return (head + f"Sign and submit ({SIGN_BTN_SEL}) stayed {st.get('sign') or 'disabled'} {s} s after T1 answered "
                f"Enrol, attest, the AI lines and the note check — the bar says: {st.get('held') or 'no held reason'}; holds: "
                + ("; ".join(f"{h.get('id')} “{h.get('text')}”" for h in holds) if holds else
                   "none listed (a wait: the note check, the Longevity question, the C-SSRS or the medications still read)")
                + "; lines: " + ("; ".join(f"{c.get('cls')} “{c.get('text')}”" for c in lines) if lines else "none")
                + (f" (the bar could not be read: {str(st['error'])[:160]})" if st.get("error") else "")
                + " — the visit was not signed")

    def readback_sign(self) -> None:
        enc = self.ctx["enc"]
        fin = self.poll(f"a final Composition for Encounter/{enc}", lambda: (self.fhir.search(
            "Composition", encounter=f"Encounter/{enc}", status="final", _sort="-_lastUpdated") or [None])[0], 60)
        self.read(f"Composition/{fin['id']}")
        e = self.read(f"Encounter/{enc}")
        if e.get("status") != "finished":
            raise StepFail(f"read-back: Encounter/{enc} is {e.get('status')}, not finished, after Sign and submit")
        enrol = self.poll("the Longevity enrolment Task", lambda: (self.fhir.search(
            "Task", patient=f"Patient/{self.pid}", _tag="longevity-enrolment") or [None])[0], 60)
        self.ctx["enrol_task"] = enrol["id"]
        self.read(f"Task/{enrol['id']}")
        # [PILOT-T1-RELEASE-STEP-1] the sign kept the summary text (an `instruction` Communication on the visit;
        # `preparation` until released, `completed` after) — without it Release to patient is disabled
        txt = next((c for c in self.fhir.search("Communication", encounter=f"Encounter/{enc}", category=AVS_TEXT_CATEGORY,
                                                _sort="-_lastUpdated", _count="1")
                    if any(str(p.get("contentString") or "").strip() for p in c.get("payload") or [])), None)
        if not txt:
            raise StepFail(f"read-back: the sign kept no after-visit summary text for Encounter/{enc} (no instruction "
                           f"Communication with text) although Finalize showed the summary — a product fault; Release "
                           f"to patient would be refused")
        self.read(f"Communication/{txt['id']}")
        self.ctx["summary_text"] = f"Communication/{txt['id']}"
        self.ev.update(signed=f"Composition/{fin['id']}", enrolment=f"Task/{enrol['id']}",
                       summary_text=f"Communication/{txt['id']}")

    # 7 ───────────────────────────────────────────────────────────────────────────────────────────────────────────
    def baseline(self) -> None:
        self.do({"op": "click", "text": "Review and assign ▸", "exact": True, "ms": 6000})
        self.do({"op": "click", "text": "Assign plan", "exact": True, "timeout": 15000, "ms": 10000})
        self.readback_baseline()

    def readback_baseline(self) -> None:
        cp = self.poll("the active Longevity CarePlan", lambda: next((c for c in self.fhir.search(
            "CarePlan", subject=f"Patient/{self.pid}", category="longevity", _sort="-_lastUpdated")
            if c.get("status") == "active"), None), 60)
        self.read(f"CarePlan/{cp['id']}")
        t = self.read(f"Task/{self.ctx['enrol_task']}")
        if t.get("status") != "completed":
            raise StepFail(f"read-back: enrolment Task/{t.get('id')} is {t.get('status')}, not completed")
        srs = self.fhir.search("ServiceRequest", based_on=f"CarePlan/{cp['id']}")
        if not srs:
            raise StepFail(f"read-back: no baseline ServiceRequest based on CarePlan/{cp['id']}")
        self.ev.update(careplan=f"CarePlan/{cp['id']}", baseline_orders=len(srs))

    # 8 ───────────────────────────────────────────────────────────────────────────────────────────────────────────
    def release(self) -> None:
        self.do({"op": "click", "text": "Release summary ▸", "exact": True, "ms": 6000})
        # [PILOT-T1-RELEASE-STEP-1] the signed visit's Summary: Release to patient must be ENABLED (it is disabled while
        # the summary has no text or the visit's payload is missing) — wait for that by test id, then click it there
        r = self.do({"op": "waitsel", "sel": RELEASE_READY_SEL, "state": "visible", "ms": 20000}, optional=True)
        if r.get("error"):
            raise StepFail(f"Release to patient ({RELEASE_SEL}) stayed disabled on the signed visit's Summary for 20 s — "
                           f"'An empty summary cannot be released.' or no visit payload: the summary the sign read back "
                           f"({self.ctx.get('summary_text', '?')}) did not reach it — a product fault, not the T1 script's")
        self.do({"op": "click", "sel": RELEASE_SEL, "ms": 5000})
        self.readback_release()

    def readback_release(self) -> None:
        enc = self.ctx["enc"]

        def avs():
            for d in self.fhir.search("DocumentReference", subject=f"Patient/{self.pid}", type="18842-5",
                                      _sort="-_lastUpdated", _count="10"):
                encs = [x.get("reference") for x in ((d.get("context") or {}).get("encounter") or [])]
                rel = any(x.get("url") == RELEASED_EXT and x.get("valueBoolean") for x in d.get("extension") or [])
                if f"Encounter/{enc}" in encs and rel:
                    return d
        d = self.poll(f"the released visit summary for Encounter/{enc}", avs, 60)
        self.ctx["avs"] = d["id"]
        self.read(f"DocumentReference/{d['id']}")
        self.ev["summary"] = f"DocumentReference/{d['id']}"

    # 9 ───────────────────────────────────────────────────────────────────────────────────────────────────────────
    def ack(self) -> None:
        self.login("member")
        self.do({"op": "clicktext", "text": "Skip", "exact": True}, optional=True)
        self.do({"op": "goto", "path": "/portal/avs", "ms": 5000})
        self.do({"op": "clicktext", "text": "Read summary", "exact": True, "nth": 0, "ms": 5000})
        self.do({"op": "click", "text": "Acknowledge", "exact": True, "nth": 0, "ms": 5000})
        self.readback_ack()

    def readback_ack(self) -> None:
        ref = f"DocumentReference/{self.ctx['avs']}"

        def acked():
            d = self.read(ref)
            return any(x.get("url") == ACK_EXT and x.get("valueCode") == "acknowledged" for x in d.get("extension") or [])
        self.poll(f"{ref} acknowledged", acked, 60)
        self.ev["acknowledged"] = ref


def run_journey(cfg: dict, rcfg: dict, sha: str, log, ui=None, fhir=None, host: Optional[pr.Host] = None,
                clock=None, steps=None) -> dict:
    """Walk the journey; return {outcome, passed, total, steps:[{name, outcome, evidence|error}], report, summary}."""
    host = host or pr.Host()
    started, t0 = datetime.now(), time.monotonic()
    stamp = started.strftime("%Y%m%d-%H%M%S")
    pr.work_dir().mkdir(parents=True, exist_ok=True)
    tree = pr.tree_of(rcfg, sha)
    fhir = fhir or Fhir(cfg)
    ui = ui or Ui(cfg, rcfg, tree, host, pr.work_dir() / f"t1-{stamp}.driver.log")
    j = Journey(cfg, rcfg, sha, ui, fhir, host, log, tree, clock)
    j.ctx["since"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")
    j.green = green_checks()   # [T1-CHECK-REPORT-ONLY-1] read before this run writes its own report
    results, failed = [], None
    names = steps or STEPS
    try:
        ui.start()
    except Exception as e:
        failed = f"driver: {e}"
    for name in names:
        if failed:
            results.append({"name": name, "outcome": "SKIPPED"})
            continue
        j.ev, j.step = {}, name
        try:
            getattr(j, name)()
            results.append({"name": name, "outcome": "PASS", "evidence": j.ev})
            log(f"t1: {name} PASS — {json.dumps(j.ev)[:300]}")
        except Exception as e:   # a StepFail, a driver timeout or an HTTP error: the step FAILS with its words
            failed = f"{name}: {e}"
            results.append({"name": name, "outcome": "FAIL", "error": str(e)[:500], "evidence": j.ev})
            log(f"t1: {name} FAIL — {str(e)[:300]}")
    ui.stop()
    passed = sum(r["outcome"] == "PASS" for r in results)
    outcome = "PASS" if passed == len(names) else ("ERROR" if failed and failed.startswith("driver:") else "FAIL")
    mins = (time.monotonic() - t0) / 60
    twin = j.ctx.get("patient")
    summary = (f"T1 {outcome} {passed}/{len(names)} steps · pilot {sha[:8]} · {cfg['viewport']} px"
               + (f" · twin Patient/{twin[:8]}" if twin else "") + f" · {mins:.0f} min"
               + (f" · first FAIL {failed[:160]}" if failed else ""))
    res = {"outcome": outcome, "passed": passed, "total": len(names), "sha": sha, "started_at": started.isoformat(
        timespec="seconds"), "minutes": round(mins, 1), "steps": results, "twin": twin, "summary": summary,
        "checks": j.checks}   # [T1-CHECK-REPORT-ONLY-1] green_checks reads these from the next run on
    jp, mp = pr.work_dir() / f"t1-{stamp}.json", pr.work_dir() / f"t1-{stamp}.md"
    res["report"] = str(mp)
    pr.write_json(jp, res)
    lines = [f"# Pilot T1 journey — {outcome}", "", f"- {summary}", f"- started {res['started_at']} · build {sha}",
             f"- JSON: {jp}", "", "| # | step | result | evidence (read back by id) / error |", "|---|---|---|---|"]
    for i, r in enumerate(results):
        what = r.get("error") or json.dumps(r.get("evidence") or {}, ensure_ascii=False)
        lines.append(f"| {i} | {r['name']} | {r['outcome']} | {what.replace('|', '/')[:400]} |")
    if j.checks:   # [T1-CHECK-REPORT-ONLY-1]
        lines += ["", "## Checks — report-only until their first pass, then they gate their step (boot card T-levels)", "",
                  "| check | step | mode | result | evidence / error |", "|---|---|---|---|---|"]
        for c in j.checks:
            what = c.get("error") or json.dumps(c.get("evidence") or {}, ensure_ascii=False)
            lines.append(f"| {c['name']} | {c['step']} | {'gating' if c['gating'] else 'report-only'} | {c['outcome']} | "
                         f"{what.replace('|', '/')[:400]} |")
    mp.write_text("\n".join(lines) + "\n", encoding="utf-8")
    if j.checks:
        log("t1 checks: " + " · ".join(f"{c['name']} {c['outcome']}{'' if c['gating'] else ' (report-only)'}"
                                        for c in j.checks))
    log(summary)
    return res


def main(argv: list) -> int:
    p = argparse.ArgumentParser(prog="pilot_t1.py")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("run").add_argument("--sha")
    sub.add_parser("check")
    rb = sub.add_parser("readback")
    rb.add_argument("--patient", required=True)
    rb.add_argument("--since", required=True)
    args = p.parse_args(argv)
    rcfg, cfg, host = pr.config(), t1_config(), pr.Host()
    log = pr.Log(host, os.environ.get("PILOT_REFRESH_LOG"))
    if args.cmd == "run":
        bl = pr.blockers(rcfg, host)
        if bl:
            for b in bl:
                log(f"t1: guard — {b}")
            return pr.EXIT_GUARD
        sha = args.sha or pr.current_sha(rcfg)
        return 0 if run_journey(cfg, rcfg, sha, log)["outcome"] == "PASS" else 1
    if args.cmd == "check":
        sha = pr.current_sha(rcfg)
        ui = Ui(cfg, rcfg, pr.tree_of(rcfg, sha), host, pr.work_dir() / "t1-check.driver.log")
        pr.work_dir().mkdir(parents=True, exist_ok=True)
        ok = True
        try:
            Fhir(cfg).token()
            log("t1 check: pilot admin token OK (value not printed)")
            _pw, src, unit = synth_pw_source(cfg, host)   # [T1-SYNTH-PW-EMPTY-FALLBACK-1] where, never the value
            log(f"t1 check: synth password from the {src} (value not printed); {cfg['synth_pw_unit']} SYNTH_PW {unit}"
                + (" — the T2 driver's login op fails until it is set (SCA-T1-T2DRIVER-SYNTH-PW-EMPTY-1)"
                   if unit in ("empty", "absent", "unreadable") else ""))
            ui.start()
            ui.op({"op": "newctx"})
            r = ui.op({"op": "goto", "path": "/signin", "ms": 3000})
            t = ui.op({"op": "text", "max": 200})
            log(f"t1 check: driver up at {cfg['viewport']} px; {r.get('url')} renders {len(t.get('text', ''))} chars")
        except Exception as e:
            ok = False
            log(f"t1 check: FAIL — {e}")
        finally:
            ui.stop()
        return 0 if ok else 1
    if args.cmd == "readback":
        j = Journey(cfg, rcfg, pr.current_sha(rcfg) or "?", None, Fhir(cfg), host, log, Path("."))
        j.ctx.update(patient=args.patient, since=args.since)
        ok = True
        for name, fn in (("request", j.readback_request), ("booking", lambda: (
                j.ctx.update(task=None), _booking_readback(j))), ("intake", j.readback_intake),
                ("rooming", lambda: (j.find_encounter(), j.readback_rooming())), ("visit", j.readback_visit),
                ("sign", j.readback_sign), ("baseline", j.readback_baseline), ("release", j.readback_release),
                ("ack", j.readback_ack)):
            j.ev = {}
            try:
                fn()
                log(f"readback {name}: PASS {json.dumps(j.ev)[:260]}")
            except Exception as e:
                ok = False
                log(f"readback {name}: FAIL {e}")
        return 0 if ok else 1
    return 2


def _booking_readback(j: Journey) -> None:
    """Read-only twin of step 2's read-backs: the Task on the request, the booked (or since fulfilled) Appointment."""
    t = (j.fhir.search("Task", based_on=f"Communication/{j.ctx['req']}") or [None])[0]
    if not t:
        s = j.front_desk_shadow(j.ctx["req"])   # [PILOT-T1-SHADOW-BOOKING-1]
        raise StepFail(f"no Task based on the request — the front-desk shadow proposal AuditEvent/{s['id']} stands in its "
                       f"place (shadow mode: nothing booked to read back)" if s else
                       "no Task based on the request (nor a front-desk shadow proposal on it)")
    j.read(f"Task/{t['id']}")
    a = next((a for a in j.fhir.search("Appointment", patient=f"Patient/{j.pid}", _sort="-_lastUpdated")
              if "longevity-initial" in str(a.get("appointmentType"))), None)
    if not a:
        raise StepFail("no Longevity initial Appointment")
    j.ctx["appt"] = a["id"]
    j.read(f"Appointment/{a['id']}")
    j.ev.update(task=f"Task/{t['id']}", appointment=f"Appointment/{a['id']} ({a.get('status')})")


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
