# ORCH-GLUE-BUNDLE-1 — handback (Kanban 1353 + 1354 + 1355)

## STATUS: DONE

**Commit:** `c467ffa` — ORCH-GLUE-BUNDLE-1 (1353 + 1354 + 1355), one commit for all three; 6 files, +642 −0.
**Branch:** `orch-orch-000001353-orch-glue-bundle-1`, on top of `83bc4ab`.

## Predecessor
`git merge-base --is-ancestor 83bc4ab HEAD` → yes.

## A0 (at HEAD, before any edit)
1. `git grep -c -E 'of_cred|OF_CREDS' -- scripts/owner_flow.sh` → no output.
2. `git grep -n -F 'exit "$rc"' -- scripts/owner_flow.sh` → 1 line: `scripts/owner_flow.sh:67:        exit "$rc"`.
3. `ls scripts/kanban_row.py scripts/merge_wait.py tests/test_owner_flow_cred_shred_1.py tests/test_kanban_row_lint_1.py tests/test_merge_wait_stem_1.py` → none exist (5 × "No such file or directory").
4. `canon_assert.py:544:def route_merged(repo: QueueRepo, brief: str) -> Optional[tuple[str, str, str]]:` → 1; `prefire.py:1022:def queue_repo(name: str) -> Optional[QueueRepo]:` → 1.

## G-1
- `sha256sum ~/_eos/s7core78/laneORCH/orch-glue-bundle-1.patch` → `19d67b4d94ae0fd438a8f357360ab308e60dd84a98ae33204cc8fbaa3f996d1d` (matches).
- Tests-only `git apply --include=…(3 test files)` → 0. RED run below.
- `git apply -R` with the same three `--include` → 0; `git apply <patch>` → 0 (6 files, +642 −0); `git apply -R --check <patch>` → 0. No other edit.

## RED (each new test file alone, tests only applied)
- 1353 `tests/test_owner_flow_cred_shred_1.py` → `6 failed, 1 passed in 0.66s`
- 1354 `tests/test_kanban_row_lint_1.py` → `1 error in 0.49s`
- 1355 `tests/test_merge_wait_stem_1.py` → `1 error in 0.65s`

## PREDICATES
- **P-1:** `pytest -q tests/test_owner_flow_cred_shred_1.py tests/test_kanban_row_lint_1.py tests/test_merge_wait_stem_1.py` → `23 passed in 3.87s`.
- **P-2:** not run by the executor. The run rules allow only the test files this route added, so the pre-merge gate runs these (as the brief provides). No existing test or assertion was edited.
- **P-3:** `python3 -m py_compile scripts/kanban_row.py scripts/merge_wait.py` → 0; `bash -n scripts/owner_flow.sh scripts/queue_take.sh` → 0.

Interpreter note: this worktree has no `venv/`, so pytest ran with `~/spectricom-orchestrator/venv/bin/python`.

## Items
- **1353 OWNER-FLOW-CRED-SHRED-1:** RED: `of_cred` did not exist (6 failed; CS-7, the no-credential control, passed). GREEN: 7 of 7 passed. Files: `scripts/owner_flow.sh`, `tests/test_owner_flow_cred_shred_1.py`.
- **1354 KANBAN-ROW-LINT-1:** RED: no `kanban_row` module (1 collection error). GREEN: 8 of 8 passed. Files: `scripts/kanban_row.py`, `tests/test_kanban_row_lint_1.py`.
- **1355 MERGE-WAIT-STEM-1:** RED: no `merge_wait` module (1 collection error). GREEN: 8 of 8 passed. Files: `scripts/merge_wait.py`, `tests/test_merge_wait_stem_1.py`.

## Scope
Only the ALLOWED FILES were changed. `orchestrator.py`, `queue_daemon.py`, `prefire.py` and `executor/**` were not touched. The daemon was not signalled. No `.env`, token or credential file was read.
