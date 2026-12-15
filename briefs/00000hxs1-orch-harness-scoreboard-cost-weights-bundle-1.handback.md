# ORCH-HARNESS-SCOREBOARD-COST-WEIGHTS-BUNDLE-1 — handback

## STATUS: DONE

Commit: `e3811b5` (orchestrator, branch `orch-orch-00000hxs1-orch-harness-scoreboard-cost-weights-bundle-1`, on top of `a14a369`). Kanban 1758, 1759, 1760, 1761, 1762.

## Predecessor
`git merge-base --is-ancestor a14a369 HEAD` → exit 0.

## A0 · as built (HEAD before any edit)
1. `git ls-files scripts/harness_scoreboard.py config/harness-grading.json tests/test_harness_scoreboard_1.py` → no output.
2. `scripts/selection_replay.py:140:def merged_routes(log_dir: Path, scan: int = SCAN_LOGS) -> list:`
3. `canon_assert.py:1423:EXECUTOR_ENV = {"model": "TONI_MODEL", "effort": "TONI_EFFORT"}`
4. `prefire.py:356:def is_test_path(path: str) -> bool:`
5. `orchestrator.py:6436:                 f"{n} file(s) down at setup{which}")`
6. `git ls-files tests/test_f20_suite_phase_1.py` → no output.

## G-1
- sha256: `f3818651a836904936b4bc978af38385bce6cfd79d23bdef5f5e478a4d9cb85e`, which matches the brief.
- RED (`git apply --include='tests/*'`, the two new test files on main's code): `3 failed, 1 passed, 1 error in 0.19s`, the brief's count. A plain `pytest -q` stops at the collection error (`ModuleNotFoundError: harness_scoreboard`, `1 error in 0.29s`). The count above comes from the same two files run with `--continue-on-collection-errors`.
- `git apply -R --include='tests/*'` → 0; `git apply <patch>` → 0 (1 modified, 4 new); `git apply -R --check <patch>` → exit 0.

## PREDICATES
- **P-1:** `python3 -m pytest -q tests/test_harness_scoreboard_1.py tests/test_f20_suite_phase_1.py tests/test_selection_replay_lite_1.py tests/test_sit_rate_limit.py` → `92 passed in 4.38s`.
- **P-2:** `python3 -m pytest -q tests/test_canon_assert.py tests/test_queue_stem_class_1.py` → `52 passed in 6.72s` (unedited).
- **P-3:** `python3 -m py_compile orchestrator.py scripts/harness_scoreboard.py tests/test_harness_scoreboard_1.py tests/test_f20_suite_phase_1.py` → rc=0; `python3 -c "import json; json.load(open('config/harness-grading.json'))"` → rc=0.
- **P-4:** `git diff --stat main` → `config/harness-grading.json | 5 +`, `orchestrator.py | 26 ++-`, `scripts/harness_scoreboard.py | 374 +`, `tests/test_f20_suite_phase_1.py | 65 +`, `tests/test_harness_scoreboard_1.py | 219 +`: 5 files, 686 insertions(+), 3 deletions(-). Only ALLOWED FILES changed.

## Shipped
- HARNESS-SCOREBOARD-CASES-1 / PLAN-1 / SCORE-1: new read-only `scripts/harness_scoreboard.py` with the subcommands `cases`, `plan` and `score`.
- GRADER-COST-WEIGHTS-1: new `config/harness-grading.json` (missed_error 3 : false_alarm 1, empty `critical_errors`); `grading()` refuses unless `missed_error > false_alarm > 0`.
- F20-SUITE-PHASE-1: in `orchestrator.py`, F-20 rule 1 now names a suite hook's assertion (beforeAll/afterAll) instead of "down at setup". Outcome, signal and every other rule are unchanged.

## G-2 fixes
None. Every P-line was green on the verbatim patch.

## Notes
- No existing test edited. Nothing ran `orchestrator.py`, `queue_daemon.py`, an executor or a model. The scoreboard was not run against the live logs (that step is Gemma's, under AFTER MERGE).
- Only the brief's P-lines ran; no full suite (the gate runs it).
