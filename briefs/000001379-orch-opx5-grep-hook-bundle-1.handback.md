# ORCH-OPX5-GREP-HOOK-BUNDLE-1 — handback (Kanban 1379 + 1380)

## STATUS: DONE

**Commit:** `0ae961f` — ORCH-OPX5-GREP-HOOK-BUNDLE-1 (1379 + 1380), one commit for both; 4 files, +761 −12.
**Branch:** `orch-orch-000001379-orch-opx5-grep-hook-bundle-1`, on top of `7880801`.

## Predecessor
`git merge-base --is-ancestor 668548d HEAD` → exit 0 (yes); HEAD was `7880801`.

## A0 (at HEAD, before any edit)
1. `git grep -n -E 'def (route_key|names_route|read_fires|measure|cfr_cell|repair_cell|policy_cell)' -- scripts/opx5.py` → no output.
2. `git grep -n -F '623 ORCH-LEDGER-CHAIN-1' -- scripts/opx5.py` → 2 lines: `scripts/opx5.py:24:    "cfr": "not measured — the ledger's merge SHAs and gate verdicts (623 ORCH-LEDGER-CHAIN-1) are not read by this "` and `scripts/opx5.py:27:    "repair": "not measured — FAIL→merge pairs need the ledger (623 ORCH-LEDGER-CHAIN-1)",`.
3. `git grep -n -E 'TONI_WIDE_GREP|wide grep|heavy_leg' -- executor/hooks/long_wait.py` → no output.
4. `git grep -n -F 'def _grep_paths(seg: list[str]):' -- scripts/heavy_leg.py` → 1 line: `scripts/heavy_leg.py:281:def _grep_paths(seg: list[str]):`. `git grep -n -F 'return None, nf._cd(d, args)' -- executor/hooks/long_wait.py` → 1 line: `executor/hooks/long_wait.py:102:        return None, nf._cd(d, args)`.
5. `ls tests/test_opx5_cells_1_3.py tests/test_lane_grep_hook_1.py` → neither exists (2 × "No such file or directory").

## G-1
- `sha256sum ~/_eos/s7core78/laneORCH3/orch-opx5-grep-hook-bundle-1.patch` → `3576f0558173b944f77af257c965cc2ce418ca5b779e3eec48f663db17e5a2be` (matches).
- Tests-only `git apply --include='tests/test_opx5_cells_1_3.py' --include='tests/test_lane_grep_hook_1.py'` → 0. RED run below.
- `git apply -R` with the same two `--include` → 0; `git apply <patch>` → 0 (4 files, +761 −12); `git apply -R --check <patch>` → 0. No other edit.

## RED (each new test file alone, tests only applied)
- 1379 `tests/test_opx5_cells_1_3.py` → `22 failed in 1.08s`
- 1380 `tests/test_lane_grep_hook_1.py` → `17 failed, 17 passed in 2.10s`

Both match the brief's RED counts.

## PREDICATES
- **P-1:** `pytest -q tests/test_opx5_cells_1_3.py tests/test_lane_grep_hook_1.py` → `56 passed in 17.85s`.
- **P-2:** not run by the executor. The run rules allow only the test files this route added, so the pre-merge gate runs the 18-file keep-green leg (as the brief provides). No existing test or assertion was edited.
- **P-3:** `python3 -m py_compile scripts/opx5.py executor/hooks/long_wait.py` → 0.

Interpreter note: this worktree has no `venv/`, so pytest ran with `~/spectricom-orchestrator/venv/bin/python`.

## Items
- **1379 OPX5-CELLS-1-3:** RED: opx5 had no measured cells, and `row()` took no `log_tz` (22 failed). GREEN: 22 of 22 passed. Files: `scripts/opx5.py` (`row`; new `measure`, `read_fires`, `first_parent`, `load_repos`, `names_route`, `route_key`, `cfr_cell`, `repair`, `repair_cell`, `policy_cell`, `_local`), `tests/test_opx5_cells_1_3.py`.
- **1380 LANE-GREP-HOOK-1:** RED: every wide search was allowed, nothing was logged, there was no heavy_leg reader and no cell-4 count (17 failed; the 17 passing are the G2 allowed-reads and G4 off-switch guards). GREEN: 34 of 34 passed. Files: `executor/hooks/long_wait.py` (`judge_words`, `fallback`, `main`; new `wide_search`, `find_paths`, `_where`, `_grep_paths_reader`, `log_denial`), `tests/test_lane_grep_hook_1.py`.

## Scope
Only the ALLOWED FILES were changed. `orchestrator.py`, `queue_daemon.py`, `prefire.py` and `executor/settings/**` were not touched. The daemon was not signalled. No `.env`, token or credential file was read. The live `logs/opx/denials.ndjson` was not written (the tests use tmp_path repos, home and state dir). The AFTER MERGE items are Gemma's and this route did not do them: the Kanban flip of rows 1379 / 1380, the EOS opx5 run, and retiring `fires.py` for cells 1 / 3.
