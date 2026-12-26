# LOOK-ONCE-LIST-MERGED-OWN-TESTS-BUNDLE-1 — handback

## STATUS: DONE

**Commit:** `2471a07` (patch applied verbatim; 5 files, 2 of them new; same `git patch-id` as the patch file). Kanban 2702, 2703, 2704.

## Predecessor
`git merge-base --is-ancestor d98d307 HEAD` → rc=0; HEAD was `d98d307`.

## A0 (at HEAD, before any edit)
1. `git grep -n -F -e 'PREVIEW-TEN-MINUTES-1' -e 'MERGED-SINCE-CUT-1' -e 'LIGHT-PROBE-OWN-TESTS-1' -- scripts tests` → no output (rc=1)
2. `git grep -c -F 'def looked_at(self) -> str:' -- scripts/finish_route.py` → `scripts/finish_route.py:1`

## G-1
- `sha256sum ~/_eos/s7core98/patches/00000tb1-look-once-list-merged-own-tests-bundle-1.patch` → `f2f5b41ffdb23d441d8f0849b6a81e0e613cc64db70cf1b7a1e9a12aa70f1276` (matches)
- `git apply --include='tests/*' <patch>` → rc=0
- RED, the P-1 files on the code without the patch → **21 failed, 105 passed in 32.47s** (the brief's counts)
- `git apply --exclude='tests/*' <patch>` → rc=0; `git apply -R --check <patch>` → rc=0

## PREDICATES
- **P-1:** `python3 -m pytest -q tests/test_look_once_and_own_1.py tests/test_slot_and_tries_1.py` → **126 passed in 32.68s**
- **P-2:** `python3 -m py_compile scripts/finish_route.py scripts/light_probe.py` → rc=0
- **P-3:** `git diff --name-only main` with untracked (before the commit and this handback) → the 5 ALLOWED files, plus this route's own brief, which was untracked before the route began and is not in the commit

## G-2 fixes
None. No F- lines. The one existing test file edited is `tests/test_slot_and_tries_1.py`, by the patch, under grant TB1-G1.

## What shipped
- **2702:** for ten minutes after a red step 0, counted from the last real check, a moved queue or board alone starts no second check; the last red is said once more with the time from which it looks again. A changed brief or tree, or a red with a line about the queue or the board, is looked at at once. `FINISH_PREVIEW_SPIN=off` looks again, said. `preview.red.json` gains `still` and `t`.
- **2703:** before the mint and in a dry run the finisher lists every merge on main since the patch was cut, with time and first line. It holds nothing; what it cannot read it says.
- **2704:** `scripts/light_probe.py` runs a command only when every named test file is one the patch adds or edits; else it names the file and the rule, runs nothing and exits 3. The lane card names it (3,282 bytes).

## Not run by the executor
- The older tests the brief names and the full `tests/`: left to the route gate per the test-scope rule.
- No typecheck: this repo has no TypeScript project; P-2 is the compile check.
- A real finish: as the brief says, the first lane after the merge is watched.
- No gate, daemon, finisher or real leg was run. In `~/_eos` only the patch file was read.

## After the merge (Gemma)
As the brief's AFTER MERGE lists it. No restart. Until the lanes' own probe scripts call the door, 2704 is an offer and not a wall; that line is the main session's to change.
