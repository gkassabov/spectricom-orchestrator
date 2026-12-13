# KANBAN-CENSUS-1 handback (Kanban 1601, 1602, 1603, 1604, 1605)

## STATUS: DONE

Commit: `c1291e5` (KANBAN-CENSUS-1), on branch `orch-orch-00000kc1-orch-kanban-census-bundle-1`. Not pushed.

## Predecessor
- `git merge-base --is-ancestor df2a27b HEAD` → exit 0 (ancestor).

## A0 · as built (pasted at HEAD 993cd0c, before any edit)
1. `git grep -n -E 'close-backlog|LINK_CLOSE_ENV|link_targets' -- scripts/kanban_write.py` → no output (exit 1).
2. `git grep -n -E 'pool_blocked|POOL_OFF_VAR' -- ask_lint.py` → no output (exit 1); `git grep -n -E 'KROWS|kanban_line_problems' -- prefire.py` → no output (exit 1).
3. `git grep -n -F 'failures += ask_problems(filepath)' -- prefire.py` → one line:
   `prefire.py:3696:        failures += ask_problems(filepath)                              # ASK [ASK-LINT-1] at enqueue, not the fire`;
   `ls scripts/kanban_census.py` → `ls: cannot access 'scripts/kanban_census.py': No such file or directory`.

## G-1
- `sha256sum ~/_eos/s7core83/laneB/patches/orch-kanban-census-1.patch` → `681940de5c7ff01be0ce8ba708faad0859754ecaf75cc7df63c20b05e5cc46dc` (matches).
- RED (the five test files applied alone with `--include`, run alone with `--continue-on-collection-errors`): `21 failed, 3 passed, 11 errors in 1.38s` — same count as the brief's RED.
- Rest of the patch applied with the five `--exclude=` → applied cleanly; `git diff --stat`: `ask_lint.py | 54`, `prefire.py | 64`, `scripts/kanban_write.py | 151` (266 insertions, 3 deletions), plus new `scripts/kanban_census.py`.

## PREDICATES
- **P-1:** `python3 -m pytest -q tests/test_kanban_close_backlog_1.py tests/test_kanban_backlog_link_close_1.py tests/test_kanban_census_1.py tests/test_ask_lint_pool_blocked_1.py tests/test_prefire_kanban_line_rows_1.py` → `39 passed in 1.31s` ✔
- **P-2:** `python3 -m pytest -q tests/test_kanban_auto_close_1.py tests/test_kanban_backlog_mint_1.py tests/test_kanban_mint_lint_1.py tests/test_kanban_row_lint_1.py tests/test_ask_lint_1.py` → `45 passed in 3.64s`, none edited ✔
- **P-3:** `python3 -m py_compile scripts/kanban_write.py scripts/kanban_census.py ask_lint.py prefire.py` → exit 0 ✔
- **P-4:** `git diff --stat main` → 9 files, all in ALLOWED FILES: `ask_lint.py`, `prefire.py`, `scripts/kanban_census.py`, `scripts/kanban_write.py`, `tests/test_ask_lint_pool_blocked_1.py`, `tests/test_kanban_backlog_link_close_1.py`, `tests/test_kanban_census_1.py`, `tests/test_kanban_close_backlog_1.py`, `tests/test_prefire_kanban_line_rows_1.py` (944 insertions, 3 deletions) ✔

## G-2 fixes
- None. The patch went green as applied.

## Notes
- Typecheck: none run. This is a Python repo with no tsc config; P-3 py_compile stands in for it.
- Not run here (left to the gate): the full suite and the brief's RULE #8 pinset. No existing test or assertion was edited.
- Nothing live was touched: no real Kanban, queue, daemon state or `.env`. The census was not run against the real board.
