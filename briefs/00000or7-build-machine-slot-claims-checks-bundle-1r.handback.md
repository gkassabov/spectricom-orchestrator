# BUILD-MACHINE-SLOT-CLAIMS-CHECKS-BUNDLE-1R — handback

## STATUS: DONE

**Commit:** `856ea38` (patch applied verbatim; 19 edited, 10 new; same `git patch-id` as the patch file; its tree is `32c9d0c01c9b35e9c61c6836de34ff3700cb0801`, the tree the brief's dry run names). Kanban 2634, 2635, 2636, 2637, 2639, 2640, 2643, 2644, 2646, 2647, 2649 (in part), 2651, 2655.

**One thing to know for the gate:** an older test that this patch does not touch can go red by chance, on main as well: see "The one extra red" below.

## Predecessor
`git merge-base --is-ancestor a48972d HEAD` → rc=0; HEAD and `main` were `a48972d`.

## A0 (at HEAD, before any edit)
1. `git grep -n -F 'def own_holder' -- scripts/heavy_leg.py` → no output (rc=1)
2. `git grep -n -F 'NO-VERDICT-NO-ATTEMPT-1' -- scripts/finish_route.py prefire.py` → no output (rc=1)
3. `git grep -n -F 'slot_turn' -- queue_daemon.py scripts` → no output (rc=1)
4. `git grep -n -F 'after_restart' -- scripts` → no output (rc=1)
5. `git grep -n -F 'def code_state' -- queue_daemon.py` → no output (rc=1)
6. `git grep -n -F 'row_claim' -- scripts` → no output (rc=1)
7. `git grep -n -F 'A0-TRUE-AT-BASE-1' -- prefire.py` → no output (rc=1)
8. `git grep -n -F 'red_reason' -- scripts` → no output (rc=1)
9. `git grep -n -F 'T2_PROMPT_WAYS' -- scripts/t2_prompt_check.py` → no output (rc=1)
10. `git grep -n -F 'cmd_kills' -- scripts/lane_proc.py` → no output (rc=1)
11. `git ls-files` of the ten new files → no output

## G-1
- `sha256sum ~/_eos/s7core98/patches/00000or7-build-machine-slot-claims-checks-bundle-1r.patch` → `a13de2eef4ce078db2e837195ff1395519368070dc0280e9fb142f5fcc838c4e` (matches)
- `git apply --include='tests/*' <patch>` → rc=0
- RED, the P-1 files on the code without the patch → **247 failed, 267 passed, 4 errors in 209.62s (0:03:29)**. The brief names 246 failed, 268 passed, 4 errors: **one failure more**, explained next.
- `git apply --exclude='tests/*' <patch>` → rc=0; `git apply -R --check <patch>` → rc=0

### The one extra red
- `tests/test_off_live_folder_1.py::test_so6_a_start_refuses_a_test_runs_state_and_loads_its_own_copy[by its logs]`, an older test, unedited, red on unpatched code. It is a race inside that test file on main and not an effect of this patch.
- Cause: `test_so5_the_heartbeat_looks_too` stops the heartbeat thread and does not wait for its end. `_save_state` writes `queue-state.json` first and the daemon's own copy second, and asks for the folder of the second only then. When the thread is slow, that second write lands in the next test's folder, marked as a test run's, so `so6` finds "no copy of the daemon's own".
- Shown: the file alone was green 6 of 6 times on unpatched code. With a delay put before the second write of that thread (a probe outside the repo, since removed), `so6` went red with the same message in 2 of 4 runs at 15 ms, and in none of 28 runs at the seven other delays tried (2 to 20 ms).
- Not mended: the brief grants no edit of that file. A mend would be to join the thread in `so5`. Worth a row of its own; if the route gate shows this one test red, this is the likely reason.

## PREDICATES
- **P-1:** the command of the brief, fourteen files → **518 passed in 114.52s (0:01:54)**, one run
- **P-2:** `python3 -m py_compile` on the thirteen files → rc=0
- **P-3:** `git diff --name-only main` with untracked (before the commit and this handback) → the 29 ALLOWED files, plus this route's own brief, which was untracked before the route began and is not in the commit
- **P-4:** `python3 scripts/t2_prompt_check.py <file in /tmp> --source . --ref HEAD --store http://localhost:8103/ --no-store` → rc=1, with two lines that begin `❌ WAYS`: `the prompt names https://localhost:3006/x — http:// only` and `the prompt has a step that sends (press "Send".) and does not say that no confirmation on the screen is a FAIL`. It also prints the two older refusals of a prompt that was not walked (`❌ no walk`, `❌ step press "Send" — not walked`).

## G-2 fixes
None. No F- lines. Existing tests were edited only by the patch, in the eight files RULE #8 grants.

## Not run by the executor
- The older tests the brief names and the full `tests/`: left to the route gate per the test-scope rule.
- No typecheck: this repo has no TypeScript project; P-2 stands in.
- A real daemon start, a real turn between two real routes, a real sign-in, and the measurements in the brief: those figures are the author's.
- No gate, daemon, finisher or real leg was run, per STOP (e). The only `~/_eos` file read was the G-1 patch.

## After the merge (Gemma)
As the brief's AFTER MERGE lists it. In short: one daemon restart by the main session in a quiet window (rows 2639, 2644 and the third part of 2655 are in force only from then on); seats claim rows with `--for lane-<bundle>`; of row 2649 the part with `pgrep` stays open as OR101-1.
