## STATUS: DONE

# ORCH-BUG-ROWS-TRUTH-BUNDLE-1 handback (Kanban 2018, 2019, 2020)

**Commit:** `c0eae35` (3 edited: `scripts/bug_registry_write.py`, `prefire.py`, `scripts/finish_route.py`; 3 new: `tests/test_bug_rows_own_list_1.py`, `tests/test_bug_row_head_only_1.py`, `tests/test_prefire_bug_rows_1.py`). The saved patch was applied verbatim.

## Predecessor
- `git merge-base --is-ancestor 6a217dc HEAD` → rc=0

## A0 (at HEAD, before any edit)
1. `git ls-files tests/test_bug_rows_own_list_1.py tests/test_bug_row_head_only_1.py tests/test_prefire_bug_rows_1.py` → no output
2. `scripts/bug_registry_write.py:52:def bug_ids(brief: Path) -> list:` → one line
3. `prefire.py:5207:        failures += p2scope_problems(filepath)                          # P2SCOPE [BRIEF-P2-SCOPE-1]` → one line
4. `scripts/finish_route.py:126:                "SELFCOUNT", "A0CHECK", "T1WATCH", "STEMCLASS", "TESTGUARD", "STUB", "OWNER")` → one line

## G-1
- sha256: `9fa78ea2b5de7ebdbaa56376e41824a5638a6eac83487bc883f76d969b3a8179` (matches)
- RED (`git apply --include='tests/*'`, the three new test files on main's code): **23 failed, 1 passed, 7 errors in 0.34s**
- `git apply -R --include='tests/*'` → `git apply` (3 edited, 3 new) → `git apply -R --check` → exit 0

## Predicates
- **P-1:** `python3 -m pytest -q tests/test_bug_rows_own_list_1.py tests/test_bug_row_head_only_1.py tests/test_prefire_bug_rows_1.py` → **31 passed in 0.45s**
- **P-2:** none (the patch changes no other test file)
- **P-3:** `python3 -m py_compile scripts/bug_registry_write.py prefire.py scripts/finish_route.py` → rc=0
- **P-4:** `git diff --stat main` → `prefire.py | 69 +`, `scripts/bug_registry_write.py | 71 +-`, `scripts/finish_route.py | 3 +-` (3 files, 136 insertions, 7 deletions) plus the three new test files. Only ALLOWED FILES were touched.

## G-2 fixes
- None. Every P-line passed on the first run.

## Not run by the executor
- The pinset and the full unit suite. Per the brief's GATE RUNS and the test-scope rule, the route gate runs these.
