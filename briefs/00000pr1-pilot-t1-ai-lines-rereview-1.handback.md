# PILOT-T1-AI-LINES-REREVIEW-1 (Kanban 2132) — handback

## STATUS: DONE

Commit: `5dca171` (scripts/pilot_t1.py + tests/test_pilot_t1_ai_lines_rereview_1.py, the saved patch applied verbatim).

## Predecessor
- `git merge-base --is-ancestor 1118cdf5 HEAD` → exit 0.

## A0 · as built (at HEAD before any edit)
1. `git ls-files tests/test_pilot_t1_ai_lines_rereview_1.py` → no output.
2. `git grep -n -F 'def review_ai_lines(' -- scripts/pilot_t1.py` → no output.
3. `git grep -n -F 'sign-blocker-marks' -- scripts/pilot_t1.py` → no output.
4. `git grep -n -F 'loop = self.do({"op": "confirmloop"})' -- scripts/pilot_t1.py` → one line:
   `scripts/pilot_t1.py:847:            loop = self.do({"op": "confirmloop"})`

## G-1
- `sha256sum ~/_eos/s7core91/patches/00000pr1-pilot-t1-ai-lines-rereview-1.patch` → `2869f3694b9d551547f4728ae99c60b6cca2650461d3050cbd4c80a9947e2870` (matches).
- RED (`git apply --include='tests/*'`, the new file run alone on main's pilot_t1.py): `2 failed, 2 passed in 0.17s` (brief: `2 failed, 2 passed in 0.11s`; the counts are the same and only the timing differs). RR-1 and RR-2 fail with `AttributeError` at test line 107.
- `git apply -R --include='tests/*'` → 0; `git apply <patch>` (1 edited, 1 new) → 0; `git apply -R --check <patch>` → exit 0.

## PREDICATES
- **P-1:** `python3 -m pytest -q tests/test_pilot_t1_ai_lines_rereview_1.py` → `4 passed in 0.09s`.
- **P-2:** none (the patch changes no test file outside P-1).
- **P-3:** `python3 -m py_compile scripts/pilot_t1.py` → exit 0.
- **P-4:** `python3 scripts/pilot_t1.py readback --patient 8a662e4d-1c78-4ff9-b62e-c7de077c2754 --since 2026-12-20T08:40:00Z` → exit 1 in 3m0s, no traceback, one line per step:
  - request PASS (Communication/82cb3791…)
  - booking PASS (Task/0a8971e7…, Appointment/806b2eb7… checked-in)
  - intake PASS
  - rooming PASS (Encounter/6180319c…)
  - visit PASS ("5 AI span(s) in objective, plan, subjective; Plan present", DocumentReference/ad903cb7…, Composition/5177e72d…)
  - sign FAIL "read-back: a final Composition for Encounter/6180319c-… not found within 60 s" (the 03:40 ET twin was never signed)
  - baseline FAIL (active Longevity CarePlan not found within 60 s)
  - release FAIL (released visit summary not found within 60 s)
  - ack FAIL `'avs'`
- **P-5:** `git diff --stat main` (before commit) → only `scripts/pilot_t1.py | 55 +++…---` plus the new untracked `tests/test_pilot_t1_ai_lines_rereview_1.py`. Commit `5dca171` = those 2 files (180 insertions, 6 deletions).

## G-2 fixes
- none (every P-line green on the verbatim patch).

## RULE #8
- No existing test file edited; no existing assertion changed.

## Test scope
- Ran only the new test file (RED, then GREEN), `py_compile`, and the P-4 read-only readback. No suite, pinset or gate was run; the route gate runs those. `pilot_refresh.py`, `pilot_t1.py run`, the daemon and the gate were not run.
