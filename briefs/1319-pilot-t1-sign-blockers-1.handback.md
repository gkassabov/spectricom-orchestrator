# PILOT-T1-SIGN-BLOCKERS-1 (Kanban 1316) — handback

## STATUS: DONE

- **Commit:** `566e1c8` on `orch-orch-1319-pilot-t1-sign-blockers-1`
- **Predecessor:** `git merge-base --is-ancestor 62053bf HEAD` → 0 (HEAD was `62053bf`)
- **Files changed (3, +235 −0):** `scripts/pilot_t1.py`, `scripts/pilot_t1_driver.mjs` and `tests/test_pilot_t1_journey_1.py`, all in ALLOWED FILES. The test file diff only adds lines: `BarUi(FakeUi)`, the `idx` helper and J24–J28. No fixture, existing test or assertion was edited, so RULE #8 was not needed.

## A0 (at HEAD `62053bf`, before any edit)
1. `git grep -n -F 'self.do({"op": "click", "text": "Sign and submit →", "exact": True, "timeout": 15000, "ms": 12000})' -- scripts/pilot_t1.py` → 1 line:
   `scripts/pilot_t1.py:660:        self.do({"op": "click", "text": "Sign and submit →", "exact": True, "timeout": 15000, "ms": 12000})`
2. `git grep -n -E "test_j2[4-8]" -- tests/test_pilot_t1_journey_1.py` → 0 lines.
3. `git grep -n -F "SIGN_READY_SEL" -- scripts/pilot_t1.py` → 0 lines.
4. `git grep -n -F "'signstate'" -- scripts/pilot_t1_driver.mjs` → 0 lines.
5. `git grep -n -F '"sign_ready_s"' -- scripts/pilot_t1.py` → 0 lines.

These match the dry run (1 → 1 · 2 → 0 · 3 → 0 · 4 → 0 · 5 → 0).

## G-1
- RED first: `git apply --include=tests/test_pilot_t1_journey_1.py <patch>` → 0. Ran P-1.
- Patch `~/_eos/s7core77/patches/pilot-t1-sign-blockers-1.patch` sha256 `b84cbe500b7890d766eff2619a640b162bc904e0de49c9c444feb53958f7fd65`, which matches the brief.
- `git checkout -- tests/test_pilot_t1_journey_1.py`, then `git apply` the whole patch → 0 (3 files, +235 −0). `git apply -R --check` → exit 0. No other edit.

## RED
P-1's four files (test hunks only, scripts unpatched) → `5 failed, 66 passed in 28.93s`
(J24 `test_j24_the_note_check_acknowledgement_is_ticked_by_testid_before_sign`, J25 `test_j25_a_box_that_comes_late_is_ticked_on_the_second_look`, J26 `test_j26_a_safety_hold_fails_sign_named_never_cleared`, J27 `test_j27_a_hold_t1_does_not_answer_fails_with_the_bar_held_reason_and_lines`, J28 `test_j28_ai_text_a_reload_could_not_mark_is_reviewed_by_testid`).

## GREEN / PREDICATES
- **P-1:** `pytest -q tests/test_pilot_t1_journey_1.py tests/test_pilot_refresh_1.py tests/test_pilot_refresh_qstat_1.py tests/test_pilot_refresh_schedule_1.py` → `71 passed in 2.38s`
- **P-2:** `python3 -m py_compile scripts/pilot_t1.py` → 0
- **P-3:** `node --check scripts/pilot_t1_driver.mjs` → 0

## Notes
- The worktree has no `venv/`, so P-1 ran with the main checkout's interpreter, `~/spectricom-orchestrator/venv/bin/python`. The commands were otherwise the same.
- No typecheck was run: the orchestrator is a Python repo with no tsc project.
- Before applying, I checked that the driver's existing `check` and `click` ops accept `sel` (`page.locator(c.sel)`), which `answer_holds()` needs.
- Not run, as the brief instructs: `pilot_refresh.py`, `pilot_t1.py run`, any l-enrol CLI subcommand, the daemon, any full suite. Nothing was reset or deleted. The refresh after merge is Gemma's job (see AFTER MERGE).
