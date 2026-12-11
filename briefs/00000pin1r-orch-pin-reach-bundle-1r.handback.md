# ORCH-PIN-REACH-BUNDLE-1R — handback (Kanban 1487 + 1488)

## STATUS: DONE

**Commit:** `a70c5b7` on `orch-orch-00000pin1r-orch-pin-reach-bundle-1r` (5 files, +797 −2). Not pushed. Daemon not touched.

## Predecessor
`git merge-base --is-ancestor d57faf1 HEAD` → rc=0.

## A0 (at HEAD, before any edit)
1. `git grep -c -F 'def pin_grep_judge' -- prefire.py` → no output (0)
2. `git grep -c -F 'failures += med_dosage_problems(filepath)' -- prefire.py` → `prefire.py:1`
3. `git grep -n -E 'PREFIRE-PIN-GREP|GATE-RELATED-LINKS|related_helper_links|sit_member_policy_links|pin_grep_roots' -- prefire.py orchestrator.py config/repos.yaml` → no output
4. `git grep -c -F 'chosen |= extra' -- orchestrator.py` → `orchestrator.py:2`
5. `ls tests/test_prefire_pin_grep_1.py tests/test_gate_related_links_1.py` → neither file exists
6. `git grep -c -F 'unit_related_literals: true' -- config/repos.yaml` → `config/repos.yaml:1`

## G-1
- `sha256sum` patch → `fe7db85e30fbacc36704c323c726c9e0e6c3486e4fc657c10fb092667b97dda0` (matches)
- Tests-only apply rc=0. RED (each file alone):
  - `tests/test_prefire_pin_grep_1.py` → `1 failed, 11 errors`
  - `tests/test_gate_related_links_1.py` → `2 failed, 7 errors`
- `git apply -R` (tests only) rc=0 → `git apply <patch>` rc=0 (5 files, +797 −2) → `git apply -R --check <patch>` rc=0
- `grep -c subprocess prefire.py` → 0

## Predicates
- **P-1:** `pytest -q tests/test_prefire_pin_grep_1.py tests/test_gate_related_links_1.py` → `21 passed`
- **P-3:** `pytest -q tests/test_depends_on.py` → `39 passed`
- **P-2:** `py_compile prefire.py orchestrator.py` → rc=0; `config/repos.yaml` `yaml.safe_load` → ok

Note: this worktree has no `venv/`. The P-lines ran with the main checkout's interpreter, `~/spectricom-orchestrator/venv/bin/python -m pytest …`, against this worktree's files.

## Items
- **1487 PREFIRE-PIN-GREP-1** — RED: `prefire._pin_cache` / `pin_grep_judge` were missing (1 failed, 11 errors). GREEN: 12 passed. Files: `prefire.py`, `config/repos.yaml` (`pin_grep_roots`), `tests/test_prefire_pin_grep_1.py`.
- **1488 GATE-RELATED-LINKS-1** — RED: `orchestrator.RELATED_HELPER_LINKS_VAR` was missing (2 failed, 7 errors). GREEN: 9 passed. Files: `orchestrator.py`, `config/repos.yaml` (`related_helper_links`, `sit_member_policy_links`), `tests/test_gate_related_links_1.py`.

## G-2 fixes
None: P-1 was green with the patch applied verbatim.

## RULE #8
No existing test or assertion was edited. The parked cut's red pin (`tests/test_depends_on.py::TestP5OnePredicate::test_no_second_git_reader`) now passes because of the code fix: P-3 → 39 passed.
