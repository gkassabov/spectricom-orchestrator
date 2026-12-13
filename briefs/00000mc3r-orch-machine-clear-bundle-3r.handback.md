# MACHINE-CLEAR-3R handback (Kanban 1598, 1599; re-fire of 00000mc3)

## STATUS: DONE

Commit: `3aa76e1` on branch `orch-orch-00000mc3r-orch-machine-clear-bundle-3r` (parent `df2a27b` = `main`). Not pushed.

## Predecessor
`git merge-base --is-ancestor df2a27b HEAD` → exit 0 (ancestor).

## A0 (at HEAD `df2a27b`, before any edit)
1. `git grep -n -E 'HEAVY_LEG_ORPHAN|LegOrphaned|EXIT_ORPHAN' -- scripts/heavy_leg.py` → no output.
2. `git grep -n -F 'lock_fd = take_lock_ranked(Path(lock), a.lock_wait, me, Path(a.queue_dir), a.poll)' -- scripts/heavy_leg.py` → one line:
   `scripts/heavy_leg.py:797:        lock_fd = take_lock_ranked(Path(lock), a.lock_wait, me, Path(a.queue_dir), a.poll)`
3. `ls systemd/` → `minig-gate-hold.conf`, `spectricom-queue-daemon.service` only; `tests/test_minig_gate_pause_1.py` and `tests/test_heavy_leg_orphan_wait_1.py` do not exist.

## Patch
`sha256sum ~/_eos/s7core83/laneB/patches/orch-machine-clear-3.patch` →
`36236ed02ecdd01d29ff3c741c53c8c29f36a4526a4f19ceb66609a46a5d0a37` (matches). `git apply --check` → OK.

## RED (two new test files applied alone, run alone)
`python3 -m pytest -q tests/test_minig_gate_pause_1.py tests/test_heavy_leg_orphan_wait_1.py` → `12 failed, 2 passed in 50.99s` (the two passing are O3 / O4, the kept old-wait controls).

## GREEN: P-lines
- **P-1:** `python3 -m pytest -q tests/test_minig_gate_pause_1.py tests/test_heavy_leg_orphan_wait_1.py` → `14 passed in 13.52s`.
- **P-2:** `python3 -m pytest -q tests/test_local_model_gate_hold_1.py tests/test_heavy_leg_u1_refuse_related_1.py tests/test_heavy_lock_priority_hold_1.py` → `37 passed in 12.98s`, none edited.
- **P-3:** `python3 -m py_compile scripts/heavy_leg.py` → exit 0; `bash -n systemd/minig-gate-pause.sh` → exit 0.
- **P-4:** `git diff --stat main` → only the six ALLOWED files: `scripts/heavy_leg.py` (53: +45 −8), `systemd/minig-gate-pause.service` (+9), `systemd/minig-gate-pause.sh` (+83), `systemd/minig-gate-pause.timer` (+20), `tests/test_heavy_leg_orphan_wait_1.py` (+130), `tests/test_minig_gate_pause_1.py` (+164). The total is 451 insertions and 8 deletions. This handback is the only other file.

## G-2 fixes
None. The patch applied verbatim and every P-line was green on the first run.

## What shipped
- **1598 MINIG-GATE-PAUSE-1:** `systemd/minig-gate-pause.sh` plus `.service` and `.timer`. These are shipped but NOT installed: nothing was installed, enabled, started or signalled. The tests use a fake `SYSTEMCTL`, and the script falls back to the real `systemctl` only when that variable is unset. Installing the timer is George's step after merge. The install and undo lines are in the timer header.
- **1599 HEAVY-LEG-ORPHAN-WAIT-1:** if the shell that started `heavy_leg.py run` exits during the heavy.lock wait, the run now refuses with exit 10 and runs nothing. `HEAVY_LEG_ORPHAN=off` keeps the old wait.

## Not run here
No typecheck: this is a Python repo with no `tsconfig.json`. The full unit suite was not run, per the brief's targeted test scope; the route gate runs it.
