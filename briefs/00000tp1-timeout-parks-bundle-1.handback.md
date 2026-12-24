# ORCH-TIMEOUT-PARKS-BUNDLE-1 — handback

## STATUS: DONE

**Commit:** `55d9b63` (patch applied verbatim; 5 edited, 2 new; same `git patch-id` as the patch file). Kanban 2497.

## Predecessor
`git merge-base --is-ancestor 6d073b9 HEAD` → rc=0; HEAD was `6d073b9`.

## A0 (at HEAD, before any edit)
1. `git ls-files tests/live_guard.py tests/test_off_live_folder_1.py` →
   ```
   tests/live_guard.py
   tests/test_off_live_folder_1.py
   ```
2. `git grep -n -F -e 'TIMEOUT_PARK' -e 'merge_state' -- queue_daemon.py orchestrator.py prefire.py owner_alert.py qstat.sh` → no output (rc=1)
3. `git ls-files tests/test_timeout_parks_1.py tests/fixtures/route_timeout_lc1_20261223.txt` → no output

## G-1
- `sha256sum ~/_eos/s7core96/patches/00000tp1-timeout-parks-bundle-1.patch` → `c5023ba2991d840a8e4a2ee55308ce4e928175600baf02837306cf7f5f8eee55` (matches)
- `git apply --include='tests/*' <patch>` → rc=0, with git's warning about one line with trailing whitespace (in the route log fixture; kept as it is)
- RED: `python3 -m pytest -q tests/test_timeout_parks_1.py` → **80 failed, 17 passed in 84.56s** (the counts the brief names)
- `git apply --exclude='tests/*' <patch>` → rc=0, 5 files edited; `git apply -R --check <patch>` → rc=0

## PREDICATES
- **P-1:** `python3 -m pytest -q tests/test_timeout_parks_1.py` → **97 passed in 91.07s**
- **P-2:** `python3 -m py_compile queue_daemon.py orchestrator.py prefire.py owner_alert.py` → rc=0; `bash -n qstat.sh` → rc=0
- **P-3:** `git diff --name-only main` with untracked (before the commit and this handback) → the 7 ALLOWED files, plus this route's own brief, which was untracked before the route began and is not in the commit

## G-2 fixes
None. No F- lines. No existing test was edited.

## Not run by the executor
- The pinset and the full unit suite: left to the route gate per the test-scope rule.
- No typecheck: this repo has no TypeScript project; P-2 stands in.
- A real timeout and a real desktop toast: not exercised, as in the author's dry run.
- No gate, daemon, finisher or real leg was run, per STOP (e). The only `~/_eos` file read was the G-1 patch.

## After the merge (Gemma)
One daemon restart by `scripts/restart_daemon.py`; until then the daemon keeps the old rule. The parts in `orchestrator.py`, `prefire.py` and `qstat.sh` take effect at the merge.
