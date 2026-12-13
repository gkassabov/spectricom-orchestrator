# ORCH-UNIT-GATE-WORKERS-1 (Kanban 1558) — handback

## STATUS: DONE

Commit: `19d5f4f` — the patch applied verbatim (3 files). No G-2 fixes were needed.

## Predecessor
`git merge-base --is-ancestor d257005 HEAD` → rc 0 (ancestor).

## A0 · as built (at HEAD before any edit)
1. `git grep -n -F 'branch_cmd = _unit_confirm_cmd(test_cmd, scope.files)' -- orchestrator.py`
   → `orchestrator.py:5884:        branch_cmd = _unit_confirm_cmd(test_cmd, scope.files)` (one line)
2. `git grep -n -F 'run = _run_unit_suite(_unit_confirm_cmd(test_cmd, reach.unit), repo_path, label)   # the gate's branch leg' -- orchestrator.py`
   → `orchestrator.py:6787:    run = _run_unit_suite(_unit_confirm_cmd(test_cmd, reach.unit), repo_path, label)   # the gate's branch leg` (one line)
3. `git grep -n -E 'unit_gate_max_workers|UNIT_GATE_WORKERS' -- orchestrator.py config/repos.yaml` → no output; `tests/test_unit_gate_workers_1.py` → does not exist.

## G-1
- sha256: `739f18cb6e055a37cc3d107b864bc8964fd0d7f9f67c48976f159c89f067694c  ~/_eos/s7core82/patches/orch-unit-gate-workers-1.patch` (this matches the brief).
- RED (test file applied alone, run alone): `5 failed in 1.40s` (W1–W5).
- GREEN (rest of the patch applied): `5 passed in 0.82s`.

## PREDICATES
- **P-1:** `python3 -m pytest -q tests/test_unit_gate_workers_1.py` → `5 passed in 0.82s` ✔
- **P-2:** `python3 -m pytest -q tests/test_unit_baseline_gate.py tests/test_unit_listing_prefix.py tests/test_unit_related.py tests/test_baseline_reuse_1.py` → `267 passed in 55.78s` ✔ (none edited)
- **P-3:** `python3 -m py_compile orchestrator.py` → rc 0; `python3 -c "import yaml,sys; yaml.safe_load(open('config/repos.yaml'))"` → rc 0 ✔
- **P-4:** `git diff --stat main` → only the ALLOWED files ✔
  ```
   config/repos.yaml                 |  4 +++
   orchestrator.py                   | 44 +++++++++++++++++++++--
   tests/test_unit_gate_workers_1.py | 76 +++++++++++++++++++++++++++++++++++++++
   3 files changed, 122 insertions(+), 2 deletions(-)
  ```

## Shipped
- `config/repos.yaml`: clinical-mp block gains `unit_gate_max_workers: 8` (+ a 3-line comment).
- `orchestrator.py`: new `UNIT_GATE_WORKERS_KEY` / `UNIT_GATE_WORKERS_VAR`, `_unit_gate_workers()` and `_unit_gate_branch_cmd()`. The route gate's related branch leg (`run_unit_gate`) and the preflight mirror (`_preflight_unit`) now build their command through `_unit_gate_branch_cmd`. The full gate and nightly (`_run_unit_suite(test_cmd, wt, …)`), the isolation confirm and the baseline are unchanged.
- `tests/test_unit_gate_workers_1.py`: W1–W5.

## F-lines
None.

## RULE #8
No existing test or assertion was edited. No grant was used.

## Notes
- Not pushed (per the brief).
- No dead code was found or removed.
