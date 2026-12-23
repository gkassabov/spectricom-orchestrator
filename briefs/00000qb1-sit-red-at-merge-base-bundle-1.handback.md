# ORCH-SIT-RED-AT-MERGE-BASE-BUNDLE-1 — handback

## STATUS: DONE

**Commit:** `7c24fb8` (patch applied verbatim; 2 edited, 1 new; same `git patch-id` as the patch file). Kanban 2388, 2389, 2390.

**One case for George / Gemma before the daemon's next start:** a clock jump on a leg other than the isolation leg does not stop the park, although the brief says a jumped clock stops the queue. See Observations, 1.

## Predecessor
`git merge-base --is-ancestor 4101515 HEAD` → rc=0; HEAD was `4101515`.

## A0 (at HEAD, before any edit)
1. `git ls-files tests/test_sit_red_at_base_1.py` → no output
2. `git grep -n -F '_sit_red_at_base' -- orchestrator.py` → no output
3. `git grep -n -F '_sit_red_judgement' -- queue_daemon.py` → no output

## G-1
- `sha256sum ~/_eos/s7core94/patches/00000qb1-sit-red-at-merge-base-bundle-1.patch` → `51e2dd36f0f03e3b0603aad2e9bb68a24dd66241f8a12762ea24244d8fb9affa` (matches)
- RED (`git apply --include='tests/*'`, the P-1 file on main's code): **8 failed, 1 passed, 4 errors in 1.48s** (brief: 8 failed, 1 passed, 4 errors)
- `git apply -R --include='tests/*' <patch>` → rc=0; `git apply <patch>` → rc=0; `git apply -R --check <patch>` → rc=0

## PREDICATES
- **P-1:** `python3 -m pytest -q tests/test_sit_red_at_base_1.py` → **13 passed in 2.75s**
- **P-2:** `python3 -m py_compile orchestrator.py queue_daemon.py` → rc=0
- **P-3:** `git diff --name-only main` with untracked (before the commit and this handback) → the 3 ALLOWED files, plus this route's own brief, which was untracked before the route began and is not in the commit

## RULE #8
No existing test file was changed.

## G-2 fixes
None. No F- lines.

## Observations (not changed: the patch is locked and G-2 allows a fix only for a P-line that is not green)
1. **A clock jump on another leg does not stop the park.** The brief's "Unchanged" list says a jumped clock stops the queue as before. `_sit_red_judgement` looks for the words "implausible clock", which the verdict carries only when the isolation leg's own clock jumped. For any other leg (a batch) the verdict says "another leg's clock (…) does not void a file confirmed alone".
   - **Probe** (temporary script, removed after; one file confirmed alone and green at the base): violation on the isolation leg → not parked, "measured on a clock that jumped". Violation on `sit-batch-2` → parked as route-caused.
   - **Effect:** nothing merges and the verdict stays FAIL(product). It fits the gate's own rule (ORCH-CLOCKGUARD-1 K2: another leg's clock changes nothing for a file confirmed alone), so it may be intended. The brief's sentence is wider than the code, and no test covers this case.
   - **Recommendation:** keep the behaviour and correct the sentence. If George wants every jump to stop the queue, the daemon should also match "another leg's clock (", with one test.
2. **An unknown merge base is reported with the wrong reason.** When the gate could not resolve the merge base, the clause reads "not measured at merge-base None (none of <file> exists there — new on this route)". The outcome is the safe one (not measured, the queue stops); only the reason is wrong.

## Not run by the executor
- The pinset and the full unit suite: left to the route gate per the test-scope rule.
- No typecheck: this repo has no TypeScript project; P-2 stands in.
- No live test, gate, daemon, finisher or real leg was run, per STOP (e). `_sit_red_at_base` ran only in the P-1 test's temporary repos with a stand-in runner, and once in the probe with no merge base, where it returned before making a worktree. The only `~/_eos` file read was the G-1 patch.
