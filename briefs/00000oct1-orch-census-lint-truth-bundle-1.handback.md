## STATUS: DONE

# ORCH-CENSUS-LINT-TRUTH-BUNDLE-1 handback (Kanban 2021, 2022, 2023)

**Commit:** `fd04f32` (2 edited: `scripts/bug_census.py`, `ask_lint.py`; 4 new: `scripts/cause_lint.py`, `tests/test_bug_census_no_number_1.py`, `tests/test_cause_lint_1.py`, `tests/test_ask_lint_plain_1.py`). The saved patch was applied verbatim.

## Predecessor
- `git merge-base --is-ancestor 6a217dc HEAD` → rc=0

## A0 (at HEAD, before any edit)
1. `git ls-files scripts/cause_lint.py tests/test_bug_census_no_number_1.py tests/test_cause_lint_1.py tests/test_ask_lint_plain_1.py` → no output
2. `scripts/bug_census.py:90:_ID = re.compile(r"(?<![A-Za-z0-9-])(?:SCA|BUG)-[A-Z0-9]+(?:-[A-Z0-9]+)*-(?:\d+|Y\d+|R\d+)(?![A-Za-z0-9-])")` → one line
3. `ask_lint.py:217:def brief_problems(filepath) -> list[str]:` → one line
4. `git grep -n -F 'PLAIN' -- ask_lint.py` → no output

## G-1
- sha256: `b66c765291693dc7313dc44927c1a57f42a899eac7b7d6b1ae5a78f52be0c9c0` (matches)
- RED (`git apply --include='tests/*'`, the three new test files on main's code): **1 error in 0.20s** (`ModuleNotFoundError: No module named 'cause_lint'` at collection)
- `git apply -R --include='tests/*'` → `git apply` (2 edited, 4 new) → `git apply -R --check` → exit 0

## Predicates
- **P-1:** `python3 -m pytest -q tests/test_bug_census_no_number_1.py tests/test_cause_lint_1.py tests/test_ask_lint_plain_1.py` → **16 passed in 0.17s**
- **P-2:** none (the patch changes no other test file)
- **P-3:** `python3 -m py_compile scripts/bug_census.py scripts/cause_lint.py ask_lint.py` → rc=0
- **P-4:** `git diff --stat main` → `ask_lint.py | 116 +-`, `scripts/bug_census.py | 9 +-`, `scripts/cause_lint.py | 135 +`, `tests/test_ask_lint_plain_1.py | 75 +`, `tests/test_bug_census_no_number_1.py | 58 +`, `tests/test_cause_lint_1.py | 83 +` (6 files, 470 insertions, 6 deletions). Only ALLOWED FILES were touched.

## G-2 fixes
- None. Every P-line passed on the first run.

## Not run by the executor
- The pinset and the full unit suite. Per the brief's GATE RUNS and the test-scope rule, the route gate runs these.
