# PILOT-T1-TWIN-LANE-1 (Kanban 1315) — handback

## STATUS: DONE

- **Commit:** `3575ba8` (3575ba8887cef76908e6bf33eb2fe3b617867fe3) on `orch-orch-1318-pilot-t1-twin-lane-1`
- **Predecessor:** `git merge-base --is-ancestor a8e543f HEAD` → 0 (HEAD was `a8e543f`)
- **Files changed (2, +136 −8):** `scripts/pilot_t1.py` and `tests/test_pilot_t1_journey_1.py`, both in ALLOWED FILES. The test file diff only adds lines: `BusyHost`, the `cli_calls` / `lanes_of` helpers and J20–J23. No fixture, existing test or assertion was edited, so RULE #8 was not needed.

## A0 (at HEAD `a8e543f`, before any edit)
1. `git grep -n -F '"--lane", self.cfg["lane"]' -- scripts/pilot_t1.py` → 1 line:
   `scripts/pilot_t1.py:330:                  "--owner", self.cfg["owner"], "--lane", self.cfg["lane"], "--run-tag", self.cfg["run_tag"],`
2. `git grep -n -E "test_j2[0-3]" -- tests/test_pilot_t1_journey_1.py` → 0 lines.
3. `git grep -n -F "LANE_BUSY_RE" -- scripts/pilot_t1.py` → 0 lines.
4. `git grep -n -F '"max_lane"' -- scripts/pilot_t1.py` → 0 lines.

These match the dry run (1 → 1 · 2 → 0 · 3 → 0 · 4 → 0).

## G-1
- RED first: `git apply --include=tests/test_pilot_t1_journey_1.py <patch>` → 0. Ran P-1.
- Patch `~/_eos/s7core77/patches/pilot-t1-twin-lane-1.patch` sha256 `4b150ab5b8bac6b5bed9854033c2abae513b15ee4ebf0a6ab2afae4bbcc86c86`, which matches the brief.
- `git checkout -- tests/test_pilot_t1_journey_1.py`, then `git apply` the whole patch → 0 (2 files, +136 −8). `git apply -R --check` → exit 0. No other edit.

## RED
P-1's four files (test hunks only, script unpatched) → `3 failed, 63 passed in 3.14s`
(J20 `test_j20_a_live_run_on_lane_1_moves_the_twin_to_lane_2`, J21 `test_j21_a_plan_refusal_on_a_lane_moves_on_too`, J22 `test_j22_every_lane_taken_fails_twin_naming_the_live_runs_and_the_reset`). J23 passed, as expected for a guard.

## GREEN / PREDICATES
- **P-1:** `pytest -q tests/test_pilot_t1_journey_1.py tests/test_pilot_refresh_1.py tests/test_pilot_refresh_qstat_1.py tests/test_pilot_refresh_schedule_1.py` → `66 passed in 2.78s`
- **P-2:** `python3 -m py_compile scripts/pilot_t1.py` → 0
- **P-3:** `node --check scripts/pilot_t1_driver.mjs` → 0 (the driver is unchanged)

## Notes
- The worktree has no `venv/`, so P-1 ran with the main checkout's interpreter, `~/spectricom-orchestrator/venv/bin/python`. The commands were otherwise the same.
- No typecheck was run: the orchestrator is a Python repo with no tsc project.
- Not run, as the brief instructs: `pilot_refresh.py`, `pilot_t1.py run`, any l-enrol CLI subcommand, the daemon, any full suite. Nothing was reset or deleted. The refresh after merge is Gemma's job (see AFTER MERGE).
