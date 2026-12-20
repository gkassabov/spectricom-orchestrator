## STATUS: DONE

# T1-JOURNEY-GATES-BUNDLE-1 — handback (Kanban 2136, 2137, 2138, 2139)

Commit: `a79af40` on branch `orch-orch-00000t1g-orch-t1-journey-gates-bundle-1` (parent `051b0dc2`).
Files: `scripts/pilot_t1.py` (edited), `scripts/pilot_t1_driver.mjs` (edited), `tests/test_pilot_t1_journey_gates_1.py` (new). No existing test edited.

## Predecessor
`git merge-base --is-ancestor 051b0dc2 HEAD` → rc=0 (HEAD was `051b0dc2ccd16d36758e0eb7c8e628d1eed0a049`).

## A0 (at HEAD, before any edit)
1. `git ls-files tests/test_pilot_t1_journey_gates_1.py` → no output.
2. `git grep -n -F 'def green_checks(' -- scripts/pilot_t1.py` → no output.
3. `git grep -n -F "case 'look'" -- scripts/pilot_t1_driver.mjs` → no output.
4. `git grep -n -F 'def synth_pw(cfg: dict, host: pr.Host) -> str:' -- scripts/pilot_t1.py` → `scripts/pilot_t1.py:337:def synth_pw(cfg: dict, host: pr.Host) -> str:` (one line).

## G-1
- sha256: `ed39a8ab326ae53bb57a03b24bf72221b3052329986ab587589b0d810d56a035` (matches).
- RED (`git apply --include='tests/*'`, new test file on main's code): `16 failed in 0.41s`.
- `git apply -R --include='tests/*'` → ok; `git apply <patch>` → ok (2 edited, 1 new); `git apply -R --check <patch>` → rc=0.

## PREDICATES
- **P-1:** `python3 -m pytest -q tests/test_pilot_t1_journey_gates_1.py` → `16 passed in 0.19s`.
- **P-2:** none (no other test file changed).
- **P-3:** `python3 -m py_compile scripts/pilot_t1.py` → rc=0; `node --check scripts/pilot_t1_driver.mjs` → rc=0.
- **P-4:** `python3 scripts/pilot_t1.py readback --patient 39ed0649-8b0e-48d9-80b4-7c0968dfbd66 --since 2026-12-17T00:00:00Z` → exit 0, 9 of 9 `readback <step>: PASS` (request, booking, intake, rooming, visit — Composition/f6d61a54 / DocumentReference/7ee7c3cb, sign, baseline, release, ack), no traceback, under 1 s.
- **P-5:** `print(t.CHECK_NAMES)` → `('booked_reason', 'add_problem_in_view')`, no traceback.
- **P-6:** `git diff --stat main` (before commit) → `scripts/pilot_t1.py | 245 +++-`, `scripts/pilot_t1_driver.mjs | 24 +`, plus the new untracked `tests/test_pilot_t1_journey_gates_1.py`; only ALLOWED files.

## Test scope
Only the new test file was run, by path. No suite, pinset or gate run by the executor (the route gate runs them).

## G-2 fixes
None — the patch was applied verbatim.
