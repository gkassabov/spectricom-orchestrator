# ORCH-QUEUE-RETRO-BUNDLE-1 — handback (Kanban 1376 + 1377 + 1378)

## STATUS: DONE

**Commit:** `ddd99a1` — ORCH-QUEUE-RETRO-BUNDLE-1 (1376 + 1377 + 1378), one commit for all three; 5 files, +821 −4.
**Branch:** `orch-orch-000001376-orch-queue-retro-bundle-1`, on top of `59dbaf3`.

## Predecessor
`git merge-base --is-ancestor 668548d HEAD` → exit 0 (yes); HEAD was `59dbaf3`.

## A0 (at HEAD, before any edit)
1. `git grep -n -E 'RED_LANE|red_on_main|auto_close|KANBAN_CLOSE' -- queue_daemon.py` → no output.
2. `git grep -n -F 'return f"red-on-main:{name}"' -- queue_daemon.py` → 1 line: `queue_daemon.py:1777:            return f"red-on-main:{name}"`.
3. `git grep -n -F 'def lint_row(row: str, n_cells: int, state_col: int = STATE_COL) -> list:' -- scripts/kanban_row.py` → 1 line: `scripts/kanban_row.py:50:def lint_row(row: str, n_cells: int, state_col: int = STATE_COL) -> list:`.
4. `ls scripts/kanban_write.py` and the three new test files → none exist (4 × "No such file or directory").

## G-1
- `sha256sum ~/_eos/s7core78/laneORCH2/orch-queue-retro-bundle-1.patch` → `0d296d624eb320023fb5bfdb6a7e2e551bdf99b382e1f12a81f5c8373d8a7ab5` (matches).
- Tests-only `git apply --include=…(3 test files)` → 0. RED run below.
- `git apply -R` with the same three `--include` → 0; `git apply <patch>` → 0 (5 files, +821 −4); `git apply -R --check <patch>` → 0. No other edit.

## RED (each new test file alone, tests only applied)
- 1376 `tests/test_red_main_lane_1.py` → `9 failed in 1.30s`
- 1377 `tests/test_kanban_mint_lint_1.py` → `1 error in 0.11s` (collection: no `kanban_write` module)
- 1378 `tests/test_kanban_auto_close_1.py` → `5 errors in 0.37s`

All three match the brief's RED counts.

## PREDICATES
- **P-1:** `pytest -q tests/test_red_main_lane_1.py tests/test_kanban_mint_lint_1.py tests/test_kanban_auto_close_1.py` → `23 passed in 3.11s`.
- **P-2:** not run by the executor. The run rules allow only the test files this route added, so the pre-merge gate runs the 30-file keep-green leg (as the brief provides). No existing test or assertion was edited.
- **P-3:** `python3 -m py_compile queue_daemon.py scripts/kanban_write.py` → 0.

Interpreter note: this worktree has no `venv/`, so pytest ran with `~/spectricom-orchestrator/venv/bin/python`.

## Items
- **1376 RED-MAIN-LANE-1:** RED: the daemon had no red lane (9 failed). GREEN: 9 of 9 passed. Files: `queue_daemon.py` (`red_on_main` state, `red_lane_problems`, `red_fix_paths`, `_red_lane_step`, `_end_red_lane`, `_after_red`, `_next_brief`, `run_loop`), `tests/test_red_main_lane_1.py`.
- **1377 KANBAN-MINT-LINT-1:** RED: no `scripts/kanban_write.py` module (1 collection error). GREEN: 9 of 9 passed. Files: `scripts/kanban_write.py` (new), `tests/test_kanban_mint_lint_1.py`.
- **1378 KANBAN-AUTO-CLOSE-1:** RED: no `KANBAN_CLOSE_LOCK_WAIT_S` / `auto_close` in the daemon (5 errors). GREEN: 5 of 5 passed. Files: `queue_daemon.py` (`kanban_rows_of`, `auto_close`, the call after an exit-0 route), `tests/test_kanban_auto_close_1.py`.

## Scope
Only the ALLOWED FILES were changed. `orchestrator.py`, `prefire.py` and `executor/**` were not touched. The daemon was not signalled. No `.env`, token or credential file was read, and the canon Kanban board was not written (the tests use tmp_path boards and locks). The AFTER MERGE items are Gemma's and this route did not do them: the daemon restart in a quiet window, the `~/_eos` minter switch, and the hand flip of rows 1376 / 1377 / 1378 to merged.
