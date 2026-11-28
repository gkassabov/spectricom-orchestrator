# HEAVY-LOCK-PRIORITY-HOLD-1 (Kanban 1018) — handback

## STATUS: DONE

**Commit:** `b8c6ab0` (scripts/heavy_leg.py + tests/test_heavy_lock_priority_hold_1.py), on branch `orch-orch-000001018-heavy-lock-priority-hold-1`; this handback in the commit after it.

## Predecessor
`git merge-base --is-ancestor 0982583 HEAD` → ancestor (exit 0). HEAD at fire = `c3f19a7` (1052 PREFIRE-ASK-NOT-GO-1 merged on top of `0982583`).

## A0 · as built (at HEAD c3f19a7, before any edit) — all match
1. `git grep -n "^EXIT_USAGE, EXIT_REFUSED, EXIT_LOCK = 2, 3, 4" -- scripts/heavy_leg.py` → `scripts/heavy_leg.py:46:EXIT_USAGE, EXIT_REFUSED, EXIT_LOCK = 2, 3, 4`
2. `git grep -n "^def take_lock" -- scripts/heavy_leg.py` → `scripts/heavy_leg.py:180:def take_lock(lock: Path, wait_s: float):`
3. `git grep -n "lock_fd = take_lock(Path(lock), a.lock_wait)" -- scripts/heavy_leg.py` → `scripts/heavy_leg.py:271:        lock_fd = take_lock(Path(lock), a.lock_wait)`
4. `git grep -n '    r.add_argument("--watch-every", type=float, default=WATCH_EVERY_S)' -- scripts/heavy_leg.py` → `scripts/heavy_leg.py:380:    r.add_argument("--watch-every", type=float, default=WATCH_EVERY_S)`

## G-1
- `sha256sum ~/_eos/s7core66/dry/o1018/p1018.patch` → `de9dc5cc2a2827a78b3e8a1ded75ed1e3b7eb4d91bccedeb1845113ff21144d9` (matches).
- `git apply --check` → ok; 2 files changed, 283 insertions(+), 4 deletions(-).
- Applied in two steps from the same patch so the RED could run at base: `git apply --include='tests/test_heavy_lock_priority_hold_1.py' …` (RED), then `git apply --include='scripts/heavy_leg.py' …`. `git apply -R --check` of the whole patch then → ok (the full patch is in place, nothing else).

## RED (base heavy_leg.py, the new test in place)
`python3 -m pytest -q tests/test_heavy_lock_priority_hold_1.py` → exit 1, **12 failed** in 0.61s.

## GREEN (G-1 applied)
`python3 -m pytest -q tests/test_heavy_lock_priority_hold_1.py` → exit 0, **12 passed** in 4.95s.
- `[O1] [('refill', 5), ('refill', 30), ('refill', None), ('normal', None), ('parked', None)]`
- `[O2] ['refill', 'normal']`
- `[O3 queued=False] 4` (refused at --lock-wait, nothing run) · `[O3 queued=True] 0`
- `[N1] 5 heavy_leg: REFUSED — PARKED LEG HELD: the nightly full gate is running (2026-11-28 02:30 nightly); …` · `… 02:30–03:15 ET window (02:45 ET); …` · `… (03:14 ET); …`

Compile: `python3 -m py_compile scripts/heavy_leg.py` → ok.

## P-2 (keep-green)
`python3 -m pytest -q tests/test_lane_heavy_leg_guard_1.py` → 15 passed before the patch (4.34s) and 15 passed after (5.29s).

## P-3
`git diff --name-only 0982583 | grep -v '^tests/'` → `scripts/heavy_leg.py`, **plus** `prefire.py` and `briefs/000001052-prefire-ask-not-go-1.handback.md`. Those two come from the 1052 commits `4eee94c` / `c3f19a7`, which were merged on top of `0982583` before this route fired; they are not part of this change. Measured against the fire's HEAD instead: `git diff --name-only c3f19a7 b8c6ab0 | grep -v '^tests/'` → `scripts/heavy_leg.py` only. The brief's predicate assumed HEAD == `0982583`; it measures the same at the true base.

## STOP checks
(a) RED was red (12 failed) · (b) no change outside the allowed files · (c) no existing assertion changed, no existing test edited · (d) A0 1–4 match · (e) `0982583` is an ancestor and `git apply --check` passed.

## Not run (per brief / CLAUDE.md test scope)
The whole orchestrator suite and the always-run guards: the merge gate runs them.
