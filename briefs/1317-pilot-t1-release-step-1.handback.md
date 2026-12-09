# PILOT-T1-RELEASE-STEP-1 (Kanban 1317) — handback

## STATUS: DONE

- **Commit:** `cd34d43` (cd34d4310b5aefbd006924cf4814213c7a24d311) on `orch-orch-1317-pilot-t1-release-step-1`
- **Predecessor:** `git merge-base --is-ancestor eff31c0 HEAD` → 0 (HEAD was `eff31c0`)
- **Files changed (2, +108 −2):** `scripts/pilot_t1.py`, `tests/test_pilot_t1_journey_1.py`. Both are in ALLOWED FILES. RULE #8: only G-1317-1 was applied (the `world()` fixture gains `Communication/avstext1`, plus the `INSTRUCTION` and `SUMMARY_TEXT` constants). The test file diff only adds lines, so no J1–J15 assertion was edited.

## A0 (at HEAD `eff31c0`, before any edit)
1. `git grep -n -F '"op": "click", "text": "Release to patient"' -- scripts/pilot_t1.py` → 1 line:
   `scripts/pilot_t1.py:637:        self.do({"op": "click", "text": "Release to patient", "exact": True, "ms": 5000})`
2. `git grep -n -F 'self.do({"op": "click", "text": "Sign and submit →"' -- scripts/pilot_t1.py` → 1 line:
   `scripts/pilot_t1.py:598:        self.do({"op": "click", "text": "Sign and submit →", "exact": True, "timeout": 15000, "ms": 12000})`
3. `git grep -n -E "test_j1[6-9]" -- tests/test_pilot_t1_journey_1.py` → 0 lines.
4. `git grep -n -F "avs_wait_s" -- scripts/pilot_t1.py` → 0 lines.

These match the dry run (1 → 1 · 2 → 1 · 3 → 0 · 4 → 0).

## G-1
- Patch `~/_eos/s7core77/patches/pilot-t1-release-step-1.patch` sha256 `3949159449d053e275649d003a8629e06580ee595def15324acb30c29d139c93`, which matches the brief.
- RED first: `git apply --include=tests/test_pilot_t1_journey_1.py <patch>` → 0. Ran the test file.
- `git checkout -- tests/test_pilot_t1_journey_1.py`, then `git apply` the whole patch → 0 (2 files, +108 −2). `git apply -R --check` → exit 0. No other edit.

## RED
`pytest -q tests/test_pilot_t1_journey_1.py` (test hunks only, script unpatched) → `4 failed, 15 passed in 30.61s`
(J16 `test_j16_sign_waits_for_the_finalize_summary_and_release_clicks_an_enabled_button`, J17 `test_j17_a_summary_that_never_settles_fails_sign_before_the_press`, J18 `test_j18_a_sign_that_keeps_no_summary_text_fails_sign_not_release`, J19 `test_j19_a_disabled_release_fails_release_with_its_reason`)

## GREEN / PREDICATES
- **P-1:** `pytest -q tests/test_pilot_t1_journey_1.py tests/test_pilot_refresh_1.py` → `39 passed in 0.87s`
- **P-2:** `python3 -m py_compile scripts/pilot_t1.py` → 0
- **P-3:** `node --check scripts/pilot_t1_driver.mjs` → 0 (the driver is unchanged)

## Notes
- The worktree has no `venv/`, so the tests ran with the main checkout's interpreter, `~/spectricom-orchestrator/venv/bin/python`. The commands were otherwise the same.
- The RED run took 30.61 s, against 0.48 s in the dry run. The likely cause: the unpatched script's failing waits hit their timeouts on the fake UI. GREEN took 0.87 s.
- No typecheck was run: the orchestrator is a Python repo with no tsc project.
- Not run, as the brief instructs: `pilot_refresh.py`, `pilot_t1.py run`, the daemon, any full suite. The refresh after merge is Gemma's job (see AFTER MERGE). If sign FAILs with "Finalize's after-visit summary never settled", check the app or the pilot's AI (Groq key / rate window / daily cap) first; T1 is not the cause.
