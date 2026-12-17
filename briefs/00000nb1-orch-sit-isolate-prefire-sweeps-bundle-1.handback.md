# ORCH-SIT-ISOLATE-PREFIRE-SWEEPS-BUNDLE-1 — handback (Kanban 1846, 1847, 1848)

## STATUS: DONE

Commit: `39f01df` on `orch-orch-00000nb1-orch-sit-isolate-prefire-sweeps-bundle-1` (patch applied verbatim; 3 modified, 3 new; no G-2 fixes).

## Predecessor
`git merge-base --is-ancestor 898dbe0 HEAD` → rc=0 (HEAD was `898dbe0`).

## A0 (at HEAD before any edit)
1. `git ls-files tests/test_nightly_sit_isolate_member_bff_1.py tests/test_prefire_member_policy_sit_sweep_1.py tests/test_prefire_ui_flow_t1_driver_1.py` → no output.
2. `orchestrator.py:291:SIT_BATCH_TIMEOUT_KEY = "sit_batch_timeout_s"`
3. `orchestrator.py:2638:        return [self.files[i:i + n] for i in range(0, len(self.files), n)]`
4. `prefire.py:4827:        failures += dry_required_when_problems(filepath)                # DRYWHEN [PREFIRE-AGENT-GATE-RUN-1] at enqueue only`
5. `config/repos.yaml:165:    sit_isolation_timeout_s: 1200`
6. `git grep -n -F 'member_policy_sweep' -- prefire.py config/repos.yaml` → no output.

## G-1
- `sha256sum ~/_eos/s7core86/patches/orch-nb1-sit-isolate-prefire-sweeps-bundle-1.patch` → `89e4017787d5c03b0631b148f087eead3ed8901600444efd2f1c9a72c55d8b6d` (matches).
- RED (`git apply --include='tests/*' <patch>`, the three new test files on main's code): **15 failed, 3 passed, 11 errors in 0.97s** (brief: 15 failed, 3 passed, 11 errors).
- `git apply -R --include='tests/*' <patch>` → ok; `git apply <patch>` → ok (3 modified: `config/repos.yaml`, `orchestrator.py`, `prefire.py`; 3 new: the three test files); `git apply -R --check <patch>` → exit 0.

## PREDICATES
- **P-1:** `python3 -m pytest -q tests/test_nightly_sit_isolate_member_bff_1.py tests/test_prefire_member_policy_sit_sweep_1.py tests/test_prefire_ui_flow_t1_driver_1.py` → **29 passed in 0.92s**.
- **P-2:** none (the brief names none; no other test file changed).
- **GATE RUNS:** not run by the executor (the route gate runs the pinset unedited).
- **P-3:** `python3 -m py_compile orchestrator.py prefire.py` → rc=0; `python3 -c "import yaml; yaml.safe_load(open('config/repos.yaml'))"` → rc=0.
- **P-4:** `git diff --stat main` → only the ALLOWED files (6 files changed, 939 insertions(+), 1 deletion(-)): `config/repos.yaml`, `orchestrator.py`, `prefire.py`, `tests/test_nightly_sit_isolate_member_bff_1.py`, `tests/test_prefire_member_policy_sit_sweep_1.py`, `tests/test_prefire_ui_flow_t1_driver_1.py`.

## G-2 fixes
None.

## Notes
- No existing test was edited. `prefire.py --enqueue`, `queue_daemon.py`, `orchestrator.py full-gate`, `pilot_refresh.py` and `pilot_t1.py run` were not run. No clinical-mp checkout, pilot or Medplum was touched, and no `.env` was read. The only `~/_eos` read was the patch file that G-1 names.
- The repo has no typecheck step (Python), so none was run. P-3's `py_compile` is the compile check.
