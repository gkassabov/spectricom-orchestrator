# ORCH-LANE-TRUTH-CHECKS-BUNDLE-1 — handback

## STATUS: DONE

Commit: `913957b` (the code commit: 1 edited, 5 new files; this handback is committed after it).

## Predecessor
- `git merge-base --is-ancestor 3fa28ad HEAD` → rc=0

## A0 (at HEAD before any edit)
1. `git ls-files scripts/dc_slip_census.py scripts/lane_log.py tests/test_finish_route_preview_inputs_1.py tests/test_dc_slip_census_1.py tests/test_lane_log_1.py` → no output (rc=0)
2. `git grep -n -F 'PREVIEW_TEXT = ("A2", "A8"' -- scripts/finish_route.py` → one line: `scripts/finish_route.py:117:PREVIEW_TEXT = ("A2", "A8", "A9", "A10", "A11", "HDR", "OPX-1", "OPX-2", "OPX-3", "ASK", "MED", "SMOKE", "P2SCOPE",`
3. `git grep -n -F '        text, legs = preview_split(out)' -- scripts/finish_route.py` → one line: `scripts/finish_route.py:588:        text, legs = preview_split(out)`

## G-1
- sha256: `e2825d297ed4add7bf7ab6cb31968d293c5b9f9b5bf60b245c50228348338805` (matches)
- RED (`git apply --include='tests/*'`, the three new test files on main's code): 2 errors in 0.27s (`tests/test_dc_slip_census_1.py`, `tests/test_lane_log_1.py` collection errors)
- `git apply -R --include='tests/*'` → `git apply` (1 edited, 5 new) → `git apply -R --check` → rc=0

## PREDICATES
- **P-1:** `python3 -m pytest -q tests/test_finish_route_preview_inputs_1.py tests/test_dc_slip_census_1.py tests/test_lane_log_1.py` → 19 passed in 0.36s, 0 failed
- **P-2:** none (the patch changes no test file outside P-1)
- **P-3:** `python3 -m py_compile scripts/finish_route.py scripts/dc_slip_census.py scripts/lane_log.py` → rc=0
- **P-4:** `git diff --stat main` → only the ALLOWED files: `scripts/dc_slip_census.py` (+154), `scripts/finish_route.py` (+50), `scripts/lane_log.py` (+157), `tests/test_dc_slip_census_1.py` (+100), `tests/test_finish_route_preview_inputs_1.py` (+200), `tests/test_lane_log_1.py` (+84) — 6 files, 745 insertions

## G-2 fixes
- none (every P-line green on the patch as applied)

## Not run by the executor
- The pinset / full unit suite (the route gate runs them). No existing test edited.
- The only `~/_eos` read was the patch file itself, for G-1's sha256 and apply.
