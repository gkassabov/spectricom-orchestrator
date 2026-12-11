# HANDBACK — ORCH-RECHECK-BACKLOG-DEPTH-BUNDLE-1 (Kanban 1424 + 1425 + 1426)

## STATUS: DONE

**Commit:** `67c5317` — ORCH-RECHECK-BACKLOG-DEPTH-BUNDLE-1 (6 files, +452 −14), on `0e28cb3`.

## Predecessor
`git merge-base --is-ancestor 64b75bf HEAD` → exit 0 (HEAD `0e28cb3`).

## A0 (at HEAD, before any edit)
1. `git grep -n -F '("recheck-red:", "a red re-check (SD-2)"),' -- queue_daemon.py` → `queue_daemon.py:244:                       ("recheck-red:", "a red re-check (SD-2)"),` (1 line).
2. `git grep -n -E 'RECHECK-RED-RESUME-1|QUEUE-DEPTH-2|queue_depth|KANBAN-BACKLOG-MINT-1|MINT_STATES' -- queue_daemon.py scripts/kanban_write.py` → no output (exit 1).
3. `git grep -n -F 'State does not start READY (rule #10: a row is minted READY)' -- scripts/kanban_write.py` → `scripts/kanban_write.py:175:                problems.append(f"row {top + k}: State does not start READY (rule #10: a row is minted READY)")` (1 line).
4. `ls tests/test_recheck_red_resume_1.py tests/test_kanban_backlog_mint_1.py tests/test_queue_depth_2.py` → all three "No such file or directory".

## G-1
- `sha256sum ~/_eos/s7core80/laneORCH/orch-queue-guards-bundle-2.patch` → `eb97b7035459e3d9d72fa88303b629dee1b43535adc5eaf752cb7c6de53092f7` (match).
- Tests-only `git apply` with the four `--include` → exit 0. RED below. `git apply -R` with the same four `--include` → exit 0 (tree clean again).
- Full `git apply <patch>` → exit 0; 6 files, +452 −14. `git apply -R --check <patch>` → exit 0. No other edit.

## RED (each file alone, tests only applied)
- `tests/test_recheck_red_resume_1.py` → `11 failed, 30 passed in 1.71s` (matches brief)
- `tests/test_orch_resume_guard_1.py` → `4 failed, 89 passed in 2.04s` (matches brief)
- `tests/test_kanban_backlog_mint_1.py` → `11 failed, 1 passed in 1.08s` (matches brief)
- `tests/test_queue_depth_2.py` → `11 errors in 0.39s` (matches brief)

## PREDICATES
- **P-1:** `pytest -q tests/test_recheck_red_resume_1.py tests/test_orch_resume_guard_1.py tests/test_kanban_backlog_mint_1.py tests/test_queue_depth_2.py` → `157 passed in 3.36s`.
- **P-2:** `python -m py_compile queue_daemon.py scripts/kanban_write.py` → exit 0.

Note: the fire worktree has no `venv/`, so RED, P-1 and P-2 ran with `~/spectricom-orchestrator/venv/bin/python` (this repo's venv) against the worktree's files. No full suite or related set was run; the gate runs those.

## Items
- **1424 RECHECK-RED-RESUME-1** — RED: recheck-red: was still in `OWNER_STOP_PREFIXES` at base (RR-1 / RR-2 / GG-2 fail; GG-1 George-stop controls pass), and the 4 RULE #8 pins (N1 ×2, N2-other, S1) failed. GREEN: both files pass in P-1. Files: `queue_daemon.py`, `tests/test_recheck_red_resume_1.py`, `tests/test_orch_resume_guard_1.py`.
- **1425 KANBAN-BACKLOG-MINT-1** — RED: 11 failed, 1 passed (`mint` had no `--state`; the KB-3 READY-default control passes). GREEN: passes in P-1. Files: `scripts/kanban_write.py`, `tests/test_kanban_backlog_mint_1.py`.
- **1426 QUEUE-DEPTH-2** — RED: 11 errors (no `QUEUE_DEPTH_ENV` / `queue_depth`). GREEN: passes in P-1. Files: `queue_daemon.py`, `tests/test_queue_depth_2.py`.

## RULE #8
These are the only edits to an existing test, all in `tests/test_orch_resume_guard_1.py` and exactly as the brief lists them:
1. `"recheck-red:701-a-recheck.md"` moved from `GEORGE_STOPS` to the end of `LIFTABLE`.
2. `test_O1_the_record_survives_a_restart_and_is_daemon_owned` now pauses on `"two-product-reds:701-a.md,702-b.md"`.
3. `test_S1_the_rule_names_its_classes` now expects `["two-product-reds:", "safety-red:", "executor-auth:"]`.

No other file outside ALLOWED FILES changed.

## Safety
I did not signal, restart, pause or resume the daemon, wrote nothing to `state/`, `queue/` or `queue-state.json`, and read no `.env`, token or credential. 1425 and 1426 take effect on merge. For 1424, the CLI half takes effect on merge, but the running daemon only picks up its half after a restart in a quiet window. That restart is Gemma's (AFTER MERGE, rule #12).
