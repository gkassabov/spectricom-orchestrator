## STATUS: DONE

# ORCH-CENSUS-TRUTH-BUNDLE-2 handback (Kanban 2028, 2029, 2030)

**Commit:** `333d70a` (3 edited: `scripts/flake_census.py`, `scripts/bug_census.py`, `scripts/kanban_census.py`; 3 new: `tests/test_flake_census_registry_fix_1.py`, `tests/test_bug_census_status_next_1.py`, `tests/test_kanban_census_bugs_1.py`). The saved patch was applied verbatim.

## Predecessor
- `git merge-base --is-ancestor 1c999d6 HEAD` → rc=0

## A0 (at HEAD, before any edit)
1. `git ls-files tests/test_flake_census_registry_fix_1.py tests/test_bug_census_status_next_1.py tests/test_kanban_census_bugs_1.py` → no output
2. `scripts/bug_census.py:113:_STATUS_COLS = ("status", "now", "state")` → one line
3. `scripts/flake_census.py:438:def since_fix(sightings: list, repos_yaml: Path, notes: list, last_change=None) -> tuple:` → one line
4. `git grep -n -F 'BUGS_VAR' -- scripts/kanban_census.py` → no output

## G-1
- sha256: `817b5e19a89e55cce23668a5a6ff04a360e23c94eda702b74955e921d7d326eb` (matches)
- RED (`git apply --include='tests/*'`, the three new test files on main's code): **14 failed, 1 passed in 1.14s**
- `git apply -R --include='tests/*'` → `git apply` (3 edited, 3 new) → `git apply -R --check` → exit 0

## Predicates
- **P-1:** `python3 -m pytest -q tests/test_flake_census_registry_fix_1.py tests/test_bug_census_status_next_1.py tests/test_kanban_census_bugs_1.py` → **15 passed in 1.15s**
- **P-2:** none (the patch changes no other test file)
- **P-3:** `python3 -m py_compile scripts/flake_census.py scripts/bug_census.py scripts/kanban_census.py` → rc=0
- **P-4:** `git diff --stat main` → `scripts/bug_census.py | 54 +-`, `scripts/flake_census.py | 162 +-`, `scripts/kanban_census.py | 55 +` (tracked); the three new test files untracked until the commit (patch stat: 6 files, 569 insertions, 16 deletions). Only ALLOWED FILES were touched.

## G-2 fixes
- None. Every P-line passed on the first run.

## Not run by the executor
- The pinset and the full unit suite. Per the brief's GATE RUNS and the test-scope rule, the route gate runs these.
