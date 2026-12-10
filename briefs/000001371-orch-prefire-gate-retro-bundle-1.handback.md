# ORCH-PREFIRE-GATE-RETRO-BUNDLE-1 — handback (Kanban 1371 + 1372 + 1373 + 1374 + 1375)

## STATUS: DONE

**Commit:** `c35c342` — ORCH-PREFIRE-GATE-RETRO-BUNDLE-1 (1371 + 1372 + 1373 + 1374 + 1375), one commit for all five; 9 files, +734 −12.
**Branch:** `orch-orch-000001371-orch-prefire-gate-retro-bundle-1`, on top of `668548d`.

## Predecessor
`git merge-base --is-ancestor 668548d HEAD` → exit 0 (yes); HEAD was `668548d`.

## A0 (at HEAD, before any edit)
1. `git grep -c -E 'live_probe|LIVE RUN|a11_queued|--enqueue' -- prefire.py` → no output.
2. `git grep -n -F 'SIT_RELATED_EXTRA_KEY' -- orchestrator.py` → no output; `git grep -n -F 'def _sit_related_files(repo_path: Path, plan: SitPlan, diff: "BranchDiff") -> tuple:' -- orchestrator.py` → 1 line: `orchestrator.py:2727:def _sit_related_files(repo_path: Path, plan: SitPlan, diff: "BranchDiff") -> tuple:`.
3. `git grep -n -i 'report_only' -- scripts/pilot_refresh.py` → no output; `git grep -n -F 't1 = post_switch_checks(cfg, host, sha, args, log)' -- scripts/pilot_refresh.py` → 1 line: `scripts/pilot_refresh.py:695:        t1 = post_switch_checks(cfg, host, sha, args, log)`.
4. `git grep -n -E 'sit_related_extra|live_probe_paths|small-fixes-23' -- config/repos.yaml` → no output.
5. `ls` of the five new test files → none exist (5 × "No such file or directory").

## G-1
- `sha256sum ~/_eos/s7core78/laneORCH2/orch-prefire-gate-retro-bundle-1.patch` → `67f2ef0d795716d7ab45fd9ae465e5db339073bb6b20d0fde626a767d087ae5e` (matches).
- Tests-only `git apply --include=…(5 test files)` → 0. RED run below.
- `git apply -R` with the same five `--include` → 0; `git apply <patch>` → 0 (9 files, +734 −12); `git apply -R --check <patch>` → 0. No other edit.

## RED (each new test file alone, tests only applied)
- 1371 `tests/test_script_live_probe_1.py` → `1 failed, 13 errors in 0.55s`
- 1372 `tests/test_rollback_check_report_only_1.py` → `5 failed in 10.02s`
- 1373 `tests/test_sit_data_map_1.py` → `11 failed in 0.61s`
- 1374 `tests/test_sf23_hashed_answer_map_1.py` → `2 failed, 1 passed in 0.19s`
- 1375 `tests/test_a11_queued_enqueue_1.py` → `9 failed in 1.03s`

All five match the brief's RED counts.

## PREDICATES
- **P-1:** `pytest -q tests/test_script_live_probe_1.py tests/test_rollback_check_report_only_1.py tests/test_sit_data_map_1.py tests/test_sf23_hashed_answer_map_1.py tests/test_a11_queued_enqueue_1.py` → `42 passed in 1.86s`.
- **P-2:** not run by the executor. The run rules allow only the test files this route added, so the pre-merge gate runs the 37-file keep-green leg (as the brief provides). No existing test or assertion was edited.
- **P-3:** `python3 -m py_compile prefire.py orchestrator.py scripts/pilot_refresh.py` → 0; `python3 -c "import yaml; yaml.safe_load(open('config/repos.yaml'))"` → 0.

Interpreter note: this worktree has no `venv/`, so pytest ran with `~/spectricom-orchestrator/venv/bin/python`.

## Items
- **1371 SCRIPT-LIVE-PROBE-1:** RED: prefire had no LIVE check (1 failed, 13 errors). GREEN: 14 of 14 passed. Files: `prefire.py`, `config/repos.yaml` (`live_probe_paths`), `tests/test_script_live_probe_1.py`.
- **1372 ROLLBACK-CHECK-REPORT-ONLY-1:** RED: `pilot_refresh` had no `report_only` (5 failed). GREEN: 5 of 5 passed. Files: `scripts/pilot_refresh.py`, `tests/test_rollback_check_report_only_1.py`.
- **1373 SIT-DATA-MAP-1:** RED: no `SIT_RELATED_EXTRA_KEY` / `_sit_related_extra` (11 failed). GREEN: 11 of 11 passed. Files: `orchestrator.py`, `config/repos.yaml` (`sit_related_extra`), `tests/test_sit_data_map_1.py`.
- **1374 SF23-HASHED-ANSWER-MAP-1:** RED: no `unit_hashed_answers` (2 failed; the control passed). GREEN: 3 of 3 passed. Files: `orchestrator.py`, `config/repos.yaml` (`unit_hashed_answers`), `tests/test_sf23_hashed_answer_map_1.py`.
- **1375 A11-QUEUED-ENQUEUE-1:** RED: `check()` took no `enqueue` (9 failed). GREEN: 9 of 9 passed. Files: `prefire.py`, `tests/test_a11_queued_enqueue_1.py`.

## Scope
Only the ALLOWED FILES were changed. `queue_daemon.py` and `executor/**` were not touched. The daemon was not signalled. No `.env`, token or credential file was read. The AFTER MERGE items (daemon restart in a quiet window, `~/_eos` session glue, Kanban flip) are Gemma's and were not done here.
