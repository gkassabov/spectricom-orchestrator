# LEGS-KEPT-TESTS-ONCE-AND-A-HELD-APPROVAL-LINE-BUNDLE-1 — handback

## STATUS: DONE

**Commit:** `38ccceb` (patch applied verbatim; 6 files, 3 of them new; same `git patch-id` as the patch file). Kanban 2786, 2851, 2852, 2854, 2855.

## Predecessor
`git merge-base --is-ancestor 8abfc05 HEAD` → rc=0; HEAD was `8abfc05`.

## A0 (at HEAD, before any edit)
1. `git grep -n -F -e 'SAME-TREE-1' -e 'LIST-GUARDS-ONCE-1' -e 'MERGED-TESTS-ONCE-1' -e 'PREDECESSOR-RETIRED-1' -- '*.py' scripts tests` → no output (rc=1)
2. `git grep -c -F 'def read_legs(self) -> dict:' -- scripts/finish_route.py` → `scripts/finish_route.py:1`
3. `git grep -n -F 'GO-LINE-HOLD' -- '*.py' scripts tests` → no output (rc=1)
4. `git grep -c -F 'def check_george_go(filepath: Path, paths: Optional[list[str]]) -> OpexVerdict:' -- prefire.py` → `prefire.py:1`

## G-1
- `sha256sum ~/_eos/s7core98/patches/00000nm2-legs-kept-tests-once-and-an-approval-line-that-says-hold-bundle-1r2.patch` → `4b72178c106bb7cef693c75192c15c35a3dfea13c949cc0fa1bf28d599f3d037` (matches)
- `git apply --include='tests/*' <patch>` → rc=0
- RED, the P-1 files on the code without the patch → **176 failed, 37 passed in 15.70s** (the brief's counts)
- `git apply --exclude='tests/*' <patch>` → rc=0; `git apply -R --check <patch>` → rc=0

## PREDICATES
- **P-1:** `python3 -m pytest -q tests/test_finish_once_and_tree_1.py tests/test_go_line_hold_1.py` → **213 passed in 49.48s**
- **P-2:** `python3 -m py_compile prefire.py queue_daemon.py scripts/finish_route.py scripts/text_only_tests.py` → rc=0
- **P-3:** `git diff --name-only main` with untracked (before the commit and this handback) → the 6 ALLOWED files, plus this route's own brief, which was untracked before the route began and is not in the commit

## G-2 fixes
None. No F- lines. No existing test was edited.

## What shipped
- **2786:** the leg record also holds the tree the legs ran on (cut commit + base patches + patch, without `briefs/`). When the list of patches differs, `--no-legs` takes the record only if live main + base patches + patch gives the same tree; whatever cannot be told is refused as before. An unchanged list is judged as before.
- **2852:** `scripts/text_only_tests.py <tree>` lists the tests that only read the program's text; the finisher runs them once for a patch on a tree, after the legs, and says the result in the DRY RUN block.
- **2854:** test files merged since the cut that import a file the patch changes run once, at live main; live-store tests are named and left to the gate.
- **2851:** after the enqueue the parked first cut goes with its reason to `queue/held/_superseded` and still counts as an attempt (REFIRE-CAP-2). The daemon passes over a parked brief while its next cut lies in the queue. A file of the brief's name is looked at before the mint, except this finisher's own render, which step 7 judges as before.
- **2855:** `check_george_go` refuses a brief whose approval line says hold, whatever files it edits: "OPX-3 ❌ GO-LINE-HOLD — the approval line says '…'".
- **Switches:** `FINISH_SAME_TREE`, `FINISH_TEXT_ONLY`, `FINISH_MERGED_TESTS`, `FINISH_RETIRE` = off. The hold refusal has none; `git revert` takes it back.

## Not run by the executor
- The older tests the brief names, `tests/test_slot_and_tries_1.py` and `tests/test_finish_route_deps_1.py` among them (the reds of the first try), and the full `tests/`: left to the route gate per the test-scope rule.
- No typecheck: this repo has no TypeScript project; P-2 is the compile check.
- No gate, daemon, finisher or real leg was run. In `~/_eos` only the patch file was read.

## After the merge (Gemma)
As the brief's AFTER MERGE lists it: the finisher and `prefire.py` are new at the merge; `_parked_overlap` and the daemon's own checks at its next start (`python3 scripts/restart_daemon.py` in a natural gap; one start serves NM1 and this). A dry run made before the merge holds no tree and is judged by the list. List row 136 of new-bugs.md closes with row 2855 (main session).
