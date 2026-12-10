# HANDBACK — ORCH-RETRO78-GUARDS-BUNDLE-1 (Kanban 1412 + 1413 + 1414)

## STATUS: DONE

**Commit:** `7c08a81` — ORCH-RETRO78-GUARDS-BUNDLE-1 (8 files, +1489 −3), on `64b75bf`.

## Predecessor
`git merge-base --is-ancestor ba9565a HEAD` → exit 0 (HEAD `64b75bf`).

## A0 (at HEAD, before any edit)
1. `git grep -n -E 'status_probe|auth_watch|AUTH_ALERT|_nightly_through_pause|med_dosage|MED_PATHS' -- executor_auth.py queue_daemon.py prefire.py` → no output.
2. `git grep -n -F 'if self.status != "running":' -- queue_daemon.py` → `queue_daemon.py:2713:            if self.status != "running":` (1 line).
3. `git grep -n -F 'failures += named_input_problems(filepath)' -- prefire.py` → `prefire.py:2320:        failures += named_input_problems(filepath)                      # INPUTS [ORCH-PREFIRE-DRYRUN-GATE-1]` (1 line).
4. `ls prefire_med_dosage_paths.json scripts/t2_prompt_check.py tests/test_executor_auth_watch_1.py tests/test_t2_prompt_build_check_1.py tests/test_med_dosage_truth_1.py` → all five "No such file or directory".

## G-1
- `sha256sum ~/_eos/s7core79/laneORCH2/orch-retro78-guards-bundle-1.patch` → `1b280d12d3adbe63d60de939fe3e262f2506b79c881ba09f5541eaae3d284ded` (match).
- Tests-only `git apply --include=…` (3 files) → exit 0. RED below. `git apply -R` with the same three `--include` → exit 0.
- Full `git apply <patch>` → exit 0; 8 files, +1489 −3. `git apply -R --check <patch>` → exit 0. No other edit.

## RED (each new file alone, tests only applied)
- `tests/test_executor_auth_watch_1.py` → `17 failed, 5 passed in 0.50s` (matches brief)
- `tests/test_t2_prompt_build_check_1.py` → `1 error in 0.13s` (matches brief)
- `tests/test_med_dosage_truth_1.py` → `1 failed, 15 errors in 5.95s` (matches brief)

## PREDICATES
- **P-1:** `pytest -q tests/test_executor_auth_watch_1.py tests/test_t2_prompt_build_check_1.py tests/test_med_dosage_truth_1.py` → `60 passed in 7.91s`.
- **P-2:** `python -m py_compile executor_auth.py queue_daemon.py prefire.py scripts/t2_prompt_check.py` → exit 0.

Note: the fire worktree has no `venv/`; P-1, P-2 and RED ran with `~/spectricom-orchestrator/venv/bin/python` (the same repo's venv) against the worktree's files. No full suite or related set was run (the gate runs it).

## Items
- **1412 EXECUTOR-AUTH-WATCH-1** — RED: 17 failed / 5 passed (no `status_probe`, no watch, no nightly-through-pause; the 5 base passes are W-5's other-pause and kill-switch controls). GREEN: all 22 pass in P-1. Files: `executor_auth.py`, `queue_daemon.py`, `tests/test_executor_auth_watch_1.py`.
- **1413 T2-PROMPT-BUILD-CHECK-1** — RED: 1 collection error (no `scripts/t2_prompt_check.py`). GREEN: passes in P-1. Files: `scripts/t2_prompt_check.py`, `tests/test_t2_prompt_build_check_1.py`.
- **1414 MED-DOSAGE-TRUTH-1** — RED: 1 failed, 15 errors (no `MED_PATHS` / `prefire_med_dosage_paths.json`). GREEN: passes in P-1. Files: `prefire.py`, `prefire_med_dosage_paths.json`, `tests/test_med_dosage_truth_1.py`.

## RULE #8
None — no existing test or assertion edited. Only ALLOWED FILES changed.

## Safety
No daemon signal, restart, pause or resume; no `state/` write; no `.env`, token or credential read; no store or live `claude` call. A daemon restart in a quiet window (Gemma, AFTER MERGE) loads the watch and the nightly-through-auth-pause; the prefire MED check and the script take effect on merge.
