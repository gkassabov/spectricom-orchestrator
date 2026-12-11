# ORCH-AUTOPUSH-REFIRE-CAP-BUNDLE-1 — handback (Kanban 1434 + 1435)

## STATUS: DONE

**Commit:** `ea248ce` — one commit for both items (patch applied verbatim, 5 files, +443).

## Predecessor
`git merge-base --is-ancestor 23ad9c2 HEAD` → exit 0 (HEAD was `74c9942`).

## A0 · as built (at HEAD `74c9942`, before any edit)
1. `queue_daemon.py:1809:        problems = prefire.enqueue_problems(src, REPOS_CONFIG)` → 1 line.
2. `queue_daemon.py:2850:                said = auto_close(QUEUE_DONE / batch_name if (QUEUE_DONE / batch_name).exists() else next_batch,` → 1 line.
3. `AUTO-PUSH-AFTER-MERGE-1|auto_push|REFIRE-CAP-2|refire_problems` in queue_daemon.py / prefire.py / config/repos.yaml → no output.
4. `git.*\bpush\b` in queue_daemon.py / orchestrator.py → only the two `git stash push` lines: `queue_daemon.py:2508` (`stash = git(f"stash push -u -m …")`) and `queue_daemon.py:2510` (the print naming `git stash push -u`); orchestrator.py none.
5. `ls tests/test_auto_push_after_merge_1.py tests/test_refire_cap_2.py` → neither exists.

## G-1
- `sha256sum ~/_eos/s7core80/laneX/orch-hp1-bundle-1.patch` → `3e075be75cf7b79fcfdc32b253346da70a4b948543ed246be8ad4e793a91e713` (matches).
- Tests-only `git apply --include=…` → 0; RED runs below; `git apply -R` (same includes) → 0; `git apply <patch>` → 0 (5 files, +443); `git apply -R --check <patch>` → 0. No other edit.

## RED (each file alone, tests only applied)
- `tests/test_auto_push_after_merge_1.py` → `1 failed, 5 errors in 3.51s` (fixture: no `AUTO_PUSH_KEY` / `AUTO_PUSH_ENV` / `push_events_file`; AP-6 finds no repo opted in) — matches the brief.
- `tests/test_refire_cap_2.py` → `6 errors in 0.65s` (fixture: no `REFIRE_ENV` / `LOGS_DIR`) — matches the brief.

## PREDICATES
- **P-1:** `pytest -q tests/test_auto_push_after_merge_1.py tests/test_refire_cap_2.py` → `12 passed in 3.12s`.
- **P-2:** `py_compile queue_daemon.py prefire.py` → 0; `yaml.safe_load(config/repos.yaml)` → 0.
- Interpreter note: this fire's worktree has no `venv/`, so the P-lines ran with the main checkout's interpreter by absolute path (`~/spectricom-orchestrator/venv/bin/python`), importing this worktree's code (CWD).

## Items
- **1434 AUTO-PUSH-AFTER-MERGE-1** — RED: no `AUTO_PUSH_*` names / `auto_push` key (1 failed, 5 errors). GREEN: 6/6 of the file's tests pass. Files: `queue_daemon.py` (`auto_push`, `_push_event`, `_git_out`, `push_events_file`, constants; `run_loop` calls it after the auto-close), `config/repos.yaml` (`auto_push: true` on clinical-mp and orchestrator), `tests/test_auto_push_after_merge_1.py` (new).
- **1435 REFIRE-CAP-2** — RED: no `REFIRE_ENV` / `LOGS_DIR` (6 errors). GREEN: 6/6 of the file's tests pass. Files: `prefire.py` (`refire_problems` + helpers, first in `check()`), `queue_daemon.py` (`enqueue` calls `refire_problems` after `enqueue_problems`), `tests/test_refire_cap_2.py` (new).

## Not done by the executor (per brief)
No push, no daemon restart/signal, no write to `state/`, `queue/`, `logs/` or `queue-state.json`. The daemon restart (rule #12) for 1434 and 1435's enqueue half is Gemma's, per AFTER MERGE.
