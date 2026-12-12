# ORCH-MACHINE-CLEAR-BUNDLE-2R — handback (Kanban 1501 + 1502 + 1503; re-cut of parked 00000mc2)

## STATUS: DONE

**Commit:** `ae95123` on `orch-orch-00000mc2r-orch-machine-clear-bundle-2r` (8 files, +1311 −4). Not pushed. Daemon, systemd units, ollama and `~/.config/systemd` not touched; the drop-in is shipped, not installed.

## Predecessor
`git merge-base --is-ancestor 9c40c50 HEAD` → rc=0.

## A0 (at HEAD, before any edit)
0. `git grep -n -F 'assert hits == [], hits' -- tests/test_heavy_leg_u1_refuse_related_1.py` → `tests/test_heavy_leg_u1_refuse_related_1.py:144`
1. `ls scripts/gate_hold.py scripts/lane_proc.py systemd/minig-gate-hold.conf tests/test_local_model_gate_hold_1.py tests/test_lane_grep_reaper_1.py tests/test_no_pattern_kill_hook_1.py` → none exist (6 × "No such file or directory")
2. `git grep -n -F 'EXIT_GATE_PHASE = 7' -- scripts/heavy_leg.py` → `scripts/heavy_leg.py:578`
3. `git grep -n -E 'EXIT_PATTERN_KILL|LOCAL-MODEL-GATE-HOLD|LANE-GREP-REAPER|NO-PATTERN-KILL-HOOK|local_model_hold' -- scripts executor config prefire.py orchestrator.py` → no output (rc=1)
4. `git grep -n -F 'def pattern_kill(cmds: list):' -- executor/hooks/long_wait.py` → `executor/hooks/long_wait.py:252`
5. `git grep -n -F 'def daemon_phase(queue_state: Path)' -- scripts/heavy_leg.py` → `scripts/heavy_leg.py:131`
6. `git grep -n -F 'why = wide_grep_refusal(cmd, Path.cwd()' -- scripts/heavy_leg.py` → `scripts/heavy_leg.py:700`

## G-1
- `sha256sum ~/_eos/s7core81/patches/orch-machine-clear-bundle-2r.patch` → `4ac64cb7b00a2d2a824f26a21fdc888fddaa88a01252906a55b47588d4d4070a` (matches)
- Tests-only apply (three `--include`) rc=0. RED (each file alone):
  - `tests/test_local_model_gate_hold_1.py` → `13 failed`
  - `tests/test_lane_grep_reaper_1.py` → `11 failed`
  - `tests/test_no_pattern_kill_hook_1.py` → `19 failed`
- `git apply -R` (same three `--include`) rc=0 → `git apply <patch>` rc=0 (8 files, +1311 −4) → `git apply -R --check <patch>` rc=0
- G-3 read before the RED run: every process a test signals is one it started with `start_new_session=True` (teardown checks start_ticks and refuses the test's own group); the e2e pattern-kill legs assert `EXIT_PATTERN_KILL == 9` before running heavy_leg, so RED ran no kill leg.

## Predicates
- **P-1:** `pytest -q tests/test_local_model_gate_hold_1.py tests/test_lane_grep_reaper_1.py tests/test_no_pattern_kill_hook_1.py` → `43 passed`
- **P-2:** `py_compile scripts/heavy_leg.py scripts/gate_hold.py scripts/lane_proc.py tests/test_heavy_leg_u1_refuse_related_1.py` → rc=0
- **P-4 (the parked red, the changed file):** `pytest -q tests/test_heavy_leg_u1_refuse_related_1.py` → `12 passed`
- **P-4 (the other three `tests/test_heavy_leg*.py`) and P-3 (the 14 RULE #8 files):** not run here. The fire's instruction limits the executor to the test files it added or changed, by path (ORCH-LEAN-GATE-1, D-S7CORE54-77); the route gate runs the full unit suite, which covers both sets. Those files are unedited, and the brief's dry run had them green with this same patch (`107 passed` incl. 64 heavy_leg*; 494 at base).
- No typecheck: the orchestrator is Python with no tsc project; P-2 is the compile check.

Note: this worktree has no `venv/`. The P-lines ran with the main checkout's interpreter, `~/spectricom-orchestrator/venv/bin/python -m pytest …`, against this worktree's files.

## Items
- **1501 MINIG-GATE-HOLD-1** — RED: `scripts/gate_hold.py` and `systemd/minig-gate-hold.conf` were missing (13 failed). GREEN: 13 passed. Files: `scripts/gate_hold.py`, `systemd/minig-gate-hold.conf`, `tests/test_local_model_gate_hold_1.py`.
- **1502 LANE-PROC-REAPER-1** — RED: `scripts/lane_proc.py` was missing (11 failed). GREEN: 11 passed. Files: `scripts/lane_proc.py`, `tests/test_lane_grep_reaper_1.py`.
- **1503 LEG-PATTERN-KILL-DENY-1** — RED: `heavy_leg.pattern_kill_refusal` / `EXIT_PATTERN_KILL` were missing (19 failed). GREEN: 19 passed. Files: `scripts/heavy_leg.py`, `tests/test_no_pattern_kill_hook_1.py`.

## G-2 fixes
None: every P-line run was green with the patch applied verbatim.

## RULE #8
MC2R-G1 only: `tests/test_heavy_leg_u1_refuse_related_1.py::test_o1_no_orchestrator_path_runs_through_heavy_leg` re-pinned as the patch carries it (`hits == sorted(library_users)` for `scripts/gate_hold.py` / `scripts/lane_proc.py`, plus the two added assertions and the docstring reason) → the file is `12 passed`. No other existing test or assertion was edited.
