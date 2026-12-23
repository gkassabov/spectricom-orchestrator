# ORCH-TEST-SLOT-LINE-BUNDLE-1 — handback

## STATUS: DONE

**Commit:** `15e82ae` (patch applied verbatim; 3 edited, 1 new; same `git patch-id` as the patch file). Kanban 2397, 2398, 2399, 2400.

**One case for George / Gemma:** the brief says no run starts in a case where it waits today. From reading the code, that does not hold for node lane runs that meet a pre-merge gate: after the gate they start without a fresh look at the load, the STOP marker or the nightly window. See Observations, 1.

## Predecessor
`git merge-base --is-ancestor 537b370 HEAD` → rc=0; HEAD was `537b370`.

## A0 (at HEAD, before any edit)
1. `git ls-files tests/test_slot_line_1.py` → no output
2. `git grep -n -F 'wait_in_line' -- scripts/heavy_leg.py` → no output
3. `git grep -n -F 'PRIORITIES = ("refill", "normal", "parked")' -- scripts/heavy_leg.py` → 1 line:
   `scripts/heavy_leg.py:126:PRIORITIES = ("refill", "normal", "parked")            # rank order: a lower index takes heavy.lock first (rule (o))`

## G-1
- `sha256sum ~/_eos/s7core95/patches/00000sl1-test-slot-line-bundle-1.patch` → `9261d64bf971a6f29529165bdd755bb3c75983fc56450f8d05f3dca2a9d1bee4` (matches)
- RED (`git apply --include='tests/*'`, the P-1 file on main's code): **13 failed, 2 passed in 44.32s** (brief: 13 failed, 2 passed)
- `git apply -R --include='tests/*' <patch>` → rc=0; `git apply <patch>` → rc=0; `git apply -R --check <patch>` → rc=0

## PREDICATES
- **P-1:** `python3 -m pytest -q tests/test_slot_line_1.py` → **15 passed in 18.09s**
- **P-2:** `python3 -m py_compile scripts/heavy_leg.py` → rc=0
- **P-3:** `git diff --name-only main` with untracked (before the commit and this handback) → the 4 ALLOWED files, plus this route's own brief, which was untracked before the route began and is not in the commit

## RULE #8
No existing test file was changed.

## G-2 fixes
None. No F- lines.

## Observations (read from the code, not reproduced; not changed: the patch is locked and G-2 allows a fix only for a P-line that is not green)
1. **After a gate, a node lane run skips three checks it used to repeat.** The loop in `legrun.sh.tmpl` checks the STOP marker, full gate, nightly window and load (12 or less), then breaks.
   - **Before:** a run that met a pre-merge gate stayed in that loop, so all of these were checked again after the gate.
   - **Now:** it leaves the loop, waits in `heavy_leg.py`, and starts when the gate ends and its turn comes. `wait_in_line` reads the gate again, but not the load or the STOP marker; the nightly window is checked in `heavy_leg.py` for parked runs only.
   - **Effect:** such a run can start at a load above 12, after a STOP marker was set, or between 02:25 and 04:30 before the nightly has begun. A nightly full gate that has begun is respected as before, because it counts as a gate.
   - **Who:** runs from `leg-node.sh.tmpl`. Those from `leg-python.sh.tmpl` set `SMALL=1` and already skipped the loop's gate wait. A run that waited long for the lock already had the same gap.
   - **Recommendation:** a follow-up that reads the STOP marker, the load and the nightly window once more just before the start.
2. **The gate wait limit now adds up over several gates.** `gate_phase_wait_s` (7200) used to limit one gate wait, held under the lock. In `wait_in_line` it is the sum of all gate time while in line, so a run that sits through two hours of gates in total ends with exit 7 and loses its place. This matches the locked "two clocks" row, but on a day with many gates it can hit a safety run too.

## Not run by the executor
- The pinset and the full unit suite: left to the route gate per the test-scope rule.
- No typecheck: this repo has no TypeScript project; P-2 stands in.
- No gate, daemon, finisher or real leg was run, per STOP (e). `heavy_leg.py` ran only inside the P-1 tests, on temporary locks, queues and states. The new `line` verb was not run on the real lock. The only `~/_eos` file read was the G-1 patch.
