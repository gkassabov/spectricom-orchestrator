# BRIEF-CHECK-READS-ONCE-BUNDLE-1 — handback

## STATUS: DONE

**Commit:** `806b6a7` (patch applied verbatim; 2 edited, 1 new; same `git patch-id` as the patch file). Kanban 2538, 2539.

## Predecessor
`git merge-base --is-ancestor 5b02b74 HEAD` → rc=0; HEAD was `5b02b74`.

## A0 (at HEAD, before any edit)
1. `git grep -n -F -e 'files_at' -e '_own_commit' -- canon_assert.py prefire.py scripts tests` → no output (rc=1)
2. `git grep -c -F 'text = canon_assert.git(Path(q.path), "show", "%s:%s" % (q.merge_target, f))' -- prefire.py` → `prefire.py:2`
3. `git grep -c -F 'if tip and _is_ancestor(repo.path, tip, target):' -- canon_assert.py` → `canon_assert.py:1`
4. `git ls-files tests/test_read_once_1.py` → no output

## G-1
- `sha256sum ~/_eos/s7core98/patches/00000ro1-brief-check-reads-once-bundle-1.patch` → `92bd063ee53cf9e6cb6c0e8e5da0ffd2764456949010703a4abf20aeea3c6cdc` (matches)
- `git apply --include='tests/*' <patch>` → rc=0
- RED: `python3 -m pytest -q tests/test_read_once_1.py` → **5 failed, 2 passed, 5 errors in 3.63s** (the counts the brief names)
- `git apply --exclude='tests/*' <patch>` → rc=0, 2 files edited; `git apply -R --check <patch>` → rc=0

## PREDICATES
- **P-1:** `python3 -m pytest -q tests/test_read_once_1.py` → **12 passed in 6.71s**
- **P-2:** `python3 -m py_compile canon_assert.py prefire.py` → rc=0
- **P-3:** `git diff --name-only main` with untracked (before the commit and this handback) → `canon_assert.py`, `prefire.py`, `tests/test_read_once_1.py`, plus this route's own brief, which was untracked before the route began and is not in the commit

## G-2 fixes
None. No F- lines. No existing test was edited.

## Not run by the executor
- The older tests the brief names and the full `tests/`: left to the route gate per the test-scope rule.
- No typecheck: this repo has no TypeScript project; P-2 stands in.
- The before/after comparison of findings on the five real briefs, and the time of a large brief check beside a build: not repeated here; the figures in the brief are the author's.
- No gate, daemon, finisher or real leg was run, per STOP (e). The only `~/_eos` file read was the G-1 patch.

## After the merge (Gemma)
No restart. Row 2538 takes effect at the merge, row 2539 at the next daemon start. Measure the next large brief check beside a build.
