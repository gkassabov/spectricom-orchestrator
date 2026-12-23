# ORCH-LEAN-PREQUEUE-BUNDLE-1 — handback

## STATUS: DONE

**Commit:** `c7bb0d2` (patch applied verbatim; 5 edited, 3 new; same `git patch-id` as the patch file). Kanban 2309, 2310, 2311, 2312.

## Predecessor
`git merge-base --is-ancestor 89ca9af HEAD` → rc=0; HEAD was `89ca9af`.

## A0 (at HEAD, before any edit)
1. `git ls-files scripts/pre_queue.py tests/test_short_path_1.py tests/test_gate_named_tests_1.py` → no output
2. `git grep -n -F '_gate_named_tests' -- orchestrator.py` → no output
3. `git grep -c -F 'pre_queue' -- scripts/finish_route.py scripts/lane_bootstrap.py` → no output

## G-1
- `sha256sum ~/_eos/s7core94/patches/00000sp1-lean-prequeue-bundle-1.patch` → `6401015713de3c09e9fefd63d6a9dcb14714eefaa5c8019eee16e85926cbae33` (matches)
- RED (`git apply --include='tests/*'`, the two P-1 files on main's code): **1 error in 0.44s** — `tests/test_short_path_1.py`, `ModuleNotFoundError: No module named 'pre_queue'` (brief: 1 error). The collection error stopped the run, so `tests/test_gate_named_tests_1.py` ran no test on main's code.
- `git apply -R --include='tests/*'` → rc=0; `git apply <patch>` → rc=0; `git apply -R --check <patch>` → rc=0

## PREDICATES
- **P-1:** `python3 -m pytest -q tests/test_short_path_1.py tests/test_gate_named_tests_1.py` → **59 passed in 1.88s**
- **P-2:** `python3 -m py_compile orchestrator.py queue_daemon.py scripts/finish_route.py scripts/lane_bootstrap.py scripts/pre_queue.py` → rc=0
- **P-3:** `git diff --name-only main` with untracked (before the commit and this handback) → the 8 ALLOWED files, plus this route's own brief, which was untracked before the route began and is not in the commit

## RULE #8
No existing test file was changed.

## G-2 fixes
None. No F- lines.

## Observation (not changed: the patch is locked and the predicates are green)
**Row 2311 reads the brief only when the brief is in the branch's own diff.** `_gate_named_tests` looks for briefs among the changed paths; with none there it adds nothing and prints no warning. The orchestrator's `git add -A` before the gate should put the brief on the branch. But `git log` finds no committed `briefs/00000*-bundle-1.md` in this repo, only the handbacks, and I did not find out why. In this repo the brief's GATE PRE-LIST says the gate runs the full unit suite, so nothing is lost here. For clinical-mp the brief's DRY RUN says a route branch carries its brief; I did not check that (its checkout is out of bounds). On the first short-path route, look for `+ N named by the brief for the gate` in the gate's selection line; if it is missing, the named tests were not added.

## Not run by the executor
- The pinset and the full unit suite: left to the route gate per the test-scope rule.
- No typecheck: this repo has no TypeScript project; P-2 stands in.
- The finisher, the daemon, the gate and real legs were not run, per STOP (e). The brief's "6 short, 21 full" count and its clock measurements were not re-measured here.
- The only `~/_eos` file read was the G-1 patch the brief names.
