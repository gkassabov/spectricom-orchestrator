# KANBAN-LINE-TRUTH-1 — handback (Kanban 1618, 1619, 1620, 1621)

## STATUS: DONE

**Commit:** `bf2f390a8605f92d9cd86060f04bb85435afabd4` (`bf2f390`) on `orch-orch-00000kl1-orch-kanban-line-truth-bundle-1`, not pushed.

## Predecessor
`git merge-base --is-ancestor b763c0f HEAD` → exit 0 (ancestor).

## A0 · as built (at HEAD before any edit)
1. `git grep -n -E 'kanban_line_rows|kanban_line_unread|KANBAN_UNREAD|merged_commit|_HOLD_MORE' -- prefire.py queue_daemon.py scripts/kanban_census.py` → no output.
2. `git grep -n -F 'for n in _KANBAN_ROW_NUM.findall(m.group("text")) if m else []:' -- prefire.py queue_daemon.py` →
   ```
   prefire.py:2434:    for n in _KANBAN_ROW_NUM.findall(m.group("text")) if m else []:
   queue_daemon.py:853:    for n in _KANBAN_ROW_NUM.findall(m.group("text")) if m else []:
   ```
3. `git grep -n -F 'CLASSES = ("enqueue", "author", "queued", "parked", "fired", "authored", "hold")' -- scripts/kanban_census.py` →
   ```
   scripts/kanban_census.py:44:CLASSES = ("enqueue", "author", "queued", "parked", "fired", "authored", "hold")
   ```

## G-1
- `sha256sum ~/_eos/s7core83/laneB/patches/orch-kanban-line-truth-1.patch` → `1069dbe6ee1d8b549258a78b0c9aa902c2b4744852b95c8ca625596d218a74ec` (matches).
- RED: applied the four new test files on their own (`git apply --include=…`) and ran them alone → `46 failed, 3 errors in 2.47s` (brief: `46 failed, 3 errors`).
- GREEN: applied the rest of the patch with the same four `--exclude=` → applied cleanly.
- KL1-G1: `tests/test_prefire_kanban_line_rows_1.py` changes only the granted lines: `SEMI` added, KR-1 asserts `kanban_line_problems(DF2) == []` and pins the refusal on `SEMI`, KR-3 builds from `SEMI`.

## G-2
None. Every P-line passed with the patch applied verbatim.

## PREDICATES
- **P-1:** `python3 -m pytest -q tests/test_kanban_line_row_list_1.py tests/test_kanban_auto_close_unread_1.py tests/test_kanban_census_closable_1.py tests/test_kanban_census_hold_words_1.py` → `49 passed in 1.66s`.
- **P-2:** `python3 -m pytest -q tests/test_prefire_kanban_line_rows_1.py tests/test_kanban_auto_close_1.py tests/test_kanban_census_1.py tests/test_refire_cap_2.py` → `24 passed in 3.48s` (the first file with KL1-G1 only).
- **P-3:** `python3 -m py_compile prefire.py queue_daemon.py scripts/kanban_census.py` → exit 0.
- **P-4:** `git diff --stat main` (before commit; new files untracked) → `prefire.py`, `queue_daemon.py`, `scripts/kanban_census.py`, `tests/test_prefire_kanban_line_rows_1.py` modified, plus the four new test files untracked. All are ALLOWED FILES. The commit holds those 8 files: 453 insertions, 26 deletions.

## Not run
No full suite and no other test files (targeted scope, D-S7CORE30-05); the gate runs them.

## Note (dead code, not deleted)
- `queue_daemon.py:843` `_KANBAN_ROW_NUM` is now unused: `kanban_rows_of` calls `prefire.kanban_line_rows`, and no test references `queue_daemon._KANBAN_ROW_NUM`. I left it in place because the brief says to apply the patch verbatim (sha-pinned). A follow-up can remove it.

## Not done (per brief)
Daemon restart (Gemma, quiet window); no Kanban row closed; no push.
