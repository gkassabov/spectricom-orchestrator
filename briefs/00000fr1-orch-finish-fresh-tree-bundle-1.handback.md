# ORCH-FINISH-FRESH-TREE-BUNDLE-1 — handback

## STATUS: DONE

Commit: `d6e6f67` (`d6e6f6720b27d843d5495f5a1fac2661c85697bc`) on branch `orch-orch-00000fr1-orch-finish-fresh-tree-bundle-1` — 1 modified: `scripts/finish_route.py`; 1 new: `tests/test_finish_route_fresh_tree_1.py`. No other existing file changed; no existing test edited.

## Predecessor
- `git merge-base --is-ancestor 3820f32 HEAD` → rc=0 (HEAD = main = `3820f32` before the edit)

## A0 · as built (pasted at HEAD before any edit)
1. `git ls-files tests/test_finish_route_fresh_tree_1.py` → no output (0)
2. `git grep -n -F 'raise Red("3 pin", "pin_leg exit %d on %s — %s (log %s)"' -- scripts/finish_route.py` → `scripts/finish_route.py:658:                raise Red("3 pin", "pin_leg exit %d on %s — %s (log %s)" % (rc, ", ".join(review[:6]),` (1)
3. `git grep -n -F 'Exit 0 done (or --dry clean), 1 a red, 2 usage.' -- scripts/finish_route.py` → `scripts/finish_route.py:74:{SHA8}, {BASE7}, {LEG:<name>} (that leg's last summary line). Exit 0 done (or --dry clean), 1 a red, 2 usage.` (1)
4. `git grep -n -F 'STAGE_RED = re.compile(' -- scripts/opx5.py` → `scripts/opx5.py:67:STAGE_RED = re.compile(r"\bred at step (\d+)")                       # [OPX5-FINISHER-REDS-1]` (1)

A0 counts 0 1 1 1 (want 0 1 1 1).

## G-1
- `sha256sum` patch → `57fa32464f534f9e17b8ca01c51e2885c06d38ed4f3bd9bba26d2abd57a1793c` (matches)
- RED: `git apply --include='tests/*' <patch>` rc=0 → `python3 -m pytest -q tests/test_finish_route_fresh_tree_1.py` → `10 failed, 2 passed in 0.28s` (brief: 10 failed, 2 passed)
- `git apply -R --include='tests/*' <patch>` rc=0; `git apply <patch>` rc=0 (1 modified, 1 new); `git apply -R --check <patch>` rc=0

## PREDICATES
- **P-1:** `python3 -m pytest -q tests/test_finish_route_fresh_tree_1.py` → `12 passed in 0.48s`
- **P-2:** none (the patch changes no test file outside P-1)
- **GATE RUNS:** the executor did not run the pinset files. The route gate runs them.
- **P-3:** `python3 -m py_compile scripts/finish_route.py` → rc=0
- **P-4:** `git diff --stat main` →
  ```
   scripts/finish_route.py                 |  97 ++++++++++-
   tests/test_finish_route_fresh_tree_1.py | 295 ++++++++++++++++++++++++++++++++
   2 files changed, 391 insertions(+), 1 deletion(-)
  ```
  only the ALLOWED files.

## G-2 fixes
None. Every P-line passed on the patch as written.

## Notes
- I read the production diff before committing. It adds `same_sha`, `Blocked(Red)`, `Finisher.tree_base`, `Finisher.fresh_tree_check` and `Finisher.absent_pin_files`. It adds two calls in `step_pin`: one before `pin_leg` runs, and one on a non-zero exit before the existing `Red`. It adds the `except Blocked` branch in `run()` (exit 3, stage `blocked at step <n> (environment)`) and the docstring lines. `Blocked` is caught before `Red`, so every existing red keeps exit 1 and `red at step <n>`.
- There is no typecheck for this repo (Python; no tsc). `py_compile` (P-3) stands in for it.
- Nothing else was run or touched: no gate, daemon, pilot, `orchestrator.py full-gate` or clinical-mp checkout. The only `~/_eos` file read was the patch named in G-LINES.
