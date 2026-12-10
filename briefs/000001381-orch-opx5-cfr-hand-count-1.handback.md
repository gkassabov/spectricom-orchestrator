# 000001381 ORCH-OPX5-CFR-HAND-COUNT-1 — handback

## STATUS: DONE

**Commit:** `da04b81` on `orch-orch-000001381-orch-opx5-cfr-hand-count-1` (base `d0fe594`).

One line: RED was 12 failed / 17 passed because 1379's opx5.py had no red episodes, no per-repo split, no H:MM:SS and did not count `blocked` as a case; GREEN is P-1 29 passed, P-2 119 passed, P-3 0, and P-4 matches the hand count (CFR 2/31, median 4:19:00); files are `scripts/opx5.py` and `tests/test_opx5_cells_1_3.py`.

## A0 (at HEAD d0fe594, before any edit)
1. `sha256sum scripts/opx5.py` → `0534a13e75d9c1f4d7e08961dc8215667cd512ccfbb891564f0775953db0f520` (match)
2. `sha256sum tests/test_opx5_cells_1_3.py` → `29d9814fa4b0f060105cef01d21d24114cd368336b9efebe96202fdd59a43fc2` (match)
3. `git grep -n -E 'RED_THERE|NIGHTLY|read_nightlies|_hms' -- scripts/opx5.py` → no output (exit 1)

## G-1
- Patch sha256 `c8e239bcaece401d24ef65a14c85bada5ec5cecef1c635aef9f1edabb116b27a` (match).
- Tests-only apply → exit 0. RED run → `12 failed, 17 passed in 1.59s` (matches the brief).
- Tests-only reverse → 0; full `git apply` → 0 (2 files, +316 −92); `git apply -R --check` → 0. No other edit.
- Note: the fire worktree has no `venv/`, so every pytest ran with `~/spectricom-orchestrator/venv/bin/python -m pytest` from the worktree root. My first RED attempt, with `venv/bin/python`, could not start because that path does not exist here. I reversed the patch and redid the sequence from the start.

## PREDICATES
- **P-1:** `pytest -q tests/test_opx5_cells_1_3.py` → `29 passed in 1.39s`
- **P-2:** `pytest -q tests/test_opx_denials.py tests/test_lane_grep_hook_1.py tests/test_opx_gameday.py tests/test_config_truth.py` → `119 passed in 8.13s`
- **P-3:** `python3 -m py_compile scripts/opx5.py` → 0
- **P-4:** `python3 scripts/opx5.py --session S7-CORE-77 --since 2026-12-08T14:00:00Z --until 2026-12-09T13:36:30Z` →
  - cell 1: `CFR 2/31 (clinical-mp 2/25 · orchestrator 0/6; change failures: 1287r-l-fitness-pick-1 (nightly a170c00 → 1320-sit-l-baseline-pins-1), 1306r-l-dexa-biennial-1 (red on main → 0000001310-main-red-sf23-dexa-pin-1); logs/<repo>/orch-*.log + full-gate-*.log + git log --first-parent (clinical-mp main; orchestrator main))`
  - cell 3: `FAIL→merge median 4:19:00 / max 5:43:12 (n 6 closed; 0 open; FAIL / blocked verdict or red first seen → the merging fire's Finished; logs/<repo>/orch-*.log + full-gate-*.log + git log --first-parent (clinical-mp main; orchestrator main))`
  - Both match the brief's expected prefixes. The max is 5:43:12 against the hand count's 5:43:08 (OPEN ITEM 1).

## Files
- `scripts/opx5.py` (modified)
- `tests/test_opx5_cells_1_3.py` (modified under RULE #8 1381-G1)
