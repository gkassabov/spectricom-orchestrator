# ORCH-GATE-DAEMON-OPS-BUNDLE-1 — handback (Kanban 1808, 1809, 1810, 1811)

## STATUS: DONE

Commit: `81f49b0` on `orch-orch-00000gdo1-orch-gate-daemon-ops-bundle-1` (patch applied verbatim; 6 modified, 4 new; no G-2 fixes).

## Predecessor
`git merge-base --is-ancestor 01db0bb HEAD` → rc=0 (HEAD was `01db0bb`).

## A0 (at HEAD before any edit)
1. `git ls-files tests/test_unit_confirm_workers_1.py tests/test_restart_daemon_unit_1.py tests/test_queue_dry_line_1.py tests/test_lane_stranded_line_1.py` → no output.
2. `orchestrator.py:4213:    cmd = _unit_confirm_cmd(test_cmd, new_files)`
3. `config/repos.yaml:109:    unit_gate_max_workers: 8`
4. `scripts/restart_daemon.py:232:    def _start_and_resume(self, old) -> int:`
5. `queue_daemon.py:4274:        ovl_seg = overload_line(ovl_sum)`
6. `scripts/finish_route.py:551:            self.step_enqueue(nums)`

## G-1
- `sha256sum ~/_eos/s7core85/patches/orch-gdo1-gate-daemon-ops-1.patch` → `7db3f832bed981cd619b83c1126abd8b2744de71f28f111602e2e387e159a012` (matches).
- RED (`git apply --include='tests/*'`, the four new test files on main's code): **16 failed, 12 errors in 0.70s** (brief: 16 failed, 12 errors).
- `git apply -R --include='tests/*'` → ok; `git apply <patch>` → ok (6 modified: `orchestrator.py`, `config/repos.yaml`, `scripts/restart_daemon.py`, `queue_daemon.py`, `scripts/opx5.py`, `scripts/finish_route.py`; 4 new tests); `git apply -R --check <patch>` → exit 0.

## PREDICATES
- **P-1:** `python3 -m pytest -q tests/test_unit_confirm_workers_1.py tests/test_restart_daemon_unit_1.py tests/test_queue_dry_line_1.py tests/test_lane_stranded_line_1.py` → **28 passed in 0.65s**.
- **P-2:** none (the patch changes no test file outside P-1).
- **GATE RUNS:** not run by the executor (the route gate runs them unedited).
- **P-3:** `python3 -m py_compile orchestrator.py scripts/restart_daemon.py queue_daemon.py scripts/opx5.py scripts/finish_route.py && python3 -c "import yaml; yaml.safe_load(open('config/repos.yaml'))"` → rc=0.
- **P-4:** `git diff --stat main` → only the ALLOWED files: `config/repos.yaml` (+7), `orchestrator.py`, `queue_daemon.py`, `scripts/finish_route.py`, `scripts/opx5.py`, `scripts/restart_daemon.py`, and the 4 new tests (10 files changed, 1283 insertions(+), 11 deletions(-)).

## G-2 fixes
None.

## Notes
- No existing test edited. `queue_daemon.py` / `restart_daemon.py` were not run as processes; no `systemctl` call; the live `sit-archive/`, `state/`, `queue/` were not touched. The only `~/_eos` read was the patch file G-1 names.
- The daemon hand-over, the start-script change and the first readings are Gemma's AFTER MERGE steps.
