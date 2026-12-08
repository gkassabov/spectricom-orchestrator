# HANDBACK — GATE-PHASE-MACHINE-CLEAR-1 (Kanban 1289, re-fire r)

## STATUS: DONE

**Commit:** `d60bf9c` — GATE-PHASE-MACHINE-CLEAR-1 (1289r). Base `539987e` is an ancestor of HEAD (`git merge-base --is-ancestor 539987e HEAD` → 0).

## What changed
- `scripts/heavy_leg.py`: a lane leg (no `--gate-call`) whose start finds the daemon in a gate phase (a route's pre-merge gate or a full gate) is held. With `heavy_leg.gate_phase: wait` (the default), a lane leg waits for the gate to finish: it polls every `--gate-poll` s (default 15) for at most `gate_phase_wait_s` (default 7200), then refuses with exit 7 and runs nothing. With `refuse`, it exits 7 at once. A `--gate-call` leg, the executor phase and idle are not held. Unusable config values fall back to wait / 7200. The docstring's Exit list names 7.
- `orchestrator.py`: `run_build_gate` reads its budget once. A daemon `threading.Timer` at `BUILD_GATE_WARN_FRACTION` (0.8) of the budget logs the `⚠️  BUILD GATE at 80% …` line, and the `⚠️  BUILD GATE took … (over 80%; L-718)` line is logged after the build when it took longer. The Timer is cancelled in `finally`. orchestrator.py does not mention `heavy_leg`.
- `config/repos.yaml`: clinical-mp `build_timeout_s: 1800` (was 1200); `heavy_leg.gate_phase: wait`, `gate_phase_wait_s: 7200`.
- RULE #8: G-GPC-1 (`tests/test_build_gate_budget.py` BT-4 1200 → 1800), G-GPC-2 (`tests/test_lane_heavy_leg_guard_1.py` G-1 passes `--gate-call route-gate`). No other existing assertion changed.
- New: `tests/test_gate_phase_machine_clear_1.py` (9 cases).
- G-1: `sha256sum ~/_eos/s7core76/orch/gpc/pGPC.patch` → `550489aab19888248f1e1d88838ff1b88452e24c3f8041a86e037438ec376e51` (matches). Applied verbatim (`--include` test → RED → `--exclude` test). `git apply -R --check` → exit 0. 6 files changed, matching the dry run's numstat.

## A0 (at HEAD, before any edit)
1. `scripts/heavy_leg.py:105:def daemon_phase(queue_state: Path) -> tuple[str, str]:`
2. `scripts/heavy_leg.py:508:        phase, detail = daemon_phase(Path(a.queue_state))`
3. `orchestrator.py:2360:            cwd=str(repo_path), timeout=_unit_repo_timeout(BUILD_GATE_TIMEOUT_KEY, BUILD_GATE_TIMEOUT)`
4. `config/repos.yaml:116:    build_timeout_s: 1200`
5. `config/repos.yaml:44:  gate_workers: 4`
6. `git grep -n 'gate_phase\|BUILD_GATE_WARN_FRACTION\|EXIT_GATE_PHASE' -- '*.py' '*.yaml'` → 0 lines

All six match the dry run.

## RED / GREEN
- RED (base code with the new test in place): `python3 -m pytest -q -p no:cacheprovider tests/test_gate_phase_machine_clear_1.py` → exit 1, **8 failed, 1 passed** (B-2 passed at base, as the brief predicts).
- GREEN (the whole patch): the same command → exit 0, **9 passed** in 4.73s.
- Compile: `python3 -m py_compile orchestrator.py scripts/heavy_leg.py tests/test_gate_phase_machine_clear_1.py` → 0.

## P-2 (test scope: the files this route changed)
`python3 -m pytest -q -p no:cacheprovider tests/test_gate_phase_machine_clear_1.py tests/test_build_gate_budget.py tests/test_lane_heavy_leg_guard_1.py` → exit 0, **29 passed** in 9.83s.
The fire instructions say to run only the test files a route adds or changes. Under that rule I did not run the other nine keep-green files from AFFECTED SURFACE; the pre-merge gate runs the full orchestrator suite. The dry run had all twelve files at 242 passed.

## P-3
`git diff --name-only 539987e | grep -v '^tests/'` →
```
config/repos.yaml
orchestrator.py
scripts/heavy_leg.py
```

## P-4 (read-only)
- In the worktree (no queue-state.json there): `python3 scripts/heavy_leg.py gate` → `unknown: …/queue-state.json unreadable (FileNotFoundError)`, exit 1.
- Against the live daemon state, read-only: `python3 scripts/heavy_leg.py gate --queue-state ~/spectricom-orchestrator/queue-state.json` → `executor: 00000001289r-gate-phase-machine-clear-1.md live, executor phase (its gate may start during the leg)`, exit 1. This is the expected result while this route is the executor.

## STOP checks
(a) RED was red at the base · (b) nothing changed outside the allowed files · (c) no assertion changed outside G-GPC-1 / G-GPC-2 · (d) A0 1–6 matched · (e) 539987e is an ancestor and the patch applied. No STOP.
