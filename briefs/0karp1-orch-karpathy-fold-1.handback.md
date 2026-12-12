# KARPATHY-FOLD-1 (Kanban 1542) — handback

## STATUS: DONE

**Row 1542:** KARPATHY-FOLD-1 shipped in commit `8f75996`. The orchestrator CLAUDE.md now has `## WORKING RULES (D-S7CORE81-06)`: think before coding, simplicity first, surgical changes, goal-driven, and orphans only. `tests/test_claude_md_working_rules_1.py` (4 tests) pins the section. No existing line or test was edited.

## Predecessor
`git merge-base --is-ancestor 36d11f2 HEAD` → exit 0 (HEAD was `36d11f2` itself before the edit).

## A0 (at HEAD, before any edit)
0. `git grep -n -F 'Prefer editing 5 lines over rewriting 200 lines' -- CLAUDE.md` → `CLAUDE.md:42:- Prefer editing 5 lines over rewriting 200 lines` ✔
1. `git grep -n -F '## Test scope' -- CLAUDE.md` → **2 lines, not 1:**
   - `CLAUDE.md:46:## Test scope — no duplicate regression runs (source: ...)` (the heading)
   - `CLAUDE.md:47:Run only (ORCH-LEAN-GATE-1, ...) ... says so in its `## Test scope: full — <George decision>` header; nothing else does.` (body text quoting the string in backticks, not a heading)
2. `git grep -n -i -E 'orphan|think before|simplicity first|surgical|WORKING RULES' -- CLAUDE.md` → no output; `tests/test_claude_md_working_rules_1.py` absent ✔

**Note on A0-1 (flagged, not decided silently):** the literal output has 2 lines. I did not treat this as STOP (a), for three reasons:
- HEAD is `36d11f2`, and `git diff 36d11f2 HEAD -- CLAUDE.md tests/` is empty. The file is byte-identical to the one the DRY RUN measured.
- `git grep ... 36d11f2` returns the same 2 lines. The DRY RUN recorded them as "one 'Test scope' heading ✔".
- There is still exactly one heading, so the patch's anchor (the `---` before it) is unambiguous.

Nothing drifted; only the brief's expected-output wording is loose. If George or Gemma read STOP (a) literally, revert `8f75996`.

## G-1
- Patch sha256: `8b959fcc240f8a2281c57eb3b6483212aab358755067d72996199e8dd132921b` ✔ (matches)
- RED: `git apply --include='tests/test_claude_md_working_rules_1.py'` → the new test run on its own → `3 failed, 1 passed in 0.11s` (expected 3 failed, 1 passed) ✔
- `git apply -R --include=...`, then `git apply <patch>`, then `git apply -R --check <patch>` → exit 0 ✔

## PREDICATES
- **P-1:** `python3 -m pytest -q tests/test_claude_md_working_rules_1.py` → `4 passed in 0.07s` ✔
- **P-2:** `python3 -m pytest -q tests/test_claude_md_working_rules_1.py tests/test_toni_guards.py tests/test_executor_default.py` → `281 passed in 15.73s` ✔
- **P-3:** `git diff --numstat` → `7 0 CLAUDE.md`. The new file is untracked, so it shows only once staged: `git diff --cached --numstat` → `7 0 CLAUDE.md` · `35 0 tests/test_claude_md_working_rules_1.py` ✔
- **P-4:** `python3 -m py_compile tests/test_claude_md_working_rules_1.py` → exit 0 ✔

## G-2 fixes
None. The patch applied verbatim.

## Commit
`8f75996` (CLAUDE.md +7 −0, tests/test_claude_md_working_rules_1.py +35 −0). Not pushed.
