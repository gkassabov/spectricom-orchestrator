# ORCH-PILOT-REFRESH-OWNER-PRECOND-BUNDLE-1 — handback

## STATUS: DONE

Commit: `e2d0309` (scripts/pilot_refresh.py + new tests/test_pilot_refresh_owner_precond_1.py, patch applied verbatim).

## Predecessor
- `git merge-base --is-ancestor 6b4e4dd HEAD` → rc=0

## A0 (at HEAD, before any edit)
1. `git ls-files tests/test_pilot_refresh_owner_precond_1.py` → no output
2. `scripts/pilot_refresh.py:270:def blockers(cfg: dict, host: Host, scheduled: bool = False, me: Optional[int] = None) -> list:`
3. `scripts/pilot_refresh.py:278:            out.append(f"tester FREEZE marker {m} present — the pilot is frozen while the owner tests")`
4. `scripts/pilot_refresh.py:808:    sub.add_parser("status").add_argument("--json", action="store_true")`

## G-1
- sha256: `91a8d750d9c256d6bf05b4e03bcc30659fa80fab7dbc80eddca03730b1196d27` (matches)
- RED (tests only, script at main): `8 failed, 1 passed in 0.44s`
- `git apply -R --include='tests/*'` → 0; `git apply` (2 files) → 0; `git apply -R --check` → 0

## PREDICATES
- **P-1:** `python3 -m pytest -q tests/test_pilot_refresh_owner_precond_1.py` → `9 passed in 0.44s`
- **P-2:** `python3 -m pytest -q tests/test_pilot_refresh_1.py tests/test_pilot_refresh_schedule_1.py tests/test_pilot_refresh_qstat_1.py tests/test_pilot_t1_journey_1.py` → `71 passed in 3.57s` (unedited)
- **P-3:** `python3 -m py_compile scripts/pilot_refresh.py` → rc=0
- **P-4:** `git diff --stat main` → `scripts/pilot_refresh.py | 84`, `tests/test_pilot_refresh_owner_precond_1.py | 116` — 2 files, the ALLOWED files only

## G-2 fixes
- none

## Notes
- pilot_refresh.py and queue_daemon.py were never run against the live pilot or queue; the tests use only tmp_path and the fake host.
- No precondition opened (Gemma's AFTER MERGE step).
