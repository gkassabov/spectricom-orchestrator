## STATUS: DONE — one commit `c47bc62` (the patch applied verbatim, sha256 matches); P-1, P-3, P-4 and P-5 green; no existing test edited; no G-2 fixes.

# Handback — 00000psb1-pilot-t1-shadow-booking-1 (PILOT-T1-SHADOW-BOOKING-1, Kanban 1823)

**Executor:** claude-opus-5-5 (effort high) · **Worktree:** `/tmp/orch-fire-20261216-144152`, branch
`orch-orch-00000psb1-pilot-t1-shadow-booking-1`, base `796e126` · **Test scope:** targeted (D-S7CORE30-05).

## Predecessor
`git merge-base --is-ancestor 796e126 HEAD` → rc=0 (HEAD `796e126f7c225700d7aebed8b3c878cef21b5b3f`).

## A0 · as built at `796e126` (before any edit)
1. `git ls-files tests/test_pilot_t1_shadow_booking_1.py` → no output ✔
2. `git grep -n -F 'lambda: (self.fhir.search("Task", based_on=f"Communication/{req}") or [None])[0],' -- scripts/pilot_t1.py` →
   `scripts/pilot_t1.py:480:                         lambda: (self.fhir.search("Task", based_on=f"Communication/{req}") or [None])[0],` ✔ (one line)
3. `git grep -n -F 'raise StepFail("no Task based on the request")' -- scripts/pilot_t1.py` →
   `scripts/pilot_t1.py:934:        raise StepFail("no Task based on the request")` ✔ (one line)
4. `git grep -n -F '"journey_practice_owner": "Practitioner/39cfb6a7-3ef5-4ca3-ae4d-5e033206679e",' -- scripts/pilot_t1.py` →
   `scripts/pilot_t1.py:58:    "journey_practice_owner": "Practitioner/39cfb6a7-3ef5-4ca3-ae4d-5e033206679e",` ✔ (one line)

## G-1
- `sha256sum ~/_eos/s7core86/patches/orch-psb1-pilot-t1-shadow-booking-1.patch` →
  `9bfed263d59a139ba97500c7b2dfa3ba476541f3c5f5f3b4268e0b3a0153a8a5` ✔ (matches the brief)
- RED: `git apply --include='tests/*' <patch>` rc=0 → `python3 -m pytest -q tests/test_pilot_t1_shadow_booking_1.py` →
  **15 failed in 0.78s** (brief: 15 failed)
- `git apply -R --include='tests/*' <patch>` rc=0 · `git apply <patch>` rc=0 (1 modified `scripts/pilot_t1.py`, 1 new
  `tests/test_pilot_t1_shadow_booking_1.py`) · `git apply -R --check <patch>` → rc=0 ✔

## PREDICATES
- **P-1:** `python3 -m pytest -q tests/test_pilot_t1_shadow_booking_1.py` → **15 passed in 0.24s**, 0 failed ✔
- **P-2:** none (the patch changes no test file outside P-1). GATE RUNS files (`tests/test_pilot_t1_journey_1.py`,
  `tests/test_script_live_probe_1.py`, `tests/test_t2_prompt_choices_1.py`) were not run here; the route gate runs them.
- **P-3:** `python3 -m py_compile scripts/pilot_t1.py tests/test_pilot_t1_shadow_booking_1.py` → rc=0 ✔
- **P-4:** `python3 scripts/pilot_t1.py readback --patient 3543ce17-21af-4c45-bda6-b6864412e813 --since 2026-12-16T18:18:29Z`
  (run with `PILOT_REFRESH_LOG` unset, so nothing was appended to `pilot-refresh.log`) → **exit=1**, one line per step 1–9, no traceback ✔:
  ```
  readback request: PASS {"read": ["Communication/78c963a7-fd0b-4b3a-a803-e6c012d59cc9"], "request": "Communication/78c963a7-fd0b-4b3a-a803-e6c012d59cc9"}
  readback booking: FAIL no Longevity initial Appointment
  readback intake: FAIL read-back: 3 completed intake QuestionnaireResponses not found within 60 s
  readback rooming: FAIL read-back: the visit's Encounter not found within 60 s
  readback visit: FAIL 'enc'
  readback sign: FAIL 'enc'
  readback baseline: FAIL read-back: the active Longevity CarePlan not found within 60 s
  readback release: FAIL 'enc'
  readback ack: FAIL 'avs'
  ```
  `booking` read the Task the restored 5d7490b6 daemon wrote, so the new shadow-proposal branch of `_booking_readback`
  did not trigger; the step failed at the Appointment, as the brief expects.
- **P-5:** `git diff --stat main` → only the ALLOWED files:
  ```
   scripts/pilot_t1.py                     | 170 ++++++++++++++++++++++++-
   tests/test_pilot_t1_shadow_booking_1.py | 215 ++++++++++++++++++++++++++++++++
   2 files changed, 380 insertions(+), 5 deletions(-)
  ```

## Commit
`c47bc62` — PILOT-T1-SHADOW-BOOKING-1 (Kanban 1823; …; patch sha256 9bfed263; E1 standing go D-S7CORE57-01; RA-3).

## G-2 fixes
None.

## RULE #8
No test file other than the new one changed; no pinned assertion moved.

## Notes for Gemma
- The brief's G-1 tells the executor to read the patch from `~/_eos/s7core86/patches/`, while its safety line and STOP (e)
  say not to read `~/_eos`. I read only that patch file, because G-1 names it explicitly. Nothing else under `~/_eos` was
  opened by me. P-4's `pilot_t1.py readback` loads the pilot admin client from the p2 env file through T1's own `Fhir`
  client; I did not read or print it. Future briefs could name this exception in STOP (e).
- This route does not change the pilot's outcome: the pilot still fails T1 while agent-front-desk
  message-triage is in shadow (OPEN ITEMS 1, owner decision).
